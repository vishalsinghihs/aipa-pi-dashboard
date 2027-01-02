"""ML-06: grouped run holdouts, model comparison, feature improvement and fresh prediction."""
from flask import Blueprint,jsonify
import numpy as np
import pandas as pd
from sklearn.tree import DecisionTreeClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score,precision_recall_fscore_support,confusion_matrix,f1_score
from threadpoolctl import threadpool_limits
from . import sensefx_ml_data as data,sensefx_ml_export as export
session15_bp=Blueprint('session15',__name__)
data.install_shared_routes(session15_bp,15);export.attach(session15_bp,15)

def split_runs(group):
    by={}
    for m,_ in group:
        label=m.get('condition','unknown')
        if label=='unknown':raise data.Invalid('Classification requires a confirmed condition for every selected independent run.')
        by.setdefault(label,[]).append(m['id'])
    if 'normal' not in by or len(by)<2:raise data.Invalid('Select normal runs and at least one actual fault condition.')
    split={}
    for label,ids in sorted(by.items()):
        if len(ids)<3:raise data.Invalid(f'{label}: at least 3 independent runs needed (training, validation, untouched test).')
        rng=np.random.default_rng(42);ids=list(rng.permutation(sorted(ids)))
        ntest=max(1,int(.2*len(ids)));nval=max(1,int(.2*len(ids)))
        for i in ids[:ntest]:split[i]='test'
        for i in ids[ntest:ntest+nval]:split[i]='validation'
        for i in ids[ntest+nval:]:split[i]='train'
    return split,sorted(by)
def metrics(model,frame,cols,labels):
    y=frame.reference_condition.to_numpy();pred=model.predict(frame[cols].to_numpy(float))
    p,r,f,s=precision_recall_fscore_support(y,pred,labels=labels,zero_division=0)
    matrix=confusion_matrix(y,pred,labels=labels)
    return dict(windows=len(y),accuracy=float(accuracy_score(y,pred)),macro_f1=float(f1_score(y,pred,labels=labels,average='macro',zero_division=0)),
        labels=labels,matrix=matrix.tolist(),per_class=[dict(label=l,precision=float(a),recall=float(b),f1=float(c),support=int(d)) for l,a,b,c,d in zip(labels,p,r,f,s)])
def make_model(algorithm):
    if algorithm=='Decision Tree':return DecisionTreeClassifier(max_depth=8,min_samples_leaf=2,random_state=42,class_weight='balanced')
    return RandomForestClassifier(n_estimators=100,max_depth=12,min_samples_leaf=2,random_state=42,n_jobs=2,class_weight='balanced')
def confused_pair(report):
    a=np.asarray(report['matrix'],int);n=len(a)
    candidates=[(int(a[i,j]+a[j,i]),i,j) for i in range(n) for j in range(i+1,n)]
    count,i,j=max(candidates)
    return dict(labels=[report['labels'][i],report['labels'][j]],confusions=count)

