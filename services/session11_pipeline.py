"""Repeatable SenseFX pipeline. Standalone CLI; no Flask, broker or hardware required."""
from __future__ import annotations
import argparse,csv,io,json,math,re,sys
from pathlib import Path
from zoneinfo import ZoneInfo
from collections import Counter
import numpy as np
import pandas as pd

MAX_BYTES=32*1024*1024
MAX_ROWS=250_000
MAX_GRID=100_000
MAX_SENSORS=12
NAME=re.compile(r'^[A-Za-z0-9][A-Za-z0-9_. /%-]{0,79}$')
class Invalid(ValueError):pass

def sensor_name(v):
    v=str(v or '').strip()
    if not NAME.fullmatch(v):raise Invalid('Sensor names must be 1–80 characters, starting with a letter or digit.')
    return v
def number(v,lo,hi,name):
    try:n=float(v)
    except (ValueError,TypeError,OverflowError):raise Invalid(f'{name} must be numeric.')
    if isinstance(v,bool) or not math.isfinite(n) or not lo<=n<=hi:raise Invalid(f'{name} must be between {lo} and {hi}.')
    return n
def whole(v,lo,hi,name):
    n=number(v,lo,hi,name)
    if int(n)!=n:raise Invalid(f'{name} must be an integer.')
    return int(n)
def load_label(v):
    if isinstance(v,bool):return 'ON' if v else 'OFF'
    if isinstance(v,(int,float)) and v in (0,1):return 'ON' if v==1 else 'OFF'
    s=str(v if v is not None else '').strip().upper()
    return {'ON':'ON','OFF':'OFF','1':'ON','0':'OFF','TRUE':'ON','FALSE':'OFF'}.get(s,'UNKNOWN')
def stamp(v,tz='UTC'):
    if not isinstance(v,str) or not re.match(r'^\d{4}-\d\d-\d\d[ T]\d\d:\d\d',v.strip()):
        raise Invalid('Timestamp must be ISO date and time.')
    try:
        ts=pd.Timestamp(v)
        if pd.isna(ts):raise ValueError()
        if ts.tzinfo is None:ts=ts.tz_localize(tz,ambiguous='raise',nonexistent='raise')
        ts=ts.tz_convert('UTC')
        if not 2000<=ts.year<=2100:raise ValueError()
        return ts
    except Exception:raise Invalid('Invalid or ambiguous timestamp; use an ISO timestamp with timezone.')
def config(d):
    if not isinstance(d,dict):raise Invalid('Settings must be an object.')
    tz=str(d.get('timezone','Asia/Kolkata'))
    try:ZoneInfo(tz)
    except Exception:raise Invalid('Choose a valid IANA timezone for naive timestamps.')
    sensors=d.get('sensors',[])
    if isinstance(sensors,str):sensors=[x.strip() for x in sensors.split(',') if x.strip()]
    if not isinstance(sensors,list):raise Invalid('Sensors must be a list.')
    sensors=[sensor_name(x) for x in sensors]
    if len(sensors)>MAX_SENSORS or len(sensors)!=len(set(sensors)):raise Invalid('Choose up to 12 unique sensors.')
    action=d.get('spike_action','flag')
    if action not in ('flag','remove','off'):raise Invalid('Choose flag, remove or off.')
    step=whole(d.get('interval_ms',100),10,60000,'Resample interval (ms)')
    win=whole(d.get('feature_samples',20),2,5000,'Feature window (samples)')
    smooth=whole(d.get('smooth',3),1,101,'Moving-average window')
    compare=whole(d.get('compare',7),1,101,'Comparison window')
    if smooth==compare:raise Invalid('Choose different moving average windows.')
    return dict(timezone=tz,sensors=sensors,interval_ms=step,feature_samples=win,smooth=smooth,compare=compare,
                gap=whole(d.get('gap',2),0,20,'Maximum missing bins'),spike_action=action,
                spike_threshold=number(d.get('spike_threshold',6),3,30,'Spike MAD multiplier'),
                min_coverage=number(d.get('min_coverage',.8),.1,1,'Minimum measured coverage'))

