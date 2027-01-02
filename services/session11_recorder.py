"""Read-only MQTT recorder for actual SenseFX JSON messages; independent of Session 6."""
from __future__ import annotations
import csv,json,os,time,threading,uuid,io
from datetime import datetime,timezone
from pathlib import Path
from collections import defaultdict,deque
from .session06_recorder import validate_mqtt_settings
from .session11_pipeline import sensor_name,load_label,stamp,whole,number,Invalid,MAX_BYTES,MAX_ROWS

FIELDS=['time','sensor_name','value','unit','load_state','label_source','time_source','received_at','topic']
def now():return datetime.now(timezone.utc).isoformat(timespec='microseconds').replace('+00:00','Z')
def new_client(client_id):
    import paho.mqtt.client as mqtt
    if hasattr(mqtt,'CallbackAPIVersion'):return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id=client_id)
    return mqtt.Client(client_id=client_id,clean_session=True)

def record_config(d):
    try:host,port,topic,user,pwd=validate_mqtt_settings(d.get('host'),d.get('port',1883),d.get('topic'),d.get('username',''),d.get('password',''))
    except ValueError as e:raise Invalid(str(e))
    if '+' in topic or '#' in topic:raise Invalid('Use one confirmed exact device topic; wildcard subscriptions can mix devices.')
    if d.get('confirmed') is not True:raise Invalid('Confirm the actual sensor topic and fields.')
    mode=d.get('format','readings')
    if mode not in ('readings','event','flat'):raise Invalid('Choose actual JSON message format.')
    sensors=d.get('sensors','')
    if isinstance(sensors,str):sensors=[x.strip() for x in sensors.split(',') if x.strip()]
    if not isinstance(sensors,list) or not 1<=len(sensors)<=12:raise Invalid('Enter 1–12 exact actual sensor names.')
    sensors=[sensor_name(x) for x in sensors]
    if len(set(sensors))!=len(sensors):raise Invalid('Sensor names must be unique.')
    units=d.get('units',{})
    if not isinstance(units,dict) or not set(units)<=set(sensors) or any(not isinstance(v,str) or len(v)>40 for v in units.values()):raise Invalid('Units must map selected sensor names to confirmed unit text.')
    import re
    if any(v and not re.fullmatch(r'[A-Za-z0-9°µμ%²³/._ -]{1,40}',v) for v in units.values()):raise Invalid('Invalid unit text.')
    label_field=str(d.get('label_field','')).strip()
    if len(label_field)>80 or label_field in sensors:raise Invalid('Load label field must be separate from sensor values.')
    label_mode=d.get('label_mode','operator')
    if label_mode not in ('operator','controller'):raise Invalid('Choose load labeling source.')
    if label_mode=='controller' and not label_field:raise Invalid('Enter the actual controller load-state field.')
    tz=str(d.get('timezone','Asia/Kolkata'))
    from zoneinfo import ZoneInfo
    try:ZoneInfo(tz)
    except Exception:raise Invalid('Invalid timezone for device timestamps.')
    return dict(host=host,port=port,topic=topic,username=user,password=pwd,format=mode,sensors=sensors,units=units,
                label_mode=label_mode,label_field=label_field,timezone=tz,duration=whole(d.get('duration',120),1,3600,'Duration (seconds)'),
                tls=d.get('tls') is True)

