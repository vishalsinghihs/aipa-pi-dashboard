"""Synthetic fixtures for automated testing only. Nothing is fed to a live UI/recorder."""
import io,json,tempfile,unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
import numpy as np
from flask import Flask
from services import sensefx_ml_data as data,sensefx_ml_export as export
from services import session13,session14,session15
from services.session13_statistics import summarize,check_manual
CFG=dict(sensors=['vibration','current'],interval_ms=100,feature_samples=5,smooth=1,compare=3,gap=0,spike_action='off',min_coverage=1)
def fixture(i,n=40,level=1,variation=.05):
    t=datetime(2026,1,1,tzinfo=timezone.utc)+timedelta(minutes=i)
    lines=['time,sensor_name,value,unit']
    for j in range(n):
        stamp=(t+timedelta(milliseconds=100*j)).isoformat()
        for sensor,v,unit in [('vibration',level+variation*(j%5),'m/s2'),('current',level*2+variation*(j%3),'A')]:
            lines.append(f'{stamp},{sensor},{v:.5f},{unit}')
    return ('\n'.join(lines)+'\n').encode()
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.dpatch=patch.multiple(data,ROOT=self.root,RUNS=self.root/'runs');self.dpatch.start()
        self.epatch=patch.object(export,'ROOT',self.root);self.epatch.start()
        self.addCleanup(self.tmp.cleanup);self.addCleanup(self.dpatch.stop);self.addCleanup(self.epatch.stop)
        app=Flask(__name__,template_folder=str(Path(__file__).resolve().parents[1]/'templates'),static_folder=str(Path(__file__).resolve().parents[1]/'static'))
        for bp in (session13.session13_bp,session14.session14_bp,session15.session15_bp):app.register_blueprint(bp)
        app.testing=True;self.client=app.test_client()
    def reg(self,i,condition='unknown',n=40,level=1,variation=.05):
        return data.register_run([(f'fixture_{i}.csv',fixture(i,n,level,variation))],f'Run {i}',condition,'UTC')
    def group(self,labels=('normal','imbalance','overload')):
        return [self.reg(k*3+j,l,40,k*5+1,.05+j*.01) for k,l in enumerate(labels) for j in range(3)]
    def post(self,n,action,d,status=200):
        r=self.client.post(f'/api/session/{n}/{action}',json=d);self.assertEqual(r.status_code,status,r.get_data(as_text=True)[:1000]);return r.get_json()
    def stats_input(self):
        a=self.reg(0,n=200);b=self.reg(1,n=200,variation=2)
        return dict(baseline=a['id'],after=b['id'],sensors=['vibration','current'],roles={'vibration':'steady','current':'changing'},disturbed='vibration')
    def test_pages(self):
        for n in (13,14,15):
            r=self.client.get(f'/session/{n}');self.assertEqual(r.status_code,200);self.assertIn(b'/dashboard/',r.data)
            self.assertEqual(self.client.get(f'/api/session/{n}/runs').status_code,200)
            self.assertEqual(self.client.get(f'/api/session/{n}/recording/status').status_code,200)
    def test_invalid_upload(self):
        r=self.client.post('/api/session/13/runs',data={'name':'bad','files':(io.BytesIO(b'bad,data'), 'bad.csv')});self.assertEqual(r.status_code,400)
    def test_upload_register(self):
        r=self.client.post('/api/session/14/runs',data={'name':'input','condition':'idle','timezone':'UTC','files':(io.BytesIO(fixture(0)),'run.csv')})
        self.assertEqual(r.status_code,200,r.data);m=r.json['run'];self.assertEqual(m['valid_rows'],80);self.assertIn('unverified',m['source'])
        with self.client.get(f"/api/session/13/runs/{m['id']}/raw") as response:self.assertEqual(response.status_code,200)
    def test_duplicate(self):
        self.reg(0)
        with self.assertRaises(data.Invalid):self.reg(0)
    def test_overlap(self):
        a=self.reg(0);b=self.reg(0,level=2)
        with self.assertRaises(data.Invalid):data.build_features(data.selected_runs([a['id'],b['id']]),CFG)
    def test_stats_hand(self):
        s=summarize([1,2,2,3]);self.assertEqual(s['modes'],[2]);self.assertAlmostEqual(s['variance'],.5)
        self.assertEqual(summarize([1,2,3])['modes'],[])
        self.assertTrue(all(x['correct'] for x in check_manual([1,2,2,3],dict(mean=2,median=2,mode='2')).values()))
    def test_stats_short(self):
        a=self.reg(0)
        self.post(13,'analyze',dict(baseline=a['id'],sensors=['vibration','current'],roles={'vibration':'steady','current':'changing'}),400)
    def test_statistics_export(self):
        d=self.stats_input();r=self.post(13,'analyze',d)
        for row in r['results']:self.assertEqual(row['before']['count'],200);self.assertEqual(row['subset']['count'],20)
        self.assertGreater(r['results'][0]['after']['std'],r['results'][0]['before']['std'])
        d['answers']={row['sensor']:dict(mean=row['subset']['mean'],median=row['subset']['median'],mode=','.join(map(str,row['subset']['modes'])) or 'none',normal='Mean represents level',problem='Spread reveals change') for row in r['results']}
        self.assertTrue(all(x['correct'] for a in self.post(13,'check',d)['checks'] for x in a['manual'].values()))
        out=self.post(13,'worksheet',d);response=self.client.get(out['url']);self.assertEqual(response.status_code,200)
        with ZipFile(io.BytesIO(response.data)) as z:self.assertIn('statistics_code.py',z.namelist());self.assertIn('worksheet.html',z.namelist())
        response.close()
    def test_features(self):
        a=self.reg(0);f,cols,extra,units,cfg,summary=data.build_features(data.selected_runs([a['id']]),CFG)
        self.assertEqual(len(f),8);self.assertEqual(len(cols),8);self.assertEqual(len(extra),6);self.assertNotIn('reference_condition',cols)
        self.assertTrue(np.isfinite(f[cols].to_numpy()).all())
    def test_clustering(self):
        runs=self.group();out=self.post(14,'train',dict(runs=[m['id'] for m in runs],config=CFG,k=3))
        self.assertEqual(out['k'],3);self.assertEqual(len(out['metrics']),5);self.assertEqual(len(out['centers']),3)
        r=self.post(14,'evaluate',dict(model_id=out['model_id'],mapping={'0':'normal','1':'imbalance','2':'overload'},notes='Investigate overlapping values'))
        self.assertEqual(r['summary']['compared_windows'],72)
        with self.client.get(r['url']) as response:self.assertEqual(response.status_code,200)
    def test_insufficient_classes(self):
        runs=self.group(('normal',))
        with self.assertRaises(data.Invalid):session15.split_runs(data.selected_runs([m['id'] for m in runs]))
    def test_classification(self):
        runs=self.group();ids=[m['id'] for m in runs]
        r=self.post(15,'train',dict(runs=ids,config=CFG))
        self.assertEqual(len(r['models']),4);self.assertEqual(len(r['splits']),9)
        for label in r['labels']:self.assertEqual({x['split'] for x in r['splits'] if x['condition']==label},{'test','train','validation'})
        self.assertEqual(len({x['id'] for x in r['splits']}),9)
        self.assertEqual(len(r['models'][0]['test']['matrix']),3)
        with self.client.get(r['url']) as response:self.assertEqual(response.status_code,200)
        self.post(15,'predict',dict(model_id=r['model_id'],run_id=ids[0]),400)
        m=self.reg(30,condition='normal',level=1)
        pred=self.post(15,'predict',dict(model_id=r['model_id'],run_id=m['id'],threshold=.65))
        self.assertEqual(pred['summary']['windows'],8)
        with self.client.get(pred['url']) as response:self.assertEqual(response.status_code,200)
        self.post(15,'predict-live',dict(model_id=r['model_id']),400)
        live_id='b'*32;folder=self.root/'live'/live_id;folder.mkdir(parents=True)
        path=folder/'raw_recording.csv';path.write_bytes(fixture(31))
        with path.open('ab') as handle, patch.multiple(data.REC,root=self.root/'live',run_id=live_id,active=True,file=handle), patch.object(data.REC,'snapshot',return_value={'stale':False}):
            result=self.post(15,'predict-live',dict(model_id=r['model_id']))
            self.assertIn(result['predicted'],r['labels']+['unknown'])
            with self.client.get(result['url']) as response:self.assertEqual(response.status_code,200)
        bundle=export.model_load(15,r['model_id'])
        self.assertEqual(len(bundle['training_run_ids']),9)
        # No accepted external model uploads; server-local model file integrity enforced.
        (self.root/'exports/session15'/r['model_id']/'model.joblib').write_bytes(b'invalid')
        with self.assertRaises(data.Invalid):export.model_load(15,r['model_id'])
    def test_invalid_model(self):
        self.post(15,'predict',dict(model_id='../outside',run_id='not-valid'),400)
    def test_mqtt_source_catalog(self):
        with patch.object(data.REC,'root',self.root/'recordings'):
            f=data.REC.root/('a'*32);f.mkdir(parents=True);(f/'recording.json').write_text(json.dumps(dict(state='stopped',rows=80)));(f/'raw_recording.csv').write_bytes(fixture(0))
            self.assertIn('live:'+('a'*32),data.actual_sources())
if __name__=='__main__':unittest.main()