def parse(files,cfg):
    rows=[];rejects=[];counts=Counter()
    if not files:raise Invalid('Select at least one recording or CSV.')
    if sum(len(b) for _,b in files)>MAX_BYTES:raise Invalid('Combined input exceeds 32 MiB.')
    for source,raw in files:
        header=None
        for i,line in enumerate(raw.splitlines(),1):
            if not line.strip():continue
            counts['lines']+=1
            if counts['lines']>MAX_ROWS+len(files):raise Invalid(f'At most {MAX_ROWS:,} rows per run.')
            try:
                fields=next(csv.reader([line.decode('utf-8-sig' if header is None else 'utf-8')],strict=True))
                if header is None:
                    header=[x.strip().lower() for x in fields]
                    if len(header)!=len(set(header)) or not (set(header)&{'time','timestamp','inspection_time'}) or not (set(header)&{'sensor_name','sensor'}) or 'value' not in header:
                        raise Invalid(f'{source}: CSV needs time, sensor_name, value columns.')
                    continue
                if len(fields)!=len(header):raise Invalid('Wrong CSV field count.')
                d=dict(zip(header,fields))
                if d.get('record_type','').lower()=='event':counts['event_rows']+=1;continue
                name=sensor_name(d.get('sensor_name',d.get('sensor')))
                if cfg['sensors'] and name not in cfg['sensors']:counts['unselected']+=1;continue
                ts=stamp(d.get('time',d.get('timestamp',d.get('inspection_time'))),cfg['timezone'])
                value=number(d.get('value'),-1e12,1e12,'Sensor value')
                state=load_label(d.get('load_state'))
                unit=str(d.get('unit','')).strip()[:40]
                if unit and not re.fullmatch(r'[A-Za-z0-9°µμ%²³/._ -]{1,40}',unit):raise Invalid('Invalid sensor unit.')
                rows.append(dict(time=ts,sensor_name=name,value=value,load_state=state,unit=unit,
                                 time_source=d.get('time_source','file timestamp')[:50],label_source=d.get('label_source','file label')[:50],source_file=source,source_line=i))
            except (UnicodeError,csv.Error,Invalid,StopIteration) as e:
                if header is None or (header is not None and not ('value' in header)):raise Invalid(f'{source}: invalid or missing header.') from e
                rejects.append(dict(source_file=source,source_line=i,reason=str(e)[:200],raw=line.decode('utf-8',errors='replace')[:250]))
        if header is None:rejects.append(dict(source_file=source,source_line=0,reason='Empty input',raw=''))
    if not rows:raise Invalid('No valid selected sensor readings. Verify timestamp, names and numeric values.')
    frame=pd.DataFrame(rows).sort_values(['sensor_name','time'],kind='stable')
    dupe_mask=frame.duplicated(['sensor_name','time'],keep=False)
    kept=list(frame.index[~dupe_mask])
    for _,g in frame.loc[dupe_mask].groupby(['sensor_name','time'],sort=False):
        if g[['value','load_state','unit']].drop_duplicates().shape[0]==1:
            kept.append(g.index[0]);counts['duplicates']+=len(g)-1
        else:
            counts['conflicts']+=len(g)
            for _,r in g.iterrows():rejects.append(dict(source_file=r.source_file,source_line=int(r.source_line),reason='Conflicting same-sensor timestamp; all conflicting readings excluded',raw=str(r.value)))
    frame=frame.loc[kept].sort_values(['sensor_name','time'],kind='stable').reset_index(drop=True)
    if frame.empty:raise Invalid('All readings have conflicting timestamps.')
    if frame.sensor_name.nunique()>MAX_SENSORS:raise Invalid('Select at most 12 sensor names.')
    for name,g in frame.groupby('sensor_name'):
        units=set(g.unit)-{''}
        if len(units)>1:raise Invalid(f'{name}: incompatible units in input. Convert units before processing.')
    counts['valid_rows']=len(frame);counts['rejected']=len(rejects)
    return frame,rejects,dict(counts)

