"""Camera-based LineFX measurement; no generated measurements or actuator control."""
from __future__ import annotations
import math, time
from dataclasses import dataclass,field
from pathlib import Path
import cv2
import numpy as np
ROOT=Path(__file__).resolve().parent.parent
class InputError(ValueError):pass

def finite(value,name,lo,hi):
    try:n=float(value)
    except (TypeError,ValueError,OverflowError):raise InputError(f'{name} must be a number.')
    if isinstance(value,bool) or not math.isfinite(n) or not lo<=n<=hi:raise InputError(f'{name} must be between {lo} and {hi}.')
    return n

def config(data):
    if not isinstance(data,dict):raise InputError('Expected camera settings.')
    roi=data.get('roi',[.2,.05,.8,.95])
    if not isinstance(roi,list) or len(roi)!=4:raise InputError('ROI must contain four normalized coordinates.')
    roi=[finite(v,'ROI',0,1) for v in roi]
    if roi[2]-roi[0]<.12 or roi[3]-roi[1]<.12:raise InputError('Choose a larger belt region.')
    direction=data.get('direction','down')
    if direction not in ('down','up','left','right'):raise InputError('Choose a belt direction.')
    g1=finite(data.get('gate1',.25),'Entry gate',.05,.85)
    g2=finite(data.get('gate2',.72),'Count gate',.15,.95)
    if g2-g1<.15:raise InputError('Keep the count gate at least 15% downstream of entry.')
    dist=finite(data.get('distance_m',0) or 0,'Gate separation (m)',0,5)
    return {'roi':roi,'direction':direction,'threshold':int(finite(data.get('threshold',30),'Difference threshold',8,100)),
            'min_area':finite(data.get('min_area',.006),'Minimum area fraction',.001,.15),
            'distance_m':dist,'gate1':g1,'gate2':g2}

def rect(frame,cfg):
    h,w=frame.shape[:2];x,y,x2,y2=cfg['roi']
    return int(x*w),int(y*h),int(x2*w),int(y2*h)

def progress(cx,cy,bounds,direction):
    x,y,x2,y2=bounds
    if direction=='down':return (cy-y)/max(1,y2-y)
    if direction=='up':return (y2-cy)/max(1,y2-y)
    if direction=='right':return (cx-x)/max(1,x2-x)
    return (x2-cx)/max(1,x2-x)

def gray(frame):return cv2.GaussianBlur(cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY),(5,5),0)

def foreground(frame,reference,cfg):
    """Stationary camera + empty-belt image. Returns visible foreground contour geometry."""
    if reference is None or reference.shape!=frame.shape[:2]:return []
    x,y,x2,y2=rect(frame,cfg);base=reference[y:y2,x:x2];curr=gray(frame)[y:y2,x:x2]
    diff=cv2.absdiff(curr,base)
    mask=cv2.threshold(diff,cfg['threshold'],255,cv2.THRESH_BINARY)[1]
    mask=cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((3,3),np.uint8))
    mask=cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((7,7),np.uint8))
    contours,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    roi_area=(x2-x)*(y2-y);out=[]
    for c in contours:
        area=cv2.contourArea(c)
        if area<max(80,roi_area*cfg['min_area']) or area>roi_area*.72:continue
        bx,by,bw,bh=cv2.boundingRect(c)
        if min(bw,bh)<9:continue
        hull=cv2.contourArea(cv2.convexHull(c))
        box=(bx+x,by+y,bw,bh)
        out.append({'box':box,'center':(bx+x+bw/2,by+y+bh/2),'area':float(area),
                    'solidity':float(area/max(hull,1)),'extent':float(area/(bw*bh)),
                    'progress':progress(bx+x+bw/2,by+y+bh/2,(x,y,x2,y2),cfg['direction'])})
    return sorted(out,key=lambda d:d['progress'])[:40]

UNKNOWN=('UNKNOWN','Quality model not loaded',None)

def overlap(a,b):
    x,y,w,h=a; X,Y,W,H=b
    return max(0,min(x+w,X+W)-max(x,X))*max(0,min(y+h,Y+H)-max(y,Y)) > 0

def update_quality(track,frame,model,now,force=False):
    if track.ambiguous:
        track.quality=('UNKNOWN','Overlapping or ambiguous track',None);track.observations=[];return
    if not model.ready:track.quality=UNKNOWN;return
    if not force and now-track.last_check<.35:return
    track.last_check=now
    q=model.classify(frame,track.d)
    track.observations=(track.observations+[q])[-3:]
    # Session 11 predicts each physical box once using its supplied TFLite model.
    track.quality=q

@dataclass
class Track:
    id:int
    d:dict
    last_t:float
    first_p:float
    hits:int=1
    velocity:tuple=(0.,0.)
    gate_time:float|None=None
    counted:bool=False
    lost:bool=False
    ambiguous:bool=False
    quality:tuple=UNKNOWN
    observations:list=field(default_factory=list)
    last_check:float=-100.