def train_models(group,settings):
    split,labels=split_runs(group)
    f,base,extra,units,cfg,summaries=data.build_features(group,settings)
    f['split']=f.run_id.map(split)
    train=f[f.split=='train'];val=f[f.split=='validation'];test=f[f.split=='test']
    # Every class must have feature windows in all three splits.
    if any(set(part.reference_condition)!=set(labels) for part in (train,val,test)):raise data.Invalid('One split lacks complete windows for a class.')
    candidates=[];fitted={};column_sets={}
    def fit(algorithm,variant,cols):
        key=algorithm+' · '+variant
        model=make_model(algorithm);model.fit(train[cols].to_numpy(float),train.reference_condition)
        result=dict(name=key,algorithm=algorithm,variant=variant,features=cols,validation=metrics(model,val,cols,labels))
        fitted[key]=model;column_sets[key]=cols;candidates.append(result)
    with threadpool_limits(limits=2):
        for a in ('Decision Tree','Random Forest'):fit(a,'baseline',base)
        winner=max(candidates,key=lambda c:c['validation']['macro_f1']);pair=confused_pair(winner['validation'])
        # Rank candidate features using only training runs, and only the pair identified from validation.
        separation=[]
        for col in extra:
            a=train.loc[train.reference_condition==pair['labels'][0],col].to_numpy(float)
            b=train.loc[train.reference_condition==pair['labels'][1],col].to_numpy(float)
            if not np.isfinite(a).all() or not np.isfinite(b).all():continue
            gap=abs(a.mean()-b.mean());den=float(np.sqrt((a.var()+b.var())/2))
            score=float(gap/max(den,1e-12)) if gap>0 else 0.
            separation.append(dict(feature=col,training_mean_a=float(a.mean()),training_mean_b=float(b.mean()),separation=score))
        if not separation:raise data.Invalid('Additional features unavailable; verify recording quality.')
        separation.sort(key=lambda x:x['separation'],reverse=True)
        added=separation[0]['feature']
        for a in ('Decision Tree','Random Forest'):fit(a,'enhanced',base+[added])
        # All tuning and final choice finish BEFORE any test metrics are evaluated.
        selected=max(candidates,key=lambda c:c['validation']['macro_f1']);chosen=selected['name']
        for c in candidates:c['test']=metrics(fitted[c['name']],test,column_sets[c['name']],labels)
    roles=[dict(id=m['id'],name=m['name'],condition=m['condition'],split=split[m['id']],windows=int((f.run_id==m['id']).sum())) for m,_ in group]
    improvement=selected['validation']['macro_f1']-winner['validation']['macro_f1']
    summary=dict(models=candidates,selected_model=chosen,baseline_winner=winner['name'],most_confused_pair=pair,added_feature=added,
                 candidate_separation=separation,validation_f1_change=float(improvement),splits=roles,labels=labels,units=units,config=cfg,recordings=summaries,
                 note='Whole independent runs split before fitting. Selection and feature improvement use training/validation only. Held-out test results reported after selection; no test tuning. Tree models do not require feature scaling.')
    bundle=dict(model=fitted[chosen],columns=column_sets[chosen],config=cfg,units=units,labels=labels,selected_model=chosen,
                training_run_ids=[m['id'] for m,_ in group],source_keys=[m.get('source_key') for m,_ in group if m.get('source_key')],
                spans=[dict(start=m['start'],end=m['end']) for m,_ in group])
    pred=test[['run_id','run_name','window_start','window_end','reference_condition']].copy()
    pred['predicted']=bundle['model'].predict(test[bundle['columns']].to_numpy(float))
    return summary,f,pred,bundle

@session15_bp.post('/api/session/15/train')
def train():
    d=data.body()
    with data.LOCK:
        group=data.selected_runs(d.get('runs'),minimum=6)
        report,features,pred,bundle=train_models(group,d.get('config',{}))
        class_rows=[];matrix_rows=[]
        for m in report['models']:
            for split in ('validation','test'):
                stats=m[split]
                class_rows.extend(dict(model=m['name'],split=split,**x) for x in stats['per_class'])
                for row,actual in enumerate(stats['labels']):
                    for col,predicted in enumerate(stats['labels']):
                        matrix_rows.append(dict(model=m['name'],split=split,actual=actual,predicted=predicted,count=stats['matrix'][row][col]))
        files={'evaluation.json':export.jbytes(report),'confusion_matrices.csv':data.csvbytes(pd.DataFrame(matrix_rows)),
               'per_fault_metrics.csv':data.csvbytes(pd.DataFrame(class_rows)),'features_with_splits.csv':data.csvbytes(features),'test_predictions.csv':data.csvbytes(pred),
               'run_splits.csv':data.csvbytes(pd.DataFrame(report['splits']))}
        i,url=export.create(15,files,bundle)
    return jsonify(success=True,model_id=i,url=url,**report)