def same_state(a,b):return a==b
def isolated_spikes(vals,states,times,threshold,max_gap_ns):
    """Isolated excursions only, confirmed by two similar immediate neighbors.
    A state transition or a large timestamp gap blocks detection."""
    flags=np.zeros(len(vals),dtype=bool)
    for i in range(2,len(vals)-2):
        if not all(states[j]==states[i] for j in range(i-2,i+3)):continue
        if max(np.diff(times[i-2:i+3]))>max_gap_ns:continue
        neighbors=np.array([vals[i-2],vals[i-1],vals[i+1],vals[i+2]])
        med=float(np.median(neighbors));mad=float(np.median(np.abs(neighbors-med)))
        tol=max(threshold*1.4826*mad,abs(med)*.01,1e-9)
        if abs(vals[i]-med)>tol and abs(vals[i-1]-vals[i+1])<=tol and max(abs(vals[i-1]-med),abs(vals[i+1]-med))<=tol:
            flags[i]=True
    return flags

def fill_short(values,states,gap):
    filled=values.copy();mask=np.zeros(len(values),dtype=bool)
    i=0
    while i<len(values):
        if np.isfinite(values[i]):i+=1;continue
        start=i
        while i<len(values) and not np.isfinite(values[i]):i+=1
        if start==0 or i==len(values) or i-start>gap:continue
        if states[start-1]!=states[i] or any(s not in ('UNKNOWN',states[i]) for s in states[start:i]):continue
        for j in range(start,i):
            filled[j]=values[start-1]+(values[i]-values[start-1])*(j-start+1)/(i-start+1);mask[j]=True
    return filled,mask

def moving(values,states,n):
    # trailing mean, resets at any known/unknown state change or unfilled gap
    result=np.full(len(values),np.nan);start=0
    for i,v in enumerate(values):
        if not np.isfinite(v):start=i+1;continue
        if i>0 and states[i]!=states[i-1]:start=i
        result[i]=np.mean(values[max(start,i-n+1):i+1])
    return result