class Tracker:
    """One part event only after the same track travels through two ordered gates."""
    def __init__(self):
        self.tracks={};self.next_id=1
    def update(self,detections,t,cfg,shape):
        h,w=shape[:2]
        available=set(self.tracks);used=set();pairs=[];events=[]
        # Predicted centroid nearest association; bound allowed displacement.
        for i,d in enumerate(detections):
            for k,tr in self.tracks.items():
                dt=t-tr.last_t
                if not 0<dt<=.65:continue
                cx,cy=tr.d['center'];vx,vy=tr.velocity
                px,py=cx+vx*dt,cy+vy*dt
                dx,dy=d['center'][0]-px,d['center'][1]-py
                distance=math.hypot(dx,dy)
                old_area=tr.d['area']
                if .35<=d['area']/max(old_area,1)<=2.8 and distance<=max(32,min(math.hypot(h,w)*.17,max(tr.d['box'][2:])*1.3+dt*60)):
                    pairs.append((distance,i,k))
        overlaps={i for i,d in enumerate(detections) for j,e in enumerate(detections) if i!=j and overlap(d['box'],e['box'])}
        for i,d in enumerate(detections):
            opts=sorted((dist,k) for dist,j,k in pairs if j==i)
            if len(opts)>1 and (opts[1][0]-opts[0][0]<max(10,.3*max(d['box'][2:])) or d['area']>1.45*min(self.tracks[k].d['area'] for _,k in opts)):
                overlaps.add(i)
                for _,k in opts:self.tracks[k].ambiguous=True
        for k,tr in self.tracks.items():
            opts=sorted((dist,i) for dist,i,j in pairs if j==k)
            if len(opts)>1 and opts[1][0]-opts[0][0]<max(10,.3*max(tr.d['box'][2:])):
                tr.ambiguous=True
                overlaps.update(i for _,i in opts[:2])
        for _,i,k in sorted(pairs):
            if i in used or k not in available:continue
            used.add(i);available.remove(k);d=detections[i];tr=self.tracks[k]
            p0=tr.d['progress'];p1=d['progress'];dt=t-tr.last_t
            if i in overlaps or tr.lost:tr.ambiguous=True
            vx=(d['center'][0]-tr.d['center'][0])/dt;vy=(d['center'][1]-tr.d['center'][1])/dt
            tr.velocity=(.6*vx+.4*tr.velocity[0],.6*vy+.4*tr.velocity[1])
            # Require observed upstream; no counting newly appeared objects near the finish gate.
            if tr.first_p<cfg['gate1']-.025 and p0<cfg['gate1']<=p1 and p1>p0 and not tr.counted:
                tr.gate_time=tr.last_t+dt*(cfg['gate1']-p0)/(p1-p0)
            if tr.gate_time is not None and p1<cfg['gate1']-.04 and not tr.counted:tr.gate_time=None
            if (not tr.counted and tr.gate_time is not None and p0<cfg['gate2']<=p1 and p1>p0 and tr.hits>=2):
                crossing=tr.last_t+dt*(cfg['gate2']-p0)/(p1-p0)
                elapsed=crossing-tr.gate_time
                if elapsed>0:
                    tr.counted=True
                    speed=cfg['distance_m']/elapsed if cfg['distance_m']>0 else None
                    events.append((tr.id,d,elapsed,speed))
            tr.d=d;tr.last_t=t;tr.hits+=1;tr.lost=False
        for i,d in enumerate(detections):
            if i in used:continue
            k=self.next_id;self.next_id+=1;self.tracks[k]=Track(k,d,t,d['progress'],ambiguous=i in overlaps)
        for k in list(self.tracks):
            if t-self.tracks[k].last_t>.65:del self.tracks[k]
            elif self.tracks[k].last_t<t:self.tracks[k].lost=True
        return events,[tr for tr in self.tracks.values() if not tr.lost]

def overlay(frame,cfg,tracks,reference_ready,recording):
    out=frame.copy();x,y,x2,y2=rect(frame,cfg)
    cv2.rectangle(out,(x,y),(x2,y2),(205,185,25),2)
    for key,col in [('gate1',(30,180,255)),('gate2',(50,220,80))]:
        p=cfg[key];direction=cfg['direction']
        if direction in ('down','up'):
            yy=int(y+(p if direction=='down' else 1-p)*(y2-y));a,b=(x,yy),(x2,yy)
        else:
            xx=int(x+(p if direction=='right' else 1-p)*(x2-x));a,b=(xx,y),(xx,y2)
        cv2.line(out,a,b,col,2);cv2.putText(out,'ENTRY' if key=='gate1' else 'COUNT',a,cv2.FONT_HERSHEY_SIMPLEX,.45,col,1,cv2.LINE_AA)
    for tr in tracks:
        bx,by,bw,bh=tr.d['box'];colour={'PERFECT':(40,200,70),'DAMAGED':(40,60,235),'UNKNOWN':(255,185,60)}[tr.quality[0]]
        cv2.rectangle(out,(bx,by),(bx+bw,by+bh),colour,2);cv2.putText(out,f'ID {tr.id} {tr.quality[0].title()}'+(f' {tr.quality[2]:.0%}' if tr.quality[2] is not None else '')+(' counted' if tr.counted else ''),(bx,max(14,by-5)),cv2.FONT_HERSHEY_SIMPLEX,.48,colour,1,cv2.LINE_AA)
    text='RECORDING' if recording else 'PREVIEW / CALIBRATION'
    if not reference_ready:text+=' | EMPTY BELT REFERENCE REQUIRED'
    cv2.rectangle(out,(0,0),(out.shape[1],26),(22,22,22),-1);cv2.putText(out,text,(5,18),cv2.FONT_HERSHEY_SIMPLEX,.43,(245,245,245),1,cv2.LINE_AA)
    return out
