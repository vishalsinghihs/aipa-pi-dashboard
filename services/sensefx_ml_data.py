"""Shared recording catalogue, immutable actual input runs and Session 11 DS-04 features."""
from __future__ import annotations
import atexit,hashlib,io,json,math,re,threading,uuid,csv
from pathlib import Path
from datetime import datetime,timezone
from collections import Counter
import numpy as np
import pandas as pd
from flask import request, jsonify, send_from_directory
from . import session11_pipeline as ds
from .session11_recorder import Recorder
ROOT=Path(__file__).resolve().parents[1]
RUNS=ROOT/'datasets/sensefx_ml/runs'
MAX_TOTAL=64*1024*1024
MAX_WINDOWS=20000
LOCK=threading.RLock()
try:
    from .session11 import REC as existing
    if not isinstance(existing,Recorder):raise ImportError('Old Session 11 implementation')
    REC=existing
except ImportError:
    REC=Recorder(ROOT/'datasets/sensefx_ml/recordings')
    atexit.register(REC.stop)
Invalid=ds.Invalid

def now():return datetime.now(timezone.utc).isoformat()
def rid(v):return isinstance(v,str) and re.fullmatch(r'[a-f0-9]{32}',v) is not None
def text(v,name='Text',maxlen=120,optional=False):
    if not isinstance(v,str) or len(v.strip())>maxlen or any(ord(c)<32 for c in v) or (not optional and not v.strip()):raise Invalid(f'{name} must be valid text (maximum {maxlen} characters).')
    return v.strip()
def label(v):
    v=text(v,'Reference condition',40,True).lower()
    if not v or v=='unknown':return 'unknown'
    if not re.fullmatch(r'[a-z][a-z0-9 _-]{0,39}',v):raise Invalid('Use a plain condition name, such as normal or imbalance.')
    return v
def body():
    d=request.get_json(silent=True)
    if not isinstance(d,dict):raise Invalid('Expected JSON object.')
    return d
def jsonfile(p):
    if not p.is_file() or p.is_symlink():raise Invalid('Saved file not found.')
    return json.loads(p.read_text(encoding='utf-8'))
def write_json(p,obj):p.write_text(json.dumps(obj,indent=2,allow_nan=False),encoding='utf-8')
def records(df,limit=100):
    return json.loads(df.head(limit).to_json(orient='records',date_format='iso',date_unit='ms'))
def csvbytes(df):
    b=io.StringIO()
    ds.csv_write(df,b)
    return b.getvalue().encode('utf-8')
def safe(p):
    try:return p.is_file() and not any(q.is_symlink() for q in (p,*p.parents) if q!=ROOT) and p.resolve().is_relative_to(ROOT.resolve())
    except OSError:return False

def actual_sources():
    out={}
    # Session 11 MQTT recordings and suite fallback use the same recorder when available.
    roots=[(REC.root,'live'),(ROOT/'datasets/session11/recordings','s11'),(ROOT/'datasets/sensefx_ml/recordings','suite')]
    seen=set()
    for root,prefix in roots:
        if root in seen:continue
        seen.add(root)
        for folder in sorted(root.glob('*'),reverse=True):
            if not rid(folder.name) or (REC.active and REC.run_id==folder.name):continue
            meta=folder/'recording.json';p=folder/'raw_recording.csv'
            if safe(meta) and safe(p):
                try:m=jsonfile(meta)
                except (Invalid,ValueError,OSError):continue
                if m.get('state') in ('stopped','failed') and m.get('rows',0)>0:
                    out[f'{prefix}:{folder.name}']=dict(paths=[p],name='Recorded MQTT · '+folder.name[:8]+' · '+str(m.get('started','')),live=True)
    for folder in sorted((ROOT/'datasets/session06/recordings').glob('*'),reverse=True):
        meta=folder/'recording.json'
        if not rid(folder.name) or not safe(meta):continue
        try:m=jsonfile(meta)
        except (Invalid,ValueError,OSError):continue
        if m.get('state')!='finished':continue
        paths=[p for p in sorted(folder.glob('sensor_log_*.csv')) if safe(p)]
        if paths:out['s6:'+folder.name]=dict(paths=paths,name='Session 6 recording · '+folder.name[:8],live=m.get('source') in ('mqtt','serial','bridge'))
    return dict(list(out.items())[:300])

def load_run(run_id):
    if not rid(run_id):raise Invalid('Invalid recording identifier.')
    folder=RUNS/run_id
    if folder.is_symlink() or not safe(folder/'manifest.json') or not safe(folder/'normalized.csv'):raise Invalid('Recording not found.')
    meta=jsonfile(folder/'manifest.json')
    return meta,(folder/'normalized.csv').read_bytes()
