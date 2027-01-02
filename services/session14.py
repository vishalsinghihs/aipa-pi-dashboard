"""ML-04: unsupervised machine-state discovery and separate post-fit comparison."""
from flask import Blueprint,jsonify
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import silhouette_score
from threadpoolctl import threadpool_limits
from . import sensefx_ml_data as data,sensefx_ml_export as export
session14_bp=Blueprint('session14',__name__)
data.install_shared_routes(session14_bp,14);export.attach(session14_bp,14)

def cluster(group,settings,k_choice=None):
    f,cols,_,units,cfg,summaries=data.build_features(group,settings)
    X=f[cols].to_numpy(dtype=float);scaler=StandardScaler().fit(X);scaled=scaler.transform(X)
    unique=len(np.unique(scaled,axis=0));metrics=[];models={}
    with threadpool_limits(limits=2):
        for k in range(2,7):
            if len(X)<=k or unique<k:
                metrics.append(dict(k=k,inertia=None,silhouette=None,note='Insufficient windows or distinct feature points'));continue
            model=KMeans(n_clusters=k,n_init=10,random_state=42).fit(scaled);y=model.labels_
            if len(np.unique(y))!=k:
                metrics.append(dict(k=k,inertia=float(model.inertia_),silhouette=None,note='Fewer distinct clusters than requested'));continue
            # Use a bounded deterministic sample; a very small cluster may be omitted in sample.
            rng=np.random.default_rng(42);idx=np.arange(len(X)) if len(X)<=2500 else np.sort(rng.choice(len(X),2500,replace=False))
            yy=y[idx]
            if len(np.unique(yy))<2 or len(np.unique(yy))>=len(yy):
                metrics.append(dict(k=k,inertia=float(model.inertia_),silhouette=None,note='Silhouette undefined for sampled labels'));continue
            score=float(silhouette_score(scaled[idx],yy))
            metrics.append(dict(k=k,inertia=float(model.inertia_),silhouette=score,note='Full windows' if len(X)<=2500 else 'Deterministic sample of 2500 windows'));models[k]=model
    if not models:raise data.Invalid('Not enough diverse complete windows for K=2–6. Record more data under different actual conditions.')
    recommended=max((m for m in metrics if m['silhouette'] is not None),key=lambda m:m['silhouette'])['k']
    k=recommended if k_choice in ('',None,'auto') else data.ds.whole(k_choice,2,6,'Number of clusters')
    if k not in models:raise data.Invalid('Requested K cannot be evaluated with these actual features.')
    model=models[k];f['cluster']=model.labels_
    centers=[]
    for i,a in enumerate(scaler.inverse_transform(model.cluster_centers_)):centers.append(dict(cluster=i,windows=int((f.cluster==i).sum()),**dict(zip(cols,map(float,a)))))
    out=dict(k=k,recommended_k=recommended,metrics=metrics,centers=centers,features=cols,units=units,config=cfg,recordings=summaries,windows=len(f),
             note='Scaling and fitting used numerical features only; reference conditions are ignored until post-fit naming and comparison. Silhouette is not fault accuracy.')
    bundle=dict(model=model,scaler=scaler,columns=cols,units=units,config=cfg,k=k)
    return out,f,bundle

@session14_bp.post('/api/session/14/train')
def train():
    d=data.body()
    with data.LOCK:
        out,f,bundle=cluster(data.selected_runs(d.get('runs'),minimum=1),d.get('config',{}),d.get('k','auto'))
        # The assignment includes reference metadata for later review, never for fitting.
        files={'summary.json':export.jbytes(out),'assignments.csv':data.csvbytes(f),'k_evaluation.csv':data.csvbytes(pd.DataFrame(out['metrics'])),
               'centres.csv':data.csvbytes(pd.DataFrame(out['centers']))}
        i,url=export.create(14,files,bundle)
    points=f.iloc[np.linspace(0,len(f)-1,min(1500,len(f)),dtype=int)]
    return jsonify(success=True,model_id=i,url=url,**out,points=data.records(points,1500))
@session14_bp.post('/api/session/14/evaluate')
def evaluate():
    d=data.body();i=d.get('model_id');bundle=export.model_load(14,i)
    m=d.get('mapping')
    if not isinstance(m,dict) or set(m)!=set(map(str,range(bundle['k']))):raise data.Invalid('Name every cluster (or enter unknown).')
    names={int(k):data.label(v) for k,v in m.items()}
    note=data.text(d.get('notes',''),'Explanation of incorrect grouping',1500)
    folder=export.ROOT/'exports/session14'/i
    f=pd.read_csv(folder/'assignments.csv',keep_default_na=False)
    f['named_state']=f.cluster.map(names)
    known=f.reference_condition!='unknown';compared=f[known].copy()
    if compared.empty:raise data.Invalid('No actual reference conditions were assigned to the recordings. Register reference-labelled recordings, then refit with labels excluded.')
    mismatch=compared[compared.named_state!=compared.reference_condition]
    summary=dict(model_id=i,cluster_names={str(k):v for k,v in names.items()},compared_windows=len(compared),unknown_reference_windows=int((~known).sum()),
                 correct_windows=int(len(compared)-len(mismatch)),mismatched_windows=int(len(mismatch)),agreement=float((len(compared)-len(mismatch))/len(compared)),
                 notes=note,warning='Post-hoc agreement on the same captured data is descriptive, not independent classifier accuracy.')
    files={'evaluation.json':export.jbytes(summary),'named_assignments.csv':data.csvbytes(f),'mismatches.csv':data.csvbytes(mismatch),
           'summary.json':(folder/'summary.json').read_bytes(),'k_evaluation.csv':(folder/'k_evaluation.csv').read_bytes(),'centres.csv':(folder/'centres.csv').read_bytes()}
    run_id,url=export.create(14,files,bundle)
    return jsonify(success=True,run_id=run_id,url=url,summary=summary,mismatches=data.records(mismatch,100))
