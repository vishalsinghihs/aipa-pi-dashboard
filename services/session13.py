"""ML-02: actual 200-reading statistics worksheet."""
from flask import Blueprint,jsonify
import pandas as pd
import io,html
from pathlib import Path
from . import sensefx_ml_data as data,sensefx_ml_export as export
from .session13_statistics import summarize,histogram,check_manual
session13_bp=Blueprint('session13',__name__)
data.install_shared_routes(session13_bp,13);export.attach(session13_bp,13)

def analyze(d):
    baseline,raw=data.load_run(d.get('baseline'))
    sensors=d.get('sensors')
    if not isinstance(sensors,list) or len(sensors)!=2 or len(set(sensors))!=2:raise data.Invalid('Choose exactly two different sensors.')
    names=[data.ds.sensor_name(x) for x in sensors]
    roles=d.get('roles',{})
    if not isinstance(roles,dict) or set(roles.keys())!=set(names) or set(roles.values())!={'steady','changing'}:raise data.Invalid('Assign one sensor steady and the other changing.')
    df=pd.read_csv(io.BytesIO(raw))
    after_meta=None;after_df=None;disturbed=d.get('disturbed')
    if d.get('after'):
        after_meta,after_raw=data.load_run(d['after'])
        if after_meta['id']==baseline['id'] or disturbed not in names:raise data.Invalid('Choose a separate after recording and the disturbed sensor.')
        if pd.Timestamp(after_meta['start'])<=pd.Timestamp(baseline['end']):raise data.Invalid('After recording must begin after the baseline recording ends.')
        after_df=pd.read_csv(io.BytesIO(after_raw))
    outcomes=[]
    for name in names:
        rows=df[df.sensor_name==name].sort_values('time').head(200)
        if len(rows)<200:raise data.Invalid(f'{name}: {len(rows)} valid readings; 200 required.')
        vals=rows.value.to_numpy(float);unit=baseline['sensors'][name]['unit'];comparison=None;after_values=None
        if after_df is not None and name==disturbed:
            if name not in after_meta['sensors'] or after_meta['sensors'][name]['unit']!=unit:raise data.Invalid('Disturbed sensor missing or unit mismatch.')
            other=after_df[after_df.sensor_name==name].sort_values('time').head(200)
            if len(other)<200:raise data.Invalid('After recording needs 200 valid readings of the disturbed sensor.')
            after_values=other.value.to_numpy(float);comparison=summarize(after_values)
        outcomes.append(dict(sensor=name,role=roles[name],unit=unit,before=summarize(vals),subset=summarize(vals[:20]),subset_values=vals[:20].tolist(),
            after=comparison,histogram=histogram(vals,after_values),before_values=vals.tolist(),after_values=after_values.tolist() if after_values is not None else None))
    return dict(baseline=baseline,after_recording=after_meta,disturbed=disturbed,results=outcomes,variance_convention='population (ddof=0)',manual_tolerance=.005)
@session13_bp.post('/api/session/13/analyze')
def run():return jsonify(success=True,**analyze(data.body()))
@session13_bp.post('/api/session/13/worksheet')
def worksheet():
    d=data.body();report=analyze(d);entries=d.get('answers')
    if report['after_recording'] is None:raise data.Invalid('Record a separate after-disturbance run before exporting the completed worksheet.')
    if not isinstance(entries,dict):raise data.Invalid('Complete the hand-calculation and interpretation worksheet.')
    results=[];worksheet_rows=[];raw_rows=[];hrows=[]
    for r in report['results']:
        n=r['sensor'];entry=entries.get(n,{})
        if not isinstance(entry,dict):raise data.Invalid('Invalid worksheet answers.')
        manual=check_manual(r['subset_values'],entry)
        if any(manual[k]['entered'] is None or manual[k]['entered']=='' for k in manual):raise data.Invalid(f'{n}: complete all three hand calculations.')
        normal=data.text(entry.get('normal',''),'Normal-running interpretation',500)
        problem=data.text(entry.get('problem',''),'Problem interpretation',500)
        results.append(dict(sensor=n,manual=manual,normal=normal,problem=problem))
        for i,v in enumerate(r['before_values'],1):raw_rows.append(dict(sensor=n,condition='before',index=i,value=v,unit=r['unit']))
        for i,v in enumerate(r['after_values'] or [],1):raw_rows.append(dict(sensor=n,condition='after',index=i,value=v,unit=r['unit']))
        for phase,stats in [('before',r['before']),('hand_subset_expected',r['subset']),('after',r['after'])]:
            if stats:worksheet_rows.append(dict(sensor=n,role=r['role'],condition=phase,unit=r['unit'],**{**stats,'modes':json_modes(stats['modes'])}))
        for i,count in enumerate(r['histogram']['before']):hrows.append(dict(sensor=n,bin_left=r['histogram']['edges'][i],bin_right=r['histogram']['edges'][i+1],before=count,after=r['histogram']['after'][i] if r['histogram']['after'] is not None else None))
    report['worksheet']=results
    sections=[]
    for r,a in zip(report['results'],results):
        e=html.escape;sections.append(f'<h2>{e(r["sensor"])} ({e(r["unit"])})</h2><p>Role: {e(r["role"])}</p><p>First 20 actual values: {e(", ".join(map(str,r["subset_values"])))}</p><pre>{e(str(r["before"]))}</pre><p>Hand answers: {e(str(a["manual"]))}</p><p>After: {e(str(r["after"]))}</p><p>Normal: {e(a["normal"])}</p><p>Problem: {e(a["problem"])}</p>')
    doc='<!doctype html><meta charset="utf-8"><title>Session 13 statistics worksheet</title><style>body{font:16px system-ui;max-width:850px;margin:40px auto}pre{white-space:pre-wrap}</style><h1>ML-02 Statistics worksheet</h1><p>Population variance · 200 actual readings per sensor; hand calculations checked on the same first 20.</p>'+''.join(sections)
    files={'worksheet.html':doc,'worksheet.json':export.jbytes(report),'statistics.csv':data.csvbytes(pd.DataFrame(worksheet_rows)),
           'selected_readings.csv':data.csvbytes(pd.DataFrame(raw_rows)),'histograms.csv':data.csvbytes(pd.DataFrame(hrows)),
           'statistics_code.py':Path(__file__).with_name('session13_statistics.py').read_bytes()}
    i,url=export.create(13,files)
    return jsonify(success=True,run_id=i,url=url,checks=results)
def json_modes(m):return ', '.join(map(str,m)) if m else 'No exact mode'
@session13_bp.post('/api/session/13/check')
def check():
    d=data.body();report=analyze(d);answers=d.get('answers',{})
    if not isinstance(answers,dict):raise data.Invalid('Invalid worksheet answers.')
    return jsonify(success=True,checks=[dict(sensor=r['sensor'],manual=check_manual(r['subset_values'],answers.get(r['sensor'],{}))) for r in report['results']])