def run_pipeline(files,settings,prior_scaler=None):
    cfg=config(settings);raw,rejects,counts=parse(files,cfg)
    names=cfg['sensors'] or sorted(raw.sensor_name.unique())
    missing=set(names)-set(raw.sensor_name)
    if missing:raise Invalid('Selected sensor(s) not present: '+', '.join(sorted(missing)))
    cfg['sensors']=names
    step=cfg['interval_ms'];freq=f'{step}ms';start=raw.time.min().floor(freq);end=raw.time.max().floor(freq)
    n=int((end-start)/pd.Timedelta(milliseconds=step))+1
    if n>MAX_GRID:raise Invalid(f'Resampling would create {n:,} bins. Choose a larger interval or shorter recording (limit {MAX_GRID:,}).')
    grid=pd.date_range(start,periods=n,freq=freq,tz='UTC')
    raw['bin']=raw.time.dt.floor(freq);raw['spike']=False
    # A bin is labeled only when all actual rows in it agree; unknown/mixed stays unknown.
    labels=raw.groupby('bin')['load_state'].agg(['first','nunique'])
    states=labels['first'].where(labels['nunique']==1,'UNKNOWN').reindex(grid).fillna('UNKNOWN').to_numpy()
    joined=pd.DataFrame({'time':grid,'load_state':states})
    signal_parts=[];stats=[];feature_cols=[];series={}
    for name in names:
        group=raw[raw.sensor_name==name].copy()
        # pandas may store microseconds: force nanosecond resolution explicitly.
        ts=group.time.to_numpy(dtype='datetime64[ns]').astype('int64');diffs=np.diff(ts)/1e9
        avg_interval=float(np.median(diffs[diffs>0])) if np.any(diffs>0) else None
        max_gap_ns=max(step/1000,avg_interval or step/1000)*2.5*1e9
        flags=isolated_spikes(group.value.to_numpy(),group.load_state.to_numpy(),ts,cfg['spike_threshold'],max_gap_ns) if cfg['spike_action']!='off' else np.zeros(len(group),bool)
        raw.loc[group.index,'spike']=flags
        original=group.groupby('bin').value.mean().reindex(grid).to_numpy()
        filtered=group.loc[~flags] if cfg['spike_action']=='remove' else group
        measured=filtered.groupby('bin').value.mean().reindex(grid).to_numpy()
        clean,imputed=fill_short(measured,states,cfg['gap'])
        sm=moving(clean,states,cfg['smooth']);other=moving(clean,states,cfg['compare'])
        series[name]=(sm,measured,group)
        joined[name]=sm
        unit=next(iter(set(group.unit)-{''}),'')
        stats.append(dict(sensor_name=name,unit=unit,actual_rows=len(group),median_sample_hz=round(1/avg_interval,3) if avg_interval else None,
                          time_sources=sorted(set(group.time_source)),spikes=int(flags.sum()),removed=int(flags.sum()) if cfg['spike_action']=='remove' else 0,
                          missing_bins=int(np.isnan(measured).sum()),filled=int(imputed.sum()),remaining_missing=int(np.isnan(sm).sum())))
        signal_parts.append(pd.DataFrame(dict(time=grid,sensor_name=name,unit=unit,load_state=states,raw_bin=original,measured_bin=measured,
                    interpolated=clean,imputed=imputed,smoothed=sm,comparison=other)))
    signals=pd.concat(signal_parts,ignore_index=True)
    # Keep feature windows complete and nonoverlapping; partial final window reported but not trained.
    features=[]
    for offset in range(0,n,cfg['feature_samples']):
        stop=min(n,offset+cfg['feature_samples']);full=stop-offset==cfg['feature_samples']
        st=set(states[offset:stop]);label=next(iter(st)) if len(st)==1 and 'UNKNOWN' not in st else 'UNKNOWN'
        row=dict(window_start=grid[offset],window_end=grid[stop-1]+pd.Timedelta(milliseconds=step),samples=stop-offset,
                 load_state=label,load_label={'OFF':0,'ON':1}.get(label),eligible=full and label!='UNKNOWN')
        for name in names:
            sm,measured,_=series[name];a=sm[offset:stop];m=measured[offset:stop]
            coverage=float(np.isfinite(m).mean());row[name+'__measured_fraction']=coverage
            valid=a[np.isfinite(a)]
            keys=[name+'__'+k for k in ('mean','peak_abs','std','range')]
            vals=[None]*4
            if len(valid)==len(a) and coverage>=cfg['min_coverage']:
                peak=float(np.max(np.abs(valid)));spread=float(np.ptp(valid))
                # Ignore only machine-precision rounding on a numerically constant signal.
                constant=spread<=np.finfo(float).eps*max(peak,np.finfo(float).tiny)*16
                vals=[float(np.mean(valid)),peak,0.0 if constant else float(np.std(valid)),0.0 if constant else spread]
            row.update(zip(keys,vals))
            if None in vals:row['eligible']=False
        features.append(row)
    f=pd.DataFrame(features)
    feature_cols=[name+'__'+k for name in names for k in ('mean','peak_abs','std','range')]
    ready=f.loc[f.eligible].copy()
    transform_signature={k:cfg[k] for k in ('sensors','interval_ms','feature_samples','smooth','gap','spike_action','spike_threshold','min_coverage')}
    unit_signature={s['sensor_name']:s['unit'] for s in stats}
    if prior_scaler is not None:
        if not isinstance(prior_scaler,dict) or prior_scaler.get('columns')!=feature_cols or prior_scaler.get('transform')!=transform_signature or prior_scaler.get('units')!=unit_signature:
            raise Invalid('Saved scaler is incompatible with sensor names, units or preprocessing settings.')
        scaler=prior_scaler
        for key in ('min','max','mean','std'):
            values=scaler.get(key)
            if not isinstance(values,list) or len(values)!=len(feature_cols):raise Invalid('Invalid saved scaler.')
            for v in values:number(v,-1e15,1e15,'Saved scaler value')
        if any(a>b for a,b in zip(scaler['min'],scaler['max'])) or any(v<0 for v in scaler['std']):raise Invalid('Invalid saved scaler range.')
        mode='reused'
    elif len(ready):
        values=ready[feature_cols].astype(float)
        scaler=dict(columns=feature_cols,transform=transform_signature,units=unit_signature,min=values.min().tolist(),max=values.max().tolist(),mean=values.mean().tolist(),std=values.std(ddof=0).tolist(),fit_windows=len(ready))
        mode='fitted on eligible windows of this recording'
    else:scaler=None;mode='unavailable: no fully labeled eligible windows'
    meta=['window_start','window_end','load_state','load_label']
    minmax=ready[meta+feature_cols].copy();standard=minmax.copy()
    if scaler is not None and len(ready):
        v=ready[feature_cols].to_numpy(dtype=float);lo=np.array(scaler['min']);hi=np.array(scaler['max']);mu=np.array(scaler['mean']);sd=np.array(scaler['std'])
        tol=np.finfo(float).eps*np.maximum(np.maximum(np.abs(lo),np.abs(hi)),np.finfo(float).tiny)*16
        minmax[feature_cols]=np.divide(v-lo,hi-lo,out=np.zeros_like(v),where=(hi-lo)>tol)
        standard[feature_cols]=np.divide(v-mu,sd,out=np.zeros_like(v),where=sd>tol)
    summary=dict(counts,grid_bins=n,sensors=stats,feature_windows=len(f),eligible_windows=len(ready),unknown_windows=int((f.load_state=='UNKNOWN').sum()),
                 on_windows=int((ready.load_state=='ON').sum()),off_windows=int((ready.load_state=='OFF').sum()),scaler_mode=mode,config=cfg,
                 note='Actual sensor inputs only. Gaps longer than configured are never filled. Unknown/mixed labels, partial windows and incomplete features are excluded from ML-ready exports.')
    transformed=signals[['time','sensor_name','unit','load_state','smoothed']].rename(columns={'smoothed':'value'}).dropna(subset=['value']).copy()
    transformed['transformed_value']=transformed['value']
    return dict(raw=raw.drop(columns=['bin']),signals=signals,joined=joined,features=f,minmax=minmax,standard=standard,transformed=transformed,rejects=rejects,summary=summary,scaler=scaler)