class Recorder:
    def __init__(self,root,client_factory=new_client,clock=time.monotonic):
        self.root=Path(root);self.client_factory=client_factory;self.clock=clock;self.lock=threading.RLock();self.thread=None
        self.active=False;self.phase='idle';self.message='Not connected';self.run_id=None;self.stop_event=threading.Event()
        self.client=None;self.config={};self.latest={};self.recent={};self.rows=0;self.bad=0;self.ignored=0;self.received_at=None
        self.started=None;self.started_tick=0.;self.ended=None;self.label='UNKNOWN';self.label_source='unconfirmed';self.reason='';self.file=None;self.writer=None
        self.bytes=0;self.packets=0;self.connected=False;self.label_events=0;self.last_packet_tick=None
    def manifest(self,state):
        folder=self.root/self.run_id
        data=dict(run_id=self.run_id,state=state,started=self.started,ended=self.ended,rows=self.rows,malformed=self.bad,ignored=self.ignored,
                  packets=self.packets,reason=self.reason,config={k:v for k,v in self.config.items() if k not in ('password','username')})
        tmp=folder/'recording.tmp';tmp.write_text(json.dumps(data,indent=2),encoding='utf-8');tmp.replace(folder/'recording.json')
    def event(self,label,source):
        self.label=label;self.label_source=source
        with (self.root/self.run_id/'load_events.csv').open('a',encoding='utf-8',newline='') as f:
            csv.writer(f).writerow([now(),label,source])
        self.label_events+=1
    def set_label(self,value):
        with self.lock:
            if not self.active or self.stop_event.is_set() or self.config['label_mode']!='operator':raise Invalid('Operator annotations are only allowed during an operator-labeled run.')
            if value not in ('ON','OFF','UNKNOWN'):raise Invalid('Choose ON, OFF or Unknown.')
            self.event(value,'operator annotation')
            return self.snapshot()
    def start(self,d):
        cfg=record_config(d)
        with self.lock:
            if self.active or (self.thread and self.thread.is_alive()):raise Invalid('Stop the previous recording first.')
            self.run_id=uuid.uuid4().hex;folder=self.root/self.run_id;folder.mkdir(parents=True,exist_ok=False)
            self.config=cfg;self.latest={};self.recent={s:deque(maxlen=1000) for s in cfg['sensors']}
            self.rows=self.bad=self.ignored=self.bytes=self.packets=self.label_events=0
            self.received_at=self.last_packet_tick=None;self.started=now();self.ended=None;self.started_tick=self.clock()
            self.connected=False;self.reason='';self.label='UNKNOWN';self.label_source='unconfirmed';self.stop_event.clear()
            self.phase='connecting';self.message='Connecting to actual MQTT broker';self.active=True
            try:
                (folder/'load_events.csv').write_text('time,load_state,label_source\n',encoding='utf-8')
                self.file=(folder/'raw_recording.csv').open('w',encoding='utf-8',newline='')
                self.writer=csv.DictWriter(self.file,fieldnames=FIELDS);self.writer.writeheader();self.file.flush()
                self.event('UNKNOWN','recording started');self.manifest('recording')
                self.thread=threading.Thread(target=self.worker,daemon=True,name='sensefx-session11');self.thread.start()
            except Exception:
                self.active=False
                if self.file:self.file.close();self.file=None
                self.reason='start failed';self.manifest('failed');raise
            return self.snapshot()
    def bad_message(self,reason):
        self.bad+=1
        # Log reason and timestamp only (never broker credentials or arbitrary payload).
        if self.bad<=500:
            with (self.root/self.run_id/'message_errors.csv').open('a',encoding='utf-8',newline='') as f:
                csv.writer(f).writerow([now(),str(reason)[:160]])
    def ingest(self,msg):
        with self.lock:
            if not self.active or self.stop_event.is_set():return
            if msg.topic!=self.config['topic'] or getattr(msg,'retain',False):self.ignored+=1;return
            if len(msg.payload)>65536:self.bad_message('Oversized MQTT message');return
            self.packets+=1;received=now()
            try:
                obj=json.loads(msg.payload)
                if not isinstance(obj,dict):raise Invalid('Expected a JSON object.')
                timestamp=obj.get('time',obj.get('timestamp'))
                if 'time' in obj or 'timestamp' in obj:
                    ts=stamp(timestamp,self.config['timezone']).isoformat().replace('+00:00','Z');ts_source='device timestamp'
                else:ts=received;ts_source='Pi receive time'
                mode=self.config['format']
                if mode=='event':values={obj.get('sensor_name',obj.get('sensor')):obj.get('value')}
                elif mode=='readings':values=obj.get('readings')
                else:values=obj
                if not isinstance(values,dict):raise Invalid('Message format does not match selected JSON format.')
                if self.config['label_mode']=='controller':
                    field=self.config['label_field'];label=load_label(obj.get(field,values.get(field)))
                    if label!=self.label:self.event(label,'controller message')
                    label_source='controller message' if label!='UNKNOWN' else 'unconfirmed'
                else:label=self.label;label_source=self.label_source
                wrote=0
                for name in self.config['sensors']:
                    if name not in values:continue
                    val=values[name]
                    # Preserve actual missing/text values for pipeline rejection, not made-up numeric values.
                    if isinstance(val,(dict,list,bool)):val=json.dumps(val,separators=(',',':'))
                    val='' if val is None else str(val)
                    if len(val)>250 or '\n' in val or '\r' in val:
                        self.bad_message('Invalid sensor value representation');continue
                    if val.lstrip().startswith(('=','+','-','@')) and not _is_numeric(val):
                        self.bad_message('Non-numeric unsafe value');continue
                    row=dict(time=ts,sensor_name=name,value=val,unit=self.config['units'].get(name,''),load_state=label,
                             label_source=label_source,time_source=ts_source,received_at=received,topic=msg.topic)
                    if self.rows>=MAX_ROWS or self.bytes+len(str(row).encode('utf-8'))>MAX_BYTES-512:
                        self.reason='recording size limit reached';self.stop_event.set();break
                    self.writer.writerow(row);self.rows+=1;self.bytes+=len(str(row).encode('utf-8'));wrote+=1
                    try:
                        actual=number(val,-1e12,1e12,'Sensor value')
                        self.latest[name]=dict(sensor_name=name,value=actual,unit=row['unit'],time=ts,time_source=ts_source,load_state=label,_tick=self.clock())
                        self.recent[name].append((ts,actual))
                    except Invalid:self.bad_message('Missing or non-numeric selected sensor value')
                if wrote:
                    self.received_at=received;self.last_packet_tick=self.clock();self.phase='receiving';self.message='Receiving selected actual sensor readings'
                    if self.rows%100<wrote:self.file.flush()
                else:self.ignored+=1
            except (ValueError,TypeError,UnicodeError,RecursionError) as exc:self.bad_message(str(exc))
    def worker(self):
        client=None;failed=False
        try:
            client=self.client_factory('aipa-s11-'+uuid.uuid4().hex[:12]);self.client=client
            if self.config['username']:client.username_pw_set(self.config['username'],self.config['password'] or None)
            if self.config['tls']:client.tls_set()
            self.config['password']='';self.config['username']=''
            def on_connect(c,u,flags,rc,*args):
                with self.lock:
                    if self.stop_event.is_set():return
                    if getattr(rc,'value',rc)==0:
                        self.connected=True
                        result=c.subscribe(self.config['topic'],qos=0)
                        self.phase='waiting';self.message='Subscribed; waiting for selected sensor data' if result[0]==0 else 'Subscription request failed'
                    else:self.phase='error';self.message='Broker rejected connection';self.reason='broker rejected connection';self.stop_event.set()
            def on_disconnect(c,u,*args):
                with self.lock:
                    self.connected=False
                    if not self.stop_event.is_set():
                        self.phase='disconnected';self.message='MQTT disconnected; attempting reconnect';self.label='UNKNOWN';self.label_source='unconfirmed after disconnect'
                        self.latest={};self.last_packet_tick=None
                        try:self.event('UNKNOWN','unconfirmed after disconnect')
                        except OSError:self.reason='recording write failed';self.stop_event.set()
            def on_message(c,u,msg):
                try:self.ingest(msg)
                except Exception as e:
                    with self.lock:self.reason='recording write failed';self.message='Recording write failed: '+type(e).__name__;self.stop_event.set()
            client.on_connect=on_connect;client.on_disconnect=on_disconnect;client.on_message=on_message
            client.connect_async(self.config['host'],self.config['port'],keepalive=30);client.loop_start()
            while not self.stop_event.wait(.2):
                with self.lock:
                    if self.clock()-self.started_tick>=self.config['duration']:
                        self.reason='duration reached';self.stop_event.set()
                    if self.connected and self.last_packet_tick is not None and self.clock()-self.last_packet_tick>5:
                        self.phase='waiting';self.message='No recent selected sensor readings'
        except Exception as e:
            failed=True;self.reason='MQTT setup failed';self.message=f'MQTT setup failed ({type(e).__name__}); check broker, TLS and dependencies.'
        finally:
            self.stop_event.set()
            if client:
                try:client.disconnect();client.loop_stop()
                except Exception:pass
            with self.lock:
                self.connected=False;self.active=False;self.ended=now()
                if self.file:
                    try:self.file.flush();os.fsync(self.file.fileno())
                    finally:self.file.close();self.file=None
                self.phase='failed' if failed or (self.reason and ('failed' in self.reason or 'rejected' in self.reason)) else 'stopped'
                self.reason=self.reason or 'operator stopped'
                if self.phase=='stopped':self.message='Recording stopped; raw file saved'
                self.config['password']='';self.config['username']=''
                self.manifest(self.phase);self.client=None
    def stop(self):
        with self.lock:
            if self.active:self.reason=self.reason or 'operator stopped';self.stop_event.set();self.phase='stopping';self.message='Waiting for recorder to finish'
            t=self.thread
        if t and t.is_alive():t.join(3)
        return self.snapshot()
    def snapshot(self):
        with self.lock:
            return dict(active=self.active,connected=self.connected,phase=self.phase,message=self.message,run_id=self.run_id,rows=self.rows,bad=self.bad,
                ignored=self.ignored,packets=self.packets,elapsed=round(self.clock()-self.started_tick,1) if self.active else None,
                label=self.label,label_mode=self.config.get('label_mode'),label_source=self.label_source,
                stale=not self.connected or self.last_packet_tick is None or self.clock()-self.last_packet_tick>5,
                latest=[{k:v for k,v in row.items() if k!='_tick'} for row in self.latest.values() if self.clock()-row['_tick']<=5],recent={k:list(v)[-250:] for k,v in self.recent.items()},reason=self.reason)

def _is_numeric(value):
    try:number(value,-1e12,1e12,'Value');return True
    except Invalid:return False