def runs():
    data=[]
    for folder in sorted(RUNS.glob('*'),reverse=True):
        if not rid(folder.name) or not safe(folder/'manifest.json'):continue
        try:data.append(jsonfile(folder/'manifest.json'))
        except (Invalid,ValueError,OSError):continue
    return sorted(data,key=lambda r:r.get('created',''),reverse=True)[:300]

def register_run(files,name,condition,tz,source='operator-supplied CSV',source_key=None):
    # One immutable run = one independent acquisition period. Never silently combine independent runs.
    name=text(name,'Recording name',100);condition=label(condition)
    cfg=ds.config(dict(timezone=tz))
    raw,rejected,stats=ds.parse(files,cfg)
    normalized=raw[['time','sensor_name','value','unit']].sort_values(['sensor_name','time'],kind='stable')
    normalized_bytes=csvbytes(normalized)
    # Keep on/off / condition metadata away from unsupervised and classifier features.
    fingerprint=hashlib.sha256(normalized_bytes).hexdigest()
    with LOCK:
        if any(x.get('sha256')==fingerprint or (source_key and x.get('source_key')==source_key) for x in runs()):raise Invalid('This recording is already registered; select its existing run instead. Duplicating a run can leak data.')
        ident=uuid.uuid4().hex;folder=RUNS/ident;folder.mkdir(parents=True)
        meta=dict(id=ident,name=name,condition=condition,source=source,source_key=source_key,created=now(),sha256=fingerprint,
                  sensors={n:dict(count=int(len(g)),unit=next(iter(set(g.unit)-{''}),'')) for n,g in normalized.groupby('sensor_name')},
                  start=normalized.time.min().isoformat(),end=normalized.time.max().isoformat(),valid_rows=int(len(normalized)),rejected=len(rejected),duplicates=int(stats.get('duplicates',0)),timezone=tz,
                  input_files=[dict(filename=n,archive=f'original_{i:02d}.csv',sha256=hashlib.sha256(b).hexdigest()) for i,(n,b) in enumerate(files)])
        for i,(_,data) in enumerate(files):(folder/f'original_{i:02d}.csv').write_bytes(data)
        (folder/'normalized.csv').write_bytes(normalized_bytes)
        ds.csv_write(pd.DataFrame(rejected,columns=['source_file','source_line','reason','raw']),folder/'rejected.csv')
        write_json(folder/'manifest.json',meta)
    return meta

def import_request():
    if request.content_length and request.content_length>ds.MAX_BYTES+1024*1024:raise Invalid('Input exceeds 32 MiB.')
    name=request.form.get('name','');condition=request.form.get('condition','unknown');tz=request.form.get('timezone','Asia/Kolkata')
    selected=request.form.get('source','')
    uploads=[f for f in request.files.getlist('files') if f.filename]
    if bool(selected)==bool(uploads):raise Invalid('Choose one saved recording OR one or more CSV files from the same independent run.')
    files=[];total=0
    if selected:
        options=actual_sources()
        if selected not in options:raise Invalid('Saved recording unavailable. Refresh and select a stopped recording.')
        s=options[selected]
        for p in s['paths']:
            with p.open('rb') as f:b=f.read(ds.MAX_BYTES-total+1)
            total+=len(b)
            if total>ds.MAX_BYTES:raise Invalid('Input exceeds 32 MiB.')
            files.append((p.name,b))
        source='recorded hardware input' if s['live'] else 'saved recording'
    else:
        if len(uploads)>50:raise Invalid('At most 50 CSV files per independent run.')
        for f in uploads:
            filename=text(Path(f.filename.replace('\\','/')).name,'Filename',200)
            if not filename.lower().endswith('.csv'):raise Invalid('Upload CSV sensor logs only.')
            b=f.stream.read(ds.MAX_BYTES-total+1);total+=len(b)
            if total>ds.MAX_BYTES:raise Invalid('Input exceeds 32 MiB.')
            files.append((filename,b))
        source='operator-supplied CSV (provenance unverified)'
    return register_run(files,name,condition,tz,source,selected or None)
def selected_runs(ids,minimum=1,maximum=60):
    if not isinstance(ids,list) or not minimum<=len(ids)<=maximum or len(set(ids))!=len(ids):raise Invalid(f'Select {minimum}–{maximum} distinct runs.')
    output=[];total=0
    for i in ids:
        m,b=load_run(i);total+=len(b)
        if total>MAX_TOTAL:raise Invalid('Selected normalized logs exceed 64 MiB. Reduce selection.')
        output.append((m,b))
    return output
def ensure_independent(group):
    # Conservative: same physical machine cannot have simultaneous independent acquisitions.
    spans=sorted((pd.Timestamp(m['start']),pd.Timestamp(m['end']),m['name']) for m,_ in group)
    for a,b in zip(spans,spans[1:]):
        if b[0]<=a[1]:raise Invalid(f'Recording times overlap ({a[2]} and {b[2]}). Use truly independent, non-overlapping runs.')
