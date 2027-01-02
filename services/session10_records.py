"""Persistent camera events, controller snapshots, summaries and static chart pack."""
from __future__ import annotations
import csv,io,json,math,sqlite3,time,uuid
from collections import Counter,defaultdict
from datetime import datetime,timezone
from pathlib import Path
from html import escape
from zipfile import ZipFile,ZIP_DEFLATED
from .session10_vision import ROOT,InputError
EXPORT=ROOT/'exports'/'session10_verified'
DB=EXPORT/'runs.sqlite3'
SCHEMA="""
CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,label TEXT NOT NULL CHECK(label IN ('A','B')),started REAL NOT NULL,ended REAL,end_reason TEXT,config TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,run_id TEXT NOT NULL REFERENCES runs(id),track_id INTEGER NOT NULL,ts REAL NOT NULL,result TEXT NOT NULL CHECK(result IN ('PERFECT','DAMAGED','UNKNOWN')),reason TEXT NOT NULL,confidence REAL,transit_seconds REAL NOT NULL,transit_mps REAL,box TEXT NOT NULL,UNIQUE(run_id,track_id));
CREATE TABLE IF NOT EXISTS samples(id INTEGER PRIMARY KEY,run_id TEXT NOT NULL REFERENCES runs(id),ts REAL NOT NULL,belt_speed REAL,speed_unit TEXT,controller_count REAL,controller_rejects REAL,camera_active INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS ev_run_time ON events(run_id,ts);
CREATE INDEX IF NOT EXISTS sm_run_time ON samples(run_id,ts);
"""
def connect():
    EXPORT.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(DB,timeout=5);c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON');c.executescript(SCHEMA);return c
def query(sql,args=()):
    c=connect()
    try:return [dict(r) for r in c.execute(sql,args)]
    finally:c.close()
def write(sql,args):
    c=connect()
    try:
        with c:c.execute(sql,args)
    finally:c.close()
def recover():
    # Previous process interruption: mark unfinished runs as interrupted using
    # the last known sample/event time, not a fabricated recording duration.
    write("""UPDATE runs SET end_reason='previous process interrupted',ended=MAX(started,COALESCE((SELECT MAX(ts) FROM samples WHERE run_id=runs.id),started),COALESCE((SELECT MAX(ts) FROM events WHERE run_id=runs.id),started)) WHERE ended IS NULL""",())
def start_run(label,settings,now=None):
    if label not in ('A','B'):raise InputError('Choose Run A or Run B.')
    rid=uuid.uuid4().hex
    write('INSERT INTO runs(id,label,started,config) VALUES (?,?,?,?)',(rid,label,time.time() if now is None else now,json.dumps(settings,allow_nan=False)))
    return rid
def stop_run(rid,now=None,reason='operator stopped'):write('UPDATE runs SET ended=?,end_reason=? WHERE id=? AND ended IS NULL',(time.time() if now is None else now,reason,rid))
def add_event(rid,track,stamp,result,reason,confidence,elapsed,speed,box):
    write('INSERT INTO events(run_id,track_id,ts,result,reason,confidence,transit_seconds,transit_mps,box) VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(run_id,track_id) DO NOTHING',
          (rid,track,stamp,result,reason,confidence,elapsed,speed,json.dumps(box)))
def add_sample(rid,stamp,telemetry,camera_active):
    write('INSERT INTO samples(run_id,ts,belt_speed,speed_unit,controller_count,controller_rejects,camera_active) VALUES (?,?,?,?,?,?,?)',
          (rid,stamp,telemetry.get('speed'),telemetry.get('unit'),telemetry.get('count'),telemetry.get('rejects'),int(camera_active)))
