"""Session 10 camera-first Flask page. Read only equipment; no manual production entry."""
from __future__ import annotations
import atexit,json,math,os,threading,time,uuid,logging
import cv2
from flask import Blueprint,jsonify,render_template,request,Response,send_file
from . import session10_records as records
from .session10_iti_model import BoxClassifier
from .session10_vision import (InputError,finite,config,gray,foreground,Tracker,Track,overlay,update_quality)
from .session10_camera import CameraError,open_capture,device_list

session10_bp=Blueprint('session10',__name__)
@session10_bp.errorhandler(InputError)
def invalid(e):return jsonify(success=False,message=str(e)),400
@session10_bp.errorhandler(OSError)
def ioerror(e):return jsonify(success=False,message='Cannot access the camera or recording files. Check device and directory permissions.'),503

def body():
    d=request.get_json(silent=True)
    if not isinstance(d,dict):raise InputError('Expected JSON settings.')
    return d
def text(v,name,maxlen=200,empty=False):
    if not isinstance(v,str) or len(v.strip())>maxlen or (not empty and not v.strip()) or any(ord(c)<32 for c in v):raise InputError(f'Invalid {name}.')
    return v.strip()

class Telemetry:
    """Independent read-only subscriber; field mapping requires controller documentation."""
    def __init__(self,factory=None):
        self.lock=threading.RLock();self.client=None;self.status='Not configured';self.active=False;self.fields={};self.latest={};self.unit=None;self.generation=0;self.factory=factory;self.bad=0
    def start(self,d):
        host=text(d.get('host'),'broker host',253);port=finite(d.get('port',1883),'Broker port',1,65535)
        if port!=int(port):raise InputError('Port must be a whole number.')
        unit=text(d.get('unit',''),'speed unit',30);fields={}
        for metric in ('speed','count','rejects'):
            topic=text(d.get(metric+'_topic',''),metric+' topic',200,True)
            key=text(d.get(metric+'_field',''),metric+' JSON field',100,True)
            if topic:
                if '+' in topic or '#' in topic:raise InputError('Use exact confirmed topics, not wildcards.')
                fields[metric]=(topic,key)
        if 'speed' not in fields:raise InputError('Confirm a real belt-speed topic.')
        if d.get('confirmed') is not True:raise InputError('Confirm the topics, units and field mapping with the LineFX team.')
        with self.lock:
            if self.active:raise InputError('Disconnect the previous subscription first.')
            try:
                if self.factory:c=self.factory()
                else:
                    import paho.mqtt.client as mqtt
                    kw={'client_id':'aipa-s10-camera-'+uuid.uuid4().hex[:12]}
                    if hasattr(mqtt,'CallbackAPIVersion'):kw['callback_api_version']=mqtt.CallbackAPIVersion.VERSION2
                    c=mqtt.Client(**kw)
                user=os.getenv('SESSION10_MQTT_USERNAME');password=os.getenv('SESSION10_MQTT_PASSWORD')
                if user:c.username_pw_set(user,password)
                if os.getenv('SESSION10_MQTT_TLS')=='1':c.tls_set()
                self.generation+=1;gen=self.generation;self.fields=fields;self.unit=unit;self.latest={};self.bad=0
                self.active=True;self.status='Connecting';self.client=c
                def connected(client,userdata,flags,rc,*args):
                    with self.lock:
                        if not self.active or gen!=self.generation:return
                        if rc==0:
                            client.subscribe([(t,0) for t in sorted({v[0] for v in fields.values()})]);self.status='Subscribed; awaiting actual telemetry'
                        else:self.status='Broker rejected connection'
                def disconnected(client,userdata,*args):
                    with self.lock:
                        if gen==self.generation and self.active:self.status='Disconnected; reconnecting';self.latest={}
                def message(client,userdata,msg):
                    with self.lock:
                        if not self.active or gen!=self.generation or getattr(msg,'retain',False):return
                        try:
                            if len(msg.payload)>65536:raise ValueError()
                            payload=json.loads(msg.payload);matched=False
                            for metric,(topic,key) in fields.items():
                                if msg.topic!=topic:continue
                                try:
                                    v=payload.get(key) if key and isinstance(payload,dict) else (payload if not key else None)
                                    value=finite(v,metric,0,1e12)
                                    if metric!='speed' and value!=int(value):raise InputError('Noninteger count.')
                                    self.latest[metric]=(value,time.monotonic());matched=True
                                except InputError:self.bad+=1
                            if matched:self.status='Receiving controller telemetry (identity unverified)'
                        except (ValueError,TypeError,UnicodeError,RecursionError):self.bad+=1
                c.on_connect=connected;c.on_disconnect=disconnected;c.on_message=message
                c.connect_async(host,int(port),keepalive=30);c.loop_start()
            except Exception:
                self.active=False;self.client=None;self.status='MQTT setup failed'
                raise InputError('MQTT setup failed. Check broker, credentials and the existing paho-mqtt dependency.')
    def stop(self):
        with self.lock:
            c=self.client;self.client=None;self.active=False;self.generation+=1;self.status='Disconnected';self.latest={}
        if c:
            try:c.disconnect();c.loop_stop()
            except Exception:pass
    def snapshot(self):
        with self.lock:
            now=time.monotonic();out={k:(self.latest[k][0] if k in self.latest and now-self.latest[k][1]<5 else None) for k in ('speed','count','rejects')}
            return dict(out,unit=self.unit,status=self.status,active=self.active,bad_messages=self.bad)