def predict_run(bundle,m,b,threshold):
    if m['id'] in bundle['training_run_ids'] or (m.get('source_key') and m['source_key'] in bundle['source_keys']):raise data.Invalid('This recording was used in model development. Select a fresh, independent run.')
    start,end=pd.Timestamp(m['start']),pd.Timestamp(m['end'])
    if any(start<=pd.Timestamp(s['end']) and end>=pd.Timestamp(s['start']) for s in bundle['spans']):raise data.Invalid('Prediction recording overlaps a training/validation/test recording. Use new independent data.')
    f,_,_,units,s=data.extract(m,b,bundle['config'])
    if units!=bundle['units']:raise data.Invalid('Prediction sensor units do not match model training units.')
    if not len(f):raise data.Invalid('No complete prediction windows. Record longer or check actual sensors.')
    probabilities=bundle['model'].predict_proba(f[bundle['columns']].to_numpy(float));idx=probabilities.argmax(axis=1);scores=probabilities.max(axis=1)
    classes=bundle['model'].classes_
    output=f[['run_id','window_start','window_end','reference_condition']].copy()
    output['predicted']=[str(classes[i]) if v>=threshold else 'unknown' for i,v in zip(idx,scores)];output['model_score']=scores
    return output,s
@session15_bp.post('/api/session/15/predict')
def predict():
    d=data.body();bundle=export.model_load(15,d.get('model_id'));threshold=data.ds.number(d.get('threshold',.65),0,1,'Minimum model score')
    m,b=data.load_run(d.get('run_id'))
    output,s=predict_run(bundle,m,b,threshold)
    summary=dict(model_id=d.get('model_id'),recording=m['name'],source=m['source'],source_key=m.get('source_key'),selected_model=bundle['selected_model'],windows=len(output),
                 predictions={str(k):int(v) for k,v in output.predicted.value_counts().items()},threshold=threshold,actual_reference=m['condition'],
                 note='Model score is not a calibrated safety confidence. Unknown below threshold; no equipment actuation.')
    i,url=export.create(15,{'fresh_prediction_summary.json':export.jbytes(summary),'fresh_predictions.csv':data.csvbytes(output)})
    return jsonify(success=True,summary=summary,rows=data.records(output,200),url=url)
@session15_bp.post('/api/session/15/predict-live')
def predict_live():
    d=data.body();bundle=export.model_load(15,d.get('model_id'));threshold=data.ds.number(d.get('threshold',.65),0,1,'Minimum model score')
    # Read actual capture under recorder lock; require a fresh packet and current live recording.
    rec=data.REC
    with rec.lock:
        snap=rec.snapshot()
        if not rec.active or snap['stale'] or not rec.file:raise data.Invalid('No fresh actual MQTT recording. Start capture and wait for selected sensor values.')
        rec.file.flush();raw=(rec.root/rec.run_id/'raw_recording.csv').read_bytes()
        live_id=rec.run_id
    cfg=data.ds.config(dict(bundle['config'],timezone='UTC'))
    df,_,_=data.ds.parse([('live',raw)],cfg)
    m=dict(id=live_id,name='Active actual MQTT recording',condition='unknown',start=df.time.min().isoformat(),end=df.time.max().isoformat(),source_key='live:'+live_id)
    # Use actual recorded signals and fixed preprocessing configuration.
    normalized=data.csvbytes(df[['time','sensor_name','value','unit']])
    out,s=predict_run(bundle,m,normalized,threshold)
    last=out.iloc[-1]
    # Exclude old completed windows if the newest live readings have not filled a recent window.
    max_age=2*bundle['config']['interval_ms']*bundle['config']['feature_samples']/1000+5
    if (df.time.max()-pd.Timestamp(last.window_end)).total_seconds()>max_age:raise data.Invalid('Most recent complete window is stale; wait for valid fresh data.')
    summary=dict(predicted=str(last.predicted),model_score=float(last.model_score),window_end=pd.Timestamp(last.window_end).isoformat(),
                 model_id=d.get('model_id'),recording_id=live_id,threshold=threshold,
                 timestamp_source='recording timestamps (device time or Pi receipt)',note='Live prediction from latest complete window; not an automated equipment control.')
    _,url=export.create(15,{'live_prediction_summary.json':export.jbytes(summary),'live_prediction.csv':data.csvbytes(out.tail(1))})
    return jsonify(success=True,url=url,**summary)