def utc(ts):return datetime.fromtimestamp(ts,timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
def bins(events,start,end,step,limit=None):
    # Clock-aligned intervals; include no-event intervals, mark partial boundaries.
    first=int(start//step)*step;last=int(end//step)*step
    if limit:first=max(first,last-(limit-1)*step)
    groups=defaultdict(list)
    for e in events:groups[int(e['ts']//step)*step].append(e)
    return [dict(time=utc(t),count=len(groups[t]),rejects=sum(e['result']=='DAMAGED' for e in groups[t]),
                 unknown=sum(e['result']=='UNKNOWN' for e in groups[t]),
                 reject_pct=(100*sum(e['result']=='DAMAGED' for e in groups[t])/len(groups[t])) if groups[t] and all(e['result']!='UNKNOWN' for e in groups[t]) else None,
                 partial=(t<start or t+step>end)) for t in range(first,last+1,step)]
def summarize(run,events,samples,now=None):
    end=run['ended'] if run['ended'] is not None else (time.time() if now is None else now)
    duration=max(0,end-run['started']);counter=Counter(e['result'] for e in events)
    n=len(events);unknown=counter['UNKNOWN'];reject=counter['DAMAGED'];passed=counter['PERFECT']
    reasons=Counter(e['reason'] for e in events if e['result']=='DAMAGED')
    speeds=[s['belt_speed'] for s in samples if s['belt_speed'] is not None]
    units={s['speed_unit'] for s in samples if s['belt_speed'] is not None}
    transits=[e['transit_mps'] for e in events if e['transit_mps'] is not None]
    active=end if run['ended'] is not None else (time.time() if now is None else now)
    return dict(id=run['id'],label=run['label'],started=utc(run['started']),start_ts=run['started'],ended=utc(run['ended']) if run['ended'] is not None else None,
                end_reason=run['end_reason'],duration_seconds=round(duration,2),total=n,perfect=passed,damaged=reject,passed=passed,rejected=reject,unknown=unknown,
                reject_pct=(100*reject/n) if n and unknown==0 else None,
                classified_reject_pct=(100*reject/(passed+reject)) if passed+reject else None,
                last_minute=sum(active-60<e['ts']<=active for e in events),
                average_parts_min=60*n/duration if duration>0 else None,
                belt_speed_mean=sum(speeds)/len(speeds) if speeds and len(units)==1 else None,
                belt_speed_unit=next(iter(units)) if len(units)==1 else None,
                transit_mps_mean=sum(transits)/len(transits) if transits else None,
                camera_sample_count=sum(s['camera_active'] for s in samples),sample_count=len(samples),
                reasons=[{'reason':k,'count':v} for k,v in reasons.most_common()],
                quality=json.loads(run['config']).get('quality','unknown'))
def load(rid):
    if not isinstance(rid,str) or len(rid)!=32 or any(c not in '0123456789abcdef' for c in rid):raise InputError('Unknown run.')
    rows=query('SELECT * FROM runs WHERE id=?',(rid,))
    if not rows:raise InputError('Run not found.')
    return rows[0],query('SELECT * FROM events WHERE run_id=? ORDER BY ts,id',(rid,)),query('SELECT * FROM samples WHERE run_id=? ORDER BY ts,id',(rid,))
def latest_runs():
    return query('SELECT id,label,started,ended FROM runs ORDER BY started DESC LIMIT 30')
def compact(seq,n=360):
    if len(seq)<=n:return seq
    return [seq[round(i*(len(seq)-1)/(n-1))] for i in range(n)]
def report(rid):
    run,events,samples=load(rid);summary=summarize(run,events,samples);end=run['ended'] or time.time()
    mins=bins(events,run['started'],end,60,limit=360);hour=bins(events,run['started'],end,3600,limit=168)
    # Sample zero counts at start, then event-wise cumulative rejects.
    running=[dict(time=utc(run['started']),rejects=0)];r=0
    for e in events:
        r+=e['result']=='DAMAGED';running.append(dict(time=utc(e['ts']),rejects=r))
    running.append(dict(time=utc(end),rejects=r))
    speed=[dict(time=utc(s['ts']),speed=s['belt_speed'],unit=s['speed_unit']) for s in samples]
    transit=[dict(time=utc(e['ts']),speed=e['transit_mps']) for e in events if e['transit_mps'] is not None]
    return dict(summary=summary,minutes=mins,hours=hour,cumulative=compact(running),speed=compact(speed),transit=compact(transit),
                events=[dict(e,time=utc(e['ts'])) for e in events[-60:]][::-1])
def comparison():
    output=[]
    for label in ['A','B']:
        found=query('SELECT id FROM runs WHERE label=? AND ended IS NOT NULL ORDER BY started DESC LIMIT 1',(label,))
        if found:run,events,samples=load(found[0]['id']);output.append(summarize(run,events,samples))
    return output
def csv_data(rows,fields):
    buf=io.StringIO(newline='');writer=csv.DictWriter(buf,fieldnames=fields,extrasaction='ignore');writer.writeheader()
    for row in rows:
        cleaned={}
        for k in fields:
            v=row.get(k)
            if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')):v="'"+v
            cleaned[k]=v
        writer.writerow(cleaned)
    return buf.getvalue().encode('utf-8')

def svg_chart(title,xlabel,ylabel,caption,rows,xkey,ykey,mode='line'):
    """Offline standalone SVG, with escaped data labels, axes, and caption."""
    W,H=920,465;left,right,top,bottom=90,890,64,342
    def esc(x):return escape(str(x))
    p=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}"><rect width="100%" height="100%" fill="white"/><g font-family="sans-serif" fill="#17334a">',f'<text x="28" y="36" font-size="22" font-weight="bold">{esc(title)}</text>']
    vals=[float(r[ykey]) for r in rows if isinstance(r.get(ykey),(int,float)) and math.isfinite(r[ykey])]
    if not vals:p.append('<text x="90" y="170" font-size="19">No verified data available</text>')
    elif mode=='pie':
        total=sum(vals);cx,cy,R=290,205,120;angle=-math.pi/2
        palette=['#137c9d','#d57745','#2b9569','#8c73bd','#d4a83d','#778899']
        for i,r in enumerate(rows):
            v=r.get(ykey,0);a=angle+2*math.pi*v/total if total else angle
            colour=palette[i%len(palette)]
            if v==total and total:p.append(f'<circle cx="{cx}" cy="{cy}" r="{R}" fill="{colour}"/>')
            elif v>0:
                p.append(f'<path d="M{cx},{cy} L{cx+R*math.cos(angle):.3f},{cy+R*math.sin(angle):.3f} A{R},{R} 0 {int(a-angle>math.pi)} 1 {cx+R*math.cos(a):.3f},{cy+R*math.sin(a):.3f} Z" fill="{colour}"/>')
            if i<12:p.append(f'<rect x="480" y="{78+i*22}" width="13" height="13" fill="{colour}"/><text x="505" y="{90+i*22}" font-size="13">{esc(str(r[xkey])[:40])} — {v/total*100:.1f}%</text>')
            angle=a
    elif mode=='bar' and xkey=='reason':
        # Horizontal bars leave room for actual rejection text rather than abbreviations.
        shown=rows[:10]; maxv=max(vals) or 1; barleft=350; scale=(right-barleft-35)/maxv
        for i,r in enumerate(shown):
            yy=64+i*25; v=r.get(ykey,0)
            p.append(f'<text x="340" y="{yy+14}" text-anchor="end" font-size="12">{esc(str(r[xkey])[:47])}</text><rect x="{barleft}" y="{yy}" width="{v*scale:.2f}" height="17" fill="#187b9e"><title>{esc(r[xkey])}: {v}</title></rect><text x="{barleft+v*scale+5:.2f}" y="{yy+14}" font-size="12">{v}</text>')
        p.append(f'<text x="{barleft}" y="342" font-size="12">{esc(ylabel)}</text>')
        if len(rows)>10:p.append('<text x="28" y="375" font-size="12">Top 10 reasons shown; full counts in summary.json.</text>')
    elif mode=='number':
        p.append(f'<text x="90" y="205" font-size="52" font-weight="bold">{vals[-1]:.4g} {esc(ylabel)}</text>')
    else:
        ymax=max(max(vals)*1.05,1); ymin=0
        p.append(f'<path d="M{left} {top} V{bottom} H{right}" stroke="#8296a7" fill="none"/>')
        def y(v):return bottom-(v-ymin)/(ymax-ymin)*(bottom-top)
        for i in range(5):
            v=ymax*i/4;yy=y(v)
            p.append(f'<line x1="{left}" x2="{right}" y1="{yy:.2f}" y2="{yy:.2f}" stroke="#dbe5eb"/><text x="{left-8}" y="{yy+4:.2f}" text-anchor="end" font-size="12">{v:.3g}</text>')
        n=len(rows);dx=(right-left)/max(n,1)
        times=[]
        if mode=='line':
            try:times=[datetime.fromisoformat(v[xkey].replace('Z','+00:00')).timestamp() for v in rows]
            except (ValueError,TypeError,KeyError):times=[]
        def xx(i):
            if times and times[-1]>times[0]:return left+(right-left)*(times[i]-times[0])/(times[-1]-times[0])
            return left+dx*(i+.5)
        if mode=='bar':
            for i,r in enumerate(rows):
                v=r.get(ykey)
                if v is not None:p.append(f'<rect x="{xx(i)-dx*.32:.2f}" y="{y(v):.2f}" width="{dx*.64:.2f}" height="{bottom-y(v):.2f}" fill="#187b9e"/>')
        else:
            segment=[]
            def add_seg(seg):
                if len(seg)>1:p.append('<polyline points="'+ ' '.join(seg)+'" stroke="#187b9e" stroke-width="2.5" fill="none"/>')
            for i,r in enumerate(rows):
                v=r.get(ykey)
                if v is None:add_seg(segment);segment=[];continue
                segment.append(f'{xx(i):.2f},{y(v):.2f}')
                if n<80:p.append(f'<circle cx="{xx(i):.2f}" cy="{y(v):.2f}" r="2.5" fill="#187b9e"/>')
            add_seg(segment)
        ticks=range(n) if n<7 else sorted({round(i*(n-1)/5) for i in range(6)})
        for i in ticks:
            lab=str(rows[i][xkey]);lab=lab[11:16] if 'T' in lab and lab.endswith('Z') else lab[:17]
            p.append(f'<text x="{xx(i):.2f}" y="{bottom+17}" font-size="11" text-anchor="middle">{esc(lab)}</text>')
        p.append(f'<text x="{(left+right)//2}" y="{bottom+42}" font-size="13" text-anchor="middle">{esc(xlabel)}</text><text transform="translate(19 {(top+bottom)//2}) rotate(-90)" font-size="13" text-anchor="middle">{esc(ylabel)}</text>')
    import textwrap
    for i,line in enumerate(textwrap.wrap(caption,111)[:3]):p.append(f'<text x="28" y="{405+i*18}" font-size="13">{esc(line)}</text>')
    p.append('</g></svg>');return ''.join(p).encode()
def events_csv(rid):
    run,events,_=load(rid)
    if run['ended'] is None:raise InputError('Stop the run before downloading CSV.')
    return io.BytesIO(csv_data([dict(e,time=utc(e['ts'])) for e in events],['time','track_id','result','reason','confidence','transit_seconds','transit_mps','box']))

def evidence(rid):
    run,events,samples=load(rid)
    if run['ended'] is None:raise InputError('Stop recording before exporting the final chart pack.')
    s=summarize(run,events,samples);end=run['ended'];mins=bins(events,run['started'],end,60);hours=bins(events,run['started'],end,3600)
    cumulative=[dict(time=utc(run['started']),rejects=0)];r=0
    for e in events:r+=e['result']=='DAMAGED';cumulative.append(dict(time=utc(e['ts']),rejects=r))
    cumulative.append(dict(time=utc(end),rejects=r))
    compare=comparison()
    specs=[
      ('01_parts_per_minute.svg','Parts processed per minute','Minute (UTC)','Parts in minute','Camera track crossings per wall-clock minute; first and last intervals may be partial.',compact(mins),'time','count','line'),
      ('02_running_rejects.svg','Running total of detected rejects','Time (UTC)','Confirmed rejects (parts)','Counts only model-classified Damaged objects; Unknown is not counted as Damaged.',compact(cumulative),'time','rejects','line'),
      ('03_reject_reasons.svg','Reject reasons by count','Reason','Rejected parts','Reasons recorded by the approved local quality model. Unknown quality is excluded.',s['reasons'],'reason','count','bar'),
      ('04_belt_speed.svg','Mean reported belt speed','',s['belt_speed_unit'] or 'unit unverified','Mean of valid controller speed samples; no camera-derived transit estimate is represented as belt speed.',[{'reading':'Mean','speed':s['belt_speed_mean']}],'reading','speed','number'),
      ('05_hourly_output.svg','Hourly production output','Hour (UTC)','Parts in hour','Camera track crossings aggregated by clock hour; boundary hours may be partial.',compact(hours),'time','count','bar'),
      ('06_reject_percentage.svg','Reject percentage over time','Minute (UTC)','Reject percentage (%)','Rejected / all counted parts × 100. Missing if a bin has unknown quality or no parts.',compact(mins),'time','reject_pct','line'),
      ('07_reason_share.svg','Reasons as share of all known rejects','Reason','Share (%)','Share of known rejected events only. No data if no rejects.',s['reasons'],'reason','count','pie')]
    files={'events.csv':csv_data([dict(e,time=utc(e['ts'])) for e in events],['time','track_id','result','reason','confidence','transit_seconds','transit_mps','box']),
           'telemetry.csv':csv_data([dict(e,time=utc(e['ts'])) for e in samples],['time','belt_speed','speed_unit','controller_count','controller_rejects','camera_active']),
           'minute_output.csv':csv_data(mins,['time','count','rejects','unknown','reject_pct','partial']),
           'hourly_output.csv':csv_data(hours,['time','count','partial']),
           'summary.json':json.dumps(s,indent=2,allow_nan=False).encode(),
           'run_config.json':json.dumps(json.loads(run['config']),indent=2).encode(),
           'run_comparison.csv':csv_data(compare,['label','started','duration_seconds','total','perfect','damaged','unknown','reject_pct','average_parts_min','belt_speed_mean','belt_speed_unit','transit_mps_mean','quality'])}
    captions=[]
    for name,title,xlabel,ylabel,caption,rows,xkey,ykey,mode in specs:
        files[name]=svg_chart(title,xlabel,ylabel,caption,rows,xkey,ykey,mode);captions.append(f'{name}: {caption}')
    files['captions.txt']=('\n'.join(captions)+'\n').encode()
    stream=io.BytesIO()
    with ZipFile(stream,'w',ZIP_DEFLATED) as z:
        for name,data in files.items():z.writestr(name,data)
    stream.seek(0);return stream