TELEMETRY=Telemetry()

LOG=logging.getLogger(__name__)

class CameraRun:
    """Single-process camera lease, live-only frames and separately persisted runs."""
    def __init__(self,capture_factory=None,lease=None,no_frame_timeout=5):
        self.lock=threading.RLock();self.thread=None;self.shutdown=threading.Event()
        self.capture_factory=capture_factory or open_capture;self.lease=lease
        self.no_frame_timeout=no_frame_timeout;self.owner=object()
        self.preview=False;self.code='closed';self.status='Camera closed';self.frame=None;self.jpeg=None;self.frame_time=0.
        self.jpeg_time=0.;self.release_failed=False;self.reference=None;self.cfg=config({});self.run_id=None;self.current_id=None;self.run_started=0.
        self.tracker=Tracker();self.model=BoxClassifier();self.model_loading=False
        self.initialized=False;self.frames=0;self.detected=0;self.tracks=[];self.last_event=None;self.last_sample=0.;self.recent_speed=None
        self.backend=None;self.index=None;self.open_started=0.
    def initialize(self):
        with self.lock:
            if not self.initialized:records.recover();self.initialized=True
    def set_status(self,code,message):
        self.code=code;self.status=message
    def open(self,index,backend='usb'):
        i=finite(index,'Camera index',0,63)
        if i!=int(i):raise InputError('Camera index must be an integer.')
        if backend not in ('usb','csi'):raise InputError('Select USB/V4L2 or CSI/Picamera2.')
        self.initialize()
        with self.lock:
            if self.release_failed:raise InputError('Camera release failed; stop the app safely and restart before opening again.')
            if self.thread and self.thread.is_alive():raise InputError('Camera is already open or still closing.')
            if self.lease is None:
                from .camera import camera_service
                self.lease=camera_service
            if not self.lease.reserve_session10(self.owner):
                self.set_status('busy','Camera busy: another AIPA page owns the shared camera. Stop its preview and retry.')
                raise InputError(self.status)
            self.shutdown.clear();self.reference=None;self.frame=None;self.jpeg=None;self.jpeg_time=0;self.frame_time=0
            self.set_status('opening','Opening selected camera…');self.preview=False;self.frames=0;self.detected=0;self.tracks=[]
            self.backend=backend;self.index=int(i);self.open_started=time.monotonic()
            try:
                self.thread=threading.Thread(target=self.worker,args=(backend,int(i)),daemon=True,name='session10-camera')
                self.thread.start()
            except Exception:
                self.lease.release_session10(self.owner);self.set_status('error','Camera worker could not start.');raise
    def settings(self,d):
        new=config(d)
        with self.lock:
            if self.run_id:raise InputError('Stop the current run before changing settings.')
            if new!=self.cfg:self.reference=None;self.tracks=[]
            self.cfg=new;return self.cfg
    def require_recent(self):
        if not self.preview or self.frame is None or self.shutdown.is_set() or time.monotonic()-self.frame_time>2:
            raise InputError('Open the camera and wait for a fresh real frame.')
    def empty(self):
        with self.lock:
            if self.run_id:raise InputError('Stop recording before calibrating.')
            self.require_recent();self.reference=gray(self.frame);self.tracker=Tracker();self.tracks=[]
    def load_model(self,approved):
        with self.lock:
            if self.run_id or self.model_loading:raise InputError('Stop the run or wait for the current model load.')
            self.model_loading=True
        new=BoxClassifier()
        try:new.load(approved)
        except ValueError as e:raise InputError(str(e)) from e
        finally:
            with self.lock:self.model=new;self.model_loading=False
        return new.info()
    def start(self,label):
        self.initialize()
        with self.lock:
            self.require_recent()
            if self.run_id or self.model_loading:raise InputError('Stop the current run or wait for model loading.')
            if self.reference is None:raise InputError('Capture the empty belt reference before starting.')
            if not self.model.ready:raise InputError('Load the included ITI Session 11 box model before starting inspection.')
            c=dict(self.cfg,quality='ITI Session 11/12 TFLite box model',
                   model=self.model.info(),camera_backend=self.backend,camera_index=self.index)
            self.run_id=records.start_run(label,c);self.current_id=self.run_id;self.run_started=time.monotonic()
            self.last_sample=0.;self.last_event=None;self.recent_speed=None;self.tracker=Tracker();self.tracks=[]
            return self.run_id
    def finish(self,reason='operator stopped'):
        with self.lock:
            if self.run_id:
                records.stop_run(self.run_id,reason=reason);self.run_id=None
            self.tracks=[]
    def close(self):
        self.shutdown.set()
        self.finish()
        with self.lock:
            t=self.thread
            if t and t.is_alive():self.set_status('closing','Waiting for camera release…')
        if t and t.is_alive():t.join(2)
        with self.lock:
            if t and t.is_alive():
                self.set_status('closing','Camera release pending; driver read may be blocked. Do not open a second preview.')
            else:
                self.preview=False;self.jpeg=None;self.jpeg_time=0;self.reference=None
                if not self.release_failed:self.set_status('closed','Camera closed')
    def worker(self,backend,index):
        cap=None;error=False
        try:
            cap=self.capture_factory(backend,index)
            with self.lock:self.set_status('no_frame','Camera opened; waiting for first real frame.')
            last_good=time.monotonic()
            while not self.shutdown.is_set():
                ok,frame=cap.read()
                now=time.monotonic()
                if not ok or frame is None or getattr(frame,'ndim',0)!=3 or frame.shape[2]!=3 or frame.size==0:
                    with self.lock:
                        self.preview=False;self.frame=None;self.jpeg=None;self.jpeg_time=0;self.frame_time=0
                        self.set_status('no_frame','Camera opened but no fresh frame. Waiting for camera data.')
                        if self.run_id:
                            records.add_sample(self.run_id,time.time(),TELEMETRY.snapshot(),False)
                            self.finish('camera frame lost')
                        self.reference=None;self.tracks=[]
                    if now-last_good>=self.no_frame_timeout:raise CameraError('no_frame','Camera opened but did not deliver frames; released. Check cable/driver/format and retry.')
                    self.shutdown.wait(.15);continue
                if self.shutdown.is_set():break
                last_good=now;stamp=time.time()
                with self.lock:
                    if self.reference is not None and self.reference.shape!=frame.shape[:2]:
                        self.finish('frame dimensions changed');self.reference=None
                    self.frame=frame.copy();self.frame_time=now;self.preview=True;self.frames+=1
                    self.set_status('open','Camera open · real frames')
                    rid=self.run_id;tracker=self.tracker;reference=self.reference;cfg=dict(self.cfg);model=self.model
                # Image processing and inference outside the camera state lock.
                detections=foreground(frame,reference,cfg);events=[];tracks=[]
                if rid:
                    hits,tracks=tracker.update(detections,now,cfg,frame.shape)
                    crossed={h[0] for h in hits}
                    # Crossing objects take priority. Limit expensive inference on a Pi.
                    budget=2
                    single_box_view=len(tracks)==1
                    for tr in sorted(tracks,key=lambda tr:(tr.id not in crossed,-tr.d['progress'])):
                        if tr.counted and tr.id not in crossed:continue
                        if tr.ambiguous:tr.quality=('UNKNOWN','Overlapping or ambiguous track',None);continue
                        if not single_box_view:
                            tr.quality=('UNKNOWN','ITI Session 11 model needs one box in view at a time',None);continue
                        due=tr.id in crossed or (cfg['gate1']-.08<=tr.d['progress']<=cfg['gate2'] and now-tr.last_check>=.35)
                        if due and budget>0:
                            update_quality(tr,frame,model,now,force=tr.id in crossed)
                            budget-=1
                        elif tr.id in crossed:tr.quality=('UNKNOWN','Model processing capacity exceeded at gate',None)
                    byid={tr.id:tr for tr in tracks}
                    for key,d,elapsed,speed in hits:
                        tr=byid[key]
                        quality=tr.quality
                        if tr.ambiguous:quality=('UNKNOWN','Overlapping or ambiguous track',None)
                        events.append((key,d,elapsed,speed,quality))
                else:
                    tracks=[Track(i+1,p,now,p['progress']) for i,p in enumerate(detections)]
                img=overlay(frame,cfg,tracks,reference is not None,rid is not None)
                success,buf=cv2.imencode('.jpg',img,[cv2.IMWRITE_JPEG_QUALITY,78])
                with self.lock:
                    if self.shutdown.is_set():break
                    # Stop/reconfigure during inference must not append to a finished run.
                    if rid and rid==self.run_id:
                        for key,d,elapsed,speed,q in events:
                            status,reason,confidence=q
                            records.add_event(rid,key,stamp,status,reason,confidence,elapsed,speed,d['box'])
                            self.last_event=dict(track_id=key,result=status,reason=reason,confidence=confidence,transit_mps=speed,time=records.utc(stamp))
                            if speed is not None:self.recent_speed=(speed,now)
                        if now-self.last_sample>=1:
                            records.add_sample(rid,stamp,TELEMETRY.snapshot(),True);self.last_sample=now
                        if now-self.run_started>4*3600:self.finish('four-hour run limit')
                    self.detected=len(detections)
                    self.tracks=[dict(id=tr.id,result=tr.quality[0],reason=tr.quality[1],confidence=tr.quality[2],counted=tr.counted) for tr in tracks] if rid and rid==self.run_id else []
                    if success:self.jpeg=buf.tobytes();self.jpeg_time=now
                self.shutdown.wait(.025)
        except Exception as e:
            error=True
            LOG.warning('Session 10 camera worker stopped: %s',str(e),exc_info=True)
            with self.lock:
                self.set_status(e.code if isinstance(e,CameraError) else 'error',str(e) if isinstance(e,CameraError) else f'Camera or recording error ({type(e).__name__}); see Flask log.')
                try:self.finish('camera or recording error')
                except Exception:LOG.exception('Could not finalize Session 10 run')
        finally:
            release_error=False
            try:
                if cap is not None:cap.release()
            except Exception:
                release_error=True;LOG.exception('Session 10 camera release failed')
            finally:
                if not release_error:self.lease.release_session10(self.owner)
                with self.lock:
                    self.release_failed=release_error
                    self.preview=False;self.frame=None;self.frame_time=0;self.jpeg=None;self.jpeg_time=0;self.reference=None;self.tracks=[]
                    if release_error:self.set_status('release_error','Camera release failed; shut down the Flask app safely before reopening it.')
                    elif not error:self.set_status('closed','Camera closed')
    def snapshot(self,rid=None):
        self.initialize()
        with self.lock:
            active=self.run_id;selected=rid or self.current_id;speed=self.recent_speed
            message=self.status;code=self.code
            if self.code=='opening' and time.monotonic()-self.open_started>8:
                message='Camera driver open is taking too long. Close, wait for release, then check the camera/driver.';code='opening_timeout'
            elif self.code=='open' and time.monotonic()-self.frame_time>2:
                message='No fresh preview frame (slow inference or blocked camera read).';code='no_frame'
            status=dict(camera_status=message,camera_code=code,camera_owned=bool(self.release_failed or (self.thread and self.thread.is_alive())),
                        preview=self.preview,frame_fresh=self.preview and self.jpeg is not None and time.monotonic()-self.jpeg_time<=2,
                        reference_ready=self.reference is not None,recording=active is not None,active_run=active,current_run=selected,
                        frames=self.frames,detected=self.detected,model=self.model.info(),model_loading=self.model_loading,
                        tracks=list(self.tracks),backend=self.backend,index=self.index,last_event=self.last_event,telemetry=TELEMETRY.snapshot(),
                        transit_speed=(speed[0] if speed and time.monotonic()-speed[1]<10 else None),config=self.cfg)
        return dict(status=status,report=records.report(selected) if selected else None,runs=records.latest_runs(),comparison=records.comparison())