def csv_write(df,path):
    # Generated CSV text cells cannot execute spreadsheet formulae.
    df=df.copy()
    for col in df.select_dtypes(include=['object','string']).columns:
        df[col]=df[col].map(lambda v:"'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v)
    df.to_csv(path,index=False,date_format='%Y-%m-%dT%H:%M:%S.%fZ')

def save_outputs(result,folder):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    for key,filename in [('raw','raw_validated.csv'),('signals','cleaned_signals.csv'),('joined','resampled_joined.csv'),('features','features.csv'),('minmax','ml_ready_minmax.csv'),('standard','ml_ready_standard.csv'),('transformed','transformed.csv')]:
        csv_write(result[key],folder/filename)
    csv_write(pd.DataFrame(result['rejects'],columns=['source_file','source_line','reason','raw']),folder/'rejected.csv')
    for name,content in [('summary.json',result['summary']),('pipeline_config.json',result['summary']['config']),('scaler.json',result['scaler'])]:
        (folder/name).write_text(json.dumps(content,indent=2,allow_nan=False),encoding='utf-8')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',nargs='+',required=True,type=Path);p.add_argument('--config',required=True,type=Path)
    p.add_argument('--output',required=True,type=Path);p.add_argument('--scaler',type=Path)
    a=p.parse_args()
    try:
        if a.output.exists():raise Invalid('Output directory already exists; choose a new directory.')
        total=sum(f.stat().st_size for f in a.input)
        if total>MAX_BYTES:raise Invalid('Input exceeds 32 MiB.')
        result=run_pipeline([(f.name,f.read_bytes()) for f in a.input],json.loads(a.config.read_text()),json.loads(a.scaler.read_text()) if a.scaler else None)
        save_outputs(result,a.output)
        print(json.dumps(result['summary'],indent=2))
    except (Invalid,OSError,ValueError) as e:print(f'Pipeline failed: {e}',file=sys.stderr);return 1
    return 0
if __name__=='__main__':raise SystemExit(main())
