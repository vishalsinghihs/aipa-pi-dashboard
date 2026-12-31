import io
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

try:
    import flask  # noqa: F401
except ImportError:
    flask = None


@unittest.skipIf(flask is None, "Flask is not installed")
class ApiTests(unittest.TestCase):
    def setUp(self):
        from app import app
        self.client = app.test_client()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        p = patch("services.session06.EXPORT_ROOT", Path(self.temp.name))
        p.start()
        self.addCleanup(p.stop)
        from services.session06_recorder import Recorder
        recorder = Recorder(Path(self.temp.name)/"recordings")
        self.recorder = recorder
        patcher = patch("services.session06.RECORDER", recorder)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(recorder.stop)

    def test_page_live_and_export(self):
        page = self.client.get("/session/6")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Live SenseFX recording", page.data)
        self.assertIn(b"MQTT broker host", page.data)
        self.assertIn(b"aipa/session06/+/logs", page.data)
        self.assertNotIn(b"USB serial (Pi / PC)", page.data)
        self.assertNotIn(b"Run synthetic sample logs", page.data)
        start = self.client.post("/api/session/6/recording/start", json={
            "source":"bridge","wire_format":"csv_timestamp","duration_seconds":60
        })
        self.assertEqual(start.status_code,200,start.data)
        run=start.get_json()
        self.assertEqual(run["status"]["rows_written"],0)
        token=run["bridge_token"]
        # Synthetic test messages only, via the real bridge API.
        response=self.client.post("/api/session/6/recording/ingest",
            data=b"2026-12-30 10:00:00,X,1",headers={"X-Recording-Token":token})
        self.assertEqual(response.status_code,200,response.data)
        response=self.client.post("/api/session/6/recording/ingest",
            data=b"broken",headers={"X-Recording-Token":token})
        self.assertEqual(response.status_code,200)
        self.assertEqual(self.client.post("/api/session/6/clean",
            data={"mode":"recording","recording_id":run["status"]["run_id"]}).status_code,400)
        stop=self.client.post("/api/session/6/recording/stop")
        self.assertFalse(stop.get_json()["status"]["active"])
        response=self.client.post("/api/session/6/clean",data={
            "mode":"recording","recording_id":run["status"]["run_id"]})
        self.assertEqual(response.status_code,200,response.data)
        payload=response.get_json()
        self.assertEqual(payload["summary"]["kept"],1)
        self.assertEqual(payload["summary"]["rejected"],1)
        self.assertTrue(all(t["passed"] for t in payload["tests"]))
        for url in [payload["downloads"]["evidence.zip"],
                    "/api/session/6/recording/raw/"+run["status"]["run_id"]]:
            download=self.client.get(url)
            self.assertEqual(download.status_code,200,download.data)
            download.close()

    def test_bridge_token_and_remote_rejection(self):
        start=self.client.post("/api/session/6/recording/start",json={"source":"bridge"})
        token=start.get_json()["bridge_token"]
        self.assertEqual(self.client.post("/api/session/6/recording/ingest",data=b"X,1").status_code,403)
        self.assertEqual(self.client.post("/api/session/6/recording/ingest",data=b"X,1",
            headers={"X-Recording-Token":token},environ_base={"REMOTE_ADDR":"192.0.2.1"}).status_code,403)
        self.client.post("/api/session/6/recording/stop")

    def test_upload_and_error(self):
        data = {"mode":"upload", "files":(io.BytesIO(b"time,sensor_name,value\n2026-12-30 10:00:00,X,1\n"),"a.csv")}
        response=self.client.post("/api/session/6/clean",data=data)
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.get_json()["summary"]["kept"],1)
        response=self.client.post("/api/session/6/clean",data={"mode":"upload"})
        self.assertEqual(response.status_code,400)

    def test_mqtt_recording_api(self):
        clients=[]
        class FakeMqttClient:
            def __init__(self, client_id):
                self.subscriptions=[]
                clients.append(self)
            def connect_async(self, host, port, keepalive):
                self.connection=(host,port)
            def loop_start(self):
                self.on_connect(self,None,{},0,None)
            def subscribe(self, topic, qos=0):
                self.subscriptions.append((topic,qos))
            def disconnect(self):
                pass
            def loop_stop(self):
                pass

        self.recorder.mqtt_client_factory=FakeMqttClient
        response=self.client.post("/api/session/6/recording/start",json={
            "source":"mqtt","mqtt_host":"127.0.0.1","mqtt_port":1883,
            "mqtt_topic":"aipa/session06/+/logs","wire_format":"json_readings",
            "duration_seconds":60
        })
        self.assertEqual(response.status_code,200,response.data)
        run=response.get_json()
        self.assertEqual(run["status"]["source"],"mqtt")
        self.assertEqual(run["status"]["mqtt_topic"],"aipa/session06/+/logs")
        deadline=time.monotonic()+2
        while time.monotonic()<deadline and (not clients or not clients[0].subscriptions):
            time.sleep(.01)
        self.assertTrue(clients and clients[0].subscriptions)
        clients[0].on_message(clients[0],None,SimpleNamespace(
            payload=b'{"readings":{"temperature_c":23.5}}'))
        self.assertEqual(self.recorder.snapshot()["rows_written"],1)
        stopped=self.client.post("/api/session/6/recording/stop")
        self.assertFalse(stopped.get_json()["status"]["active"])

    def test_tests_endpoint(self):
        response=self.client.get("/api/session/6/tests")
        self.assertTrue(all(t["passed"] for t in response.get_json()["tests"]))

    def test_bad_download(self):
        self.assertEqual(self.client.get("/api/session/6/download/bad/summary.json").status_code,404)