def configs(settings):
    if not isinstance(settings,dict):raise Invalid('Expected pipeline configuration.')
    cfg=ds.config(dict(settings,timezone='UTC'))
    if not cfg['sensors']:raise Invalid('Enter exact selected sensor names to ensure the same feature schema across recordings.')
    return cfg
def extract(meta,b,cfg):
    # Normalized files contain no state labels. DS-04 preprocessing uses only signals.
    r=ds.run_pipeline([(meta['name']+'.csv',b)],cfg)
    f=r['features'].copy()
    names=cfg['sensors'];base=[n+'__'+k for n in names for k in ('mean','peak_abs','std','range')]
    valid=(f.samples==cfg['feature_samples'])&f[base].notna().all(axis=1)
    # Compute additional time-domain features from same DS-04 smoothed signal.
    extras=[]
    for n in names:
        clean=r['signals'][r['signals'].sensor_name==n].smoothed.to_numpy(dtype=float)
        for key in ('rms','mean_abs_delta','crest_factor'):
            col=n+'__'+key;extras.append(col);values=[]
            for i in range(len(f)):
                a=clean[i*cfg['feature_samples']:(i+1)*cfg['feature_samples']]
                if not len(a) or not np.isfinite(a).all():values.append(np.nan);continue
                rms=float(np.sqrt(np.mean(a*a)))
                value=rms if key=='rms' else float(np.abs(np.diff(a)).mean()) if key=='mean_abs_delta' and len(a)>1 else (float(np.max(np.abs(a)))/rms if rms>0 else 0.) if key=='crest_factor' else np.nan
                values.append(value)
            f[col]=values
    f=f.loc[valid,['window_start','window_end']+base+extras].copy()
    f.insert(0,'run_id',meta['id']);f['run_name']=meta['name'];f['reference_condition']=meta.get('condition','unknown')
    if len(f)>MAX_WINDOWS:raise Invalid('Too many feature windows. Use a larger feature window or shorter capture (limit 20,000).')
    units={x['sensor_name']:x['unit'] for x in r['summary']['sensors']}
    return f,base,extras,units,dict(run_id=meta['id'],run_name=meta['name'],windows=int(len(f)),discarded=int(len(r['features'])-len(f)),sensors=r['summary']['sensors'])
def build_features(group,settings):
    cfg=configs(settings);parts=[];summaries=[];units=None
    ensure_independent(group)
    for m,b in group:
        f,base,extra,u,s=extract(m,b,cfg)
        if units is None:units=u
        elif units!=u:raise Invalid('Sensor units are inconsistent across runs (including missing units). Confirm or convert units before import.')
        if not len(f):raise Invalid(f'{m["name"]}: no complete feature windows. Check sampling step, duration and coverage.')
        parts.append(f);summaries.append(s)
    all_features=pd.concat(parts,ignore_index=True)
    if len(all_features)>MAX_WINDOWS:raise Invalid('Selected data exceeds 20,000 windows. Use fewer runs or larger windows.')
    return all_features,base,extra,units,cfg,summaries

def install_shared_routes(bp,n):
    """A single shared recorder, registry and API surface via the three pages."""
    from flask import render_template
    base=f'/api/session/{n}'
    @bp.get(f'/session/{n}')
    def page():return render_template(f'session{n}.html',session=n)
    @bp.errorhandler(Invalid)
    def invalid(e):return jsonify(success=False,message=str(e)),400
    @bp.errorhandler(OSError)
    def storage(e):return jsonify(success=False,message='Could not access project data; check permissions and storage.'),503
    @bp.get(base+'/runs')
    def list_runs():return jsonify(success=True,runs=runs(),sources=[dict(id=k,name=v['name']) for k,v in actual_sources().items()])
    @bp.post(base+'/runs')
    def add_run():return jsonify(success=True,run=import_request())
    @bp.get(base+'/recording/status')
    def status():return jsonify(success=True,status=REC.snapshot())
    @bp.post(base+'/recording/start')
    def start():
        d=body()
        # Run condition is assigned after capture, not from machine-control commands.
        d.update(label_mode='operator',label_field='')
        try:
            # Keep the existing Session 6 recorder independent; don't contend with an active recording.
            from .session06 import RECORDER
            if RECORDER.active:raise Invalid('Stop Session 6 recording before starting this capture.')
        except ImportError:pass
        return jsonify(success=True,status=REC.start(d))
    @bp.post(base+'/recording/stop')
    def stop():return jsonify(success=True,status=REC.stop())
    @bp.get(base+'/runs/<run_id>/raw')
    def download(run_id):
        load_run(run_id)
        return send_from_directory(RUNS/run_id,'normalized.csv',as_attachment=True)