CAM=CameraRun()
atexit.register(TELEMETRY.stop)
atexit.register(CAM.close)

@session10_bp.get('/session/10')
def page():return render_template('session10.html')
@session10_bp.get('/api/session/10/status')
def status():return jsonify(success=True,**CAM.snapshot(request.args.get('run') or None))
@session10_bp.get('/api/session/10/cameras')
def cameras():return jsonify(success=True,devices=device_list())
@session10_bp.post('/api/session/10/camera/open')
def open_camera():
    d=body();CAM.open(d.get('index',os.getenv('CAMERA_INDEX','0')),d.get('backend','usb'));return jsonify(success=True)
@session10_bp.post('/api/session/10/camera/close')
def close_camera():CAM.close();return jsonify(success=True)
@session10_bp.post('/api/session/10/settings')
def settings():return jsonify(success=True,config=CAM.settings(body()))
@session10_bp.post('/api/session/10/calibrate/empty')
def empty():
    if body().get('confirmed') is not True:raise InputError('Confirm the belt is empty and safely stationary.')
    CAM.empty();return jsonify(success=True)
@session10_bp.post('/api/session/10/model/load')
def load_model():return jsonify(success=True,model=CAM.load_model(body().get('approved') is True))
@session10_bp.post('/api/session/10/run/start')
def start():return jsonify(success=True,run_id=CAM.start(body().get('label','A')))
@session10_bp.post('/api/session/10/run/stop')
def stop():CAM.finish();return jsonify(success=True)
@session10_bp.get('/api/session/10/frame')
def frame():
    with CAM.lock:
        if not CAM.preview or time.monotonic()-CAM.jpeg_time>2 or CAM.jpeg is None:return ('',204,{'Cache-Control':'no-store'})
        raw=CAM.jpeg
    return Response(raw,mimetype='image/jpeg',headers={'Cache-Control':'no-store'})
@session10_bp.post('/api/session/10/mqtt/start')
def mqtt_start():
    with CAM.lock:
        if CAM.run_id:raise InputError('Configure telemetry before starting a run.')
        TELEMETRY.start(body())
    return jsonify(success=True)
@session10_bp.post('/api/session/10/mqtt/stop')
def mqtt_stop():
    with CAM.lock:
        if CAM.run_id:raise InputError('Stop the run before changing telemetry.')
        TELEMETRY.stop()
    return jsonify(success=True)
@session10_bp.get('/api/session/10/export/<rid>')
def export(rid):return send_file(records.evidence(rid),mimetype='application/zip',as_attachment=True,download_name=f'LineFX_chart_pack_{rid[:8]}.zip')
@session10_bp.get('/api/session/10/export/<rid>/csv')
def export_csv(rid):return send_file(records.events_csv(rid),mimetype='text/csv',as_attachment=True,download_name=f'LineFX_events_{rid[:8]}.csv')
