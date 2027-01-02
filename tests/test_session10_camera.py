"""Session 10 tests. No real camera, broker, model weights, or production export files."""
import csv,io,os,tempfile,time,unittest,errno,struct
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
from zipfile import ZipFile
import numpy as np
from flask import Flask
from services import session10 as api,session10_records as records
from services.session10_iti_model import BoxClassifier
from services.camera import CameraService
from services.session10_camera import CameraError,v4l2_check,USBCapture
from services.session10_vision import Tracker,config,Track,update_quality,foreground,gray,InputError

FRAME=np.full((480,640,3),220,np.uint8)

def wait_for(fn,timeout=3):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if fn():return
        time.sleep(.02)
    raise AssertionError('Timed out waiting for worker')

class MockCapture:
    def __init__(self,frames=True):self.frames=frames;self.released=False
    def read(self):time.sleep(.01);return (True,FRAME.copy()) if self.frames else (False,None)
    def release(self):self.released=True

class TemporaryRecords(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.patch=patch.multiple(records,EXPORT=Path(self.tmp.name),DB=Path(self.tmp.name)/'runs.sqlite3');self.patch.start()
    def tearDown(self):self.patch.stop();self.tmp.cleanup()

class AdapterTests(unittest.TestCase):
    def test_v4l2_missing_busy_and_permission(self):
        for err,code in [(errno.ENOENT,'missing'),(errno.EBUSY,'busy'),(errno.EACCES,'permission')]:
            with self.subTest(code=code),patch('services.session10_camera.sys.platform','linux'),patch('services.session10_camera.os.open',side_effect=OSError(err,'test')):
                with self.assertRaises(CameraError) as cm:v4l2_check(0)
                self.assertEqual(cm.exception.code,code)
    def test_v4l2_metadata_node_rejected_and_fd_closed(self):
        def query(fd,req,buf,mutate):struct.pack_into('=II',buf,84,0x80000000,0x00800000)
        with patch('services.session10_camera.sys.platform','linux'),patch('services.session10_camera.os.open',return_value=99),patch('fcntl.ioctl',side_effect=query),patch('services.session10_camera.os.close') as close:
            with self.assertRaises(CameraError) as cm:v4l2_check(1)
            self.assertEqual(cm.exception.code,'unsupported');close.assert_called_once_with(99)
    def test_opencv_failed_open_releases_capture(self):
        cap=NS(isOpened=lambda:False,release=unittest.mock.Mock())
        with patch('services.session10_camera.v4l2_check'),patch('services.session10_camera.cv2.VideoCapture',return_value=cap):
            with self.assertRaises(CameraError) as cm:USBCapture(0)
            self.assertEqual(cm.exception.code,'busy_or_unavailable');cap.release.assert_called_once()

class ModelTests(unittest.TestCase):
    class FakeInterpreter:
        def __init__(self,**kwargs):self.input=None
        def allocate_tensors(self):pass
        def get_input_details(self):return [dict(shape=np.array([1,36,48,3]),dtype=np.float32,index=0)]
        def get_output_details(self):return [dict(shape=np.array([1,2]),dtype=np.float32,index=1)]
        def set_tensor(self,index,value):self.input=value
        def invoke(self):pass
        def get_tensor(self,index):return np.array([[.15,.85]],dtype=np.float32)
    def test_included_session11_model_shape_and_score(self):
        model=BoxClassifier();model.load(True,interpreter_type=self.FakeInterpreter)
        score,elapsed=model.score(np.full((36,48,3),128,dtype=np.float32))
        self.assertAlmostEqual(score,.85,places=5);self.assertGreaterEqual(elapsed,0)
        self.assertEqual(model.info()['classes'],['Damaged','Perfect'])
        self.assertEqual(model.info()['threshold'],.80)
    def test_load_needs_confirmation(self):
        with self.assertRaises(ValueError):BoxClassifier().load(False,interpreter_type=self.FakeInterpreter)

class CameraTests(TemporaryRecords):
    def setUp(self):
        super().setUp();self.lease=CameraService();self.cap=MockCapture();self.cam=api.CameraRun(lambda b,i:self.cap,self.lease,.16)
        class UnknownModel:
            ready=True
            def info(self):return dict(ready=True,status='mock',path='mock',sha256='test',classes=['Damaged','Perfect'],threshold=.8,runtime='test')
            def classify(self,*args):return ('UNKNOWN','test model result',None)
        self.cam.model=UnknownModel()
    def tearDown(self):self.cam.close();super().tearDown()
    def test_busy_other_page(self):
        self.lease.camera=NS(isOpened=lambda:True)
        with self.assertRaises(InputError):self.cam.open(0)
        self.assertEqual(self.cam.code,'busy');self.assertIsNone(self.cam.thread)
    def test_lease_blocks_other_page_and_releases(self):
        self.cam.open(0);wait_for(lambda:self.cam.jpeg is not None)
        self.assertFalse(self.lease.start(0));self.assertEqual(self.cam.code,'open')
        self.cam.empty();self.assertIsNotNone(self.cam.reference)
        self.cam.close();self.assertTrue(self.cap.released)
        self.assertTrue(self.lease.reserve_session10('other'));self.lease.release_session10('other')
    def test_open_failure_releases(self):
        self.cam.capture_factory=lambda b,i:(_ for _ in ()).throw(CameraError('unsupported','unsupported camera'))
        self.cam.open(0);wait_for(lambda:not self.cam.thread.is_alive())
        self.assertEqual(self.cam.code,'unsupported');self.assertTrue(self.lease.reserve_session10('other'))
        self.lease.release_session10('other')
    def test_driver_busy_releases(self):
        self.cam.capture_factory=lambda b,i:(_ for _ in ()).throw(CameraError('busy','camera busy'))
        self.cam.open(0);wait_for(lambda:not self.cam.thread.is_alive())
        self.assertEqual(self.cam.code,'busy');self.assertTrue(self.lease.reserve_session10('other'))
        self.lease.release_session10('other')
    def test_no_frame_releases(self):
        self.cap.frames=False;self.cam.open(0);wait_for(lambda:not self.cam.thread.is_alive())
        self.assertEqual(self.cam.code,'no_frame');self.assertTrue(self.cap.released);self.assertIsNone(self.cam.jpeg)
        self.assertTrue(self.lease.reserve_session10('other'));self.lease.release_session10('other')
    def test_frame_loss_stops_run(self):
        self.cam.open(0);wait_for(lambda:self.cam.jpeg is not None)
        self.cam.empty();rid=self.cam.start('A');self.cap.frames=False
        wait_for(lambda:not self.cam.thread.is_alive())
        self.assertIsNone(self.cam.run_id);self.assertEqual(records.report(rid)['summary']['end_reason'],'camera frame lost')
    def test_release_exception_keeps_lease(self):
        self.cap.release=lambda:(_ for _ in ()).throw(RuntimeError('mock release failure'))
        self.cam.open(0);wait_for(lambda:self.cam.jpeg is not None);self.cam.close()
        self.assertEqual(self.cam.code,'release_error');self.assertFalse(self.lease.reserve_session10('other'))
        with self.assertRaises(InputError):self.cam.open(0)
    def test_worker_counts_actual_test_frames_without_model(self):
        self.cam.open(0);wait_for(lambda:self.cam.jpeg is not None);self.cam.empty()
        seq=[.10,.18,.28,.40,.53,.65,.74,.80,.81]
        def frames():
            time.sleep(.08)
            frame=FRAME.copy()
            if seq:
                y=int(24+432*seq.pop(0))
                frame[max(0,y-20):y+20,280:340]=65
            return True,frame
        rid=self.cam.start('A');self.cap.read=frames
        wait_for(lambda:records.report(rid)['summary']['total']==1,timeout=4)
        self.cam.finish();self.assertEqual(records.report(rid)['summary']['unknown'],1)
    def test_calibration_invalidated_on_change(self):
        self.cam.open(0);wait_for(lambda:self.cam.jpeg is not None);self.cam.empty()
        self.cam.settings({'direction':'up'})
        self.assertIsNone(self.cam.reference)
        with self.assertRaises(InputError):self.cam.start('A')

def det(p,x=300,area=4000):
    y=24+p*432
    return {'box':(int(x-30),int(y-30),60,60),'center':(x,y),'area':area,'progress':p}
class TrackingTests(unittest.TestCase):
    def test_cross_once_and_stationary(self):
        tr=Tracker();cfg=config({});events=[]
        for i,p in enumerate([.10,.18,.29,.42,.57,.73,.80,.72,.75,.80]):
            hits,_=tr.update([det(p)],i*.15,cfg,FRAME.shape);events+=hits
        self.assertEqual(len(events),1)
        self.assertEqual(events[0][0],1)
    def test_two_separated_tracks(self):
        tr=Tracker();events=[];cfg=config({})
        for i,p in enumerate([.10,.20,.30,.40,.55,.74,.80]):
            hits,_=tr.update([det(p,230),det(p,370)],i*.13,cfg,FRAME.shape);events+=hits
        self.assertEqual(len(events),2);self.assertEqual(len({e[0] for e in events}),2)
    def test_reverse_and_mid_gate_appearance(self):
        for seq in ([.9,.75,.6,.45,.3,.2,.1],[.50,.62,.74,.80],[.10,.10,.10,.10]):
            tr=Tracker();events=[]
            for i,p in enumerate(seq):events+=tr.update([det(p)],i*.15,config({}),FRAME.shape)[0]
            self.assertFalse(events)
    def test_overlap_marks_unknown(self):
        tr=Tracker();tr.update([det(.1,300),det(.1,330)],0,config({}),FRAME.shape)
        self.assertTrue(all(t.ambiguous for t in tr.tracks.values()))
    def test_foreground_empty_and_realistic_test_shape(self):
        ref=gray(FRAME);self.assertEqual(foreground(FRAME,ref,config({})),[])
        frame=FRAME.copy();frame[140:210,260:330]=60
        self.assertEqual(len(foreground(frame,ref,config({}))),1)

class RecordsTests(TemporaryRecords):
    def test_persistence_duplicate_csv_zip(self):
        rid=records.start_run('A',{'quality':'count only'},now=100)
        records.add_event(rid,1,101,'UNKNOWN','No model',None,1,None,[1,2,3,4])
        records.add_event(rid,1,102,'PERFECT','duplicate',.9,1,None,[1,2,3,4])
        records.add_event(rid,2,103,'DAMAGED','Model class: damaged',.91,2,None,[1,2,3,4])
        records.add_sample(rid,103,{'speed':None},True);records.stop_run(rid,105)
        report=records.report(rid);self.assertEqual(report['summary']['total'],2);self.assertEqual(report['summary']['unknown'],1)
        self.assertIsNone(report['summary']['reject_pct'])
        rows=list(csv.DictReader(io.StringIO(records.events_csv(rid).getvalue().decode())))
        self.assertEqual([r['result'] for r in rows],['UNKNOWN','DAMAGED'])
        with ZipFile(records.evidence(rid)) as z:
            self.assertIn('events.csv',z.namelist());self.assertEqual(len([n for n in z.namelist() if n.endswith('.svg')]),7)
            self.assertEqual(z.testzip(),None)
        self.assertEqual(records.report(rid)['summary']['damaged'],1)
    def test_recover_interrupted(self):
        rid=records.start_run('B',{},now=100);records.add_sample(rid,102,{},True);records.recover()
        self.assertEqual(records.report(rid)['summary']['end_reason'],'previous process interrupted')

class RouteTests(TemporaryRecords):
    def test_routes_and_no_synthetic_frame(self):
        app=Flask(__name__,template_folder=str(Path(__file__).resolve().parents[1]/'templates'),static_folder=str(Path(__file__).resolve().parents[1]/'static'))
        app.register_blueprint(api.session10_bp)
        cam=api.CameraRun(lease=CameraService())
        with patch.object(api,'CAM',cam),app.test_client() as c:
            self.assertEqual(c.get('/session/10').status_code,200)
            self.assertEqual(c.get('/api/session/10/frame').status_code,204)
            self.assertEqual(c.get('/api/session/10/status').json['status']['camera_code'],'closed')
            self.assertEqual(c.post('/api/session/10/run/start',json={'label':'A'}).status_code,400)
            self.assertEqual(c.post('/api/session/10/calibrate/empty',json={'confirmed':False}).status_code,400)
            self.assertEqual(c.post('/api/session/10/camera/open',json={'index':-1}).status_code,400)
            self.assertEqual(c.post('/api/session/10/model/load',json={'approved':False}).status_code,400)
            self.assertEqual(c.get('/api/session/10/cameras').status_code,200)
