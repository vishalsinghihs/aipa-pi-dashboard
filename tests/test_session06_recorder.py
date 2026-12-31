import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from services.session06_recorder import Recorder, decode_line
from services.session06_cleaner import clean_folder


def wait_until(condition, seconds=3):
    end = time.monotonic()+seconds
    while time.monotonic()<end:
        if condition():
            return True
        time.sleep(.03)
    return condition()


class RecorderTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)

    def make(self, **kwargs):
        rec=Recorder(self.root,**kwargs)
        self.addCleanup(rec.stop)
        return rec

    def test_protocol_formats(self):
        now="2026-12-30 10:00:00"
        self.assertEqual(decode_line(b"X,3", "csv_receive_time",now),[[now,"X","3"]])
        self.assertEqual(decode_line(b"time,sensor_name,value", "csv_timestamp",now),[])
        self.assertEqual(decode_line(b'{"time":"BAD","sensor":"X","value":null}',"json_event",now),[["BAD","X",""]])
        self.assertEqual(decode_line(b'{"readings":{"X":1,"Y":2}}',"json_readings",now),[[now,"X","1"],[now,"Y","2"]])
        flat=b'{"device_id":"esp32s3_01","seq":1,"timestamp":"2026-12-30 10:00:00","temperature_c":31.4,"humidity_pct":55.2,"status":"OK"}'
        self.assertEqual(decode_line(flat,"json_readings",now),[["2026-12-30 10:00:00","temperature_c","31.4"],["2026-12-30 10:00:00","humidity_pct","55.2"]])
        self.assertEqual(len(decode_line(b"bad","json_event",now)[0]),1)

    def test_no_inputs_no_rows_and_auto_stop(self):
        rec=self.make()
        state,token=rec.start("bridge",duration_seconds=1)
        self.assertEqual(state["rows_written"],0)
        self.assertIsNotNone(token)
        self.assertTrue(wait_until(lambda:not rec.snapshot()["active"],3))
        self.assertEqual(rec.snapshot()["rows_written"],0)
        self.assertFalse(list((self.root/state["run_id"]).glob("*.csv")))

    def test_stop_and_reload(self):
        rec=self.make()
        state,token=rec.start("bridge",wire_format="csv_receive_time")
        rec.bridge_ingest(b"X,2",token)
        rec.bridge_ingest(b"X,abc",token)
        rec.bridge_ingest(b"broken",token)
        rec.stop()
        report=clean_folder(self.root/state["run_id"])["summary"]
        self.assertEqual((report["rows_read"],report["kept"],report["rejected"]),(3,1,2))
        self.assertEqual(Recorder(self.root).recordings()[0]["state"],"finished")

    def test_invalid_port_no_fake_data(self):
        rec=self.make(port_scanner=lambda:[])
        with self.assertRaises(ValueError):
            rec.start("serial",port="/dev/tty-not-present")
        self.assertEqual(rec.snapshot()["rows_written"],0)

    def test_mqtt_receives_real_format_payload_and_saves_csv(self):
        clients=[]
        class FakeMqttClient:
            def __init__(self, client_id):
                self.client_id=client_id
                self.connected=False
                self.subscriptions=[]
                clients.append(self)
            def username_pw_set(self, username, password=None):
                self.credentials=(username,password)
            def connect_async(self, host, port, keepalive):
                self.connection=(host,port,keepalive)
            def loop_start(self):
                self.connected=True
                self.on_connect(self,None,{},0,None)
            def subscribe(self, topic, qos=0):
                self.subscriptions.append((topic,qos))
            def disconnect(self):
                self.connected=False
                self.on_disconnect(self,None,0)
            def loop_stop(self):
                pass

        rec=self.make(mqtt_client_factory=FakeMqttClient)
        state,_=rec.start("mqtt",mqtt_host="127.0.0.1",mqtt_port=1883,
                          mqtt_topic="aipa/session06/+/logs",wire_format="json_readings")
        self.assertTrue(wait_until(lambda: bool(clients) and bool(clients[0].subscriptions)))
        client=clients[0]
        self.assertEqual(client.subscriptions,[("aipa/session06/+/logs",0)])
        payload=b'{"timestamp":"2026-12-30 10:00:00","readings":{"temperature_c":23.5}}'
        client.on_message(client,None,SimpleNamespace(payload=payload))
        self.assertEqual(rec.snapshot()["rows_written"],1)
        rec.stop()
        report=clean_folder(self.root/state["run_id"])["summary"]
        self.assertEqual((report["kept"],report["rejected"]),(1,0))

    def test_invalid_mqtt_topic_is_rejected(self):
        rec=self.make(mqtt_client_factory=lambda client_id:None)
        with self.assertRaises(ValueError):
            rec.start("mqtt",mqtt_topic="aipa/+/bad/#/logs")

    def test_mqtt_duration_end_does_not_report_reconnect(self):
        clients=[]
        class FakeMqttClient:
            def __init__(self, client_id): clients.append(self)
            def connect_async(self, host, port, keepalive): pass
            def loop_start(self): self.on_connect(self,None,{},0,None)
            def subscribe(self, topic, qos=0): pass
            def disconnect(self): self.on_disconnect(self,None,0)
            def loop_stop(self): pass

        rec=self.make(mqtt_client_factory=FakeMqttClient)
        rec.start("mqtt",duration_seconds=1)
        self.assertTrue(wait_until(lambda:not rec.snapshot()["active"],3))
        messages=[event["message"] for event in rec.snapshot()["events"]]
        self.assertFalse(any("Disconnected from MQTT broker (code 0)" in message for message in messages))

    def test_actual_serial_transport_pseudo_terminal(self):
        # Host pseudo-terminal tests real pyserial read behavior, not actual SenseFX hardware.
        try:
            import pty, os, serial
        except ImportError:
            self.skipTest("Linux PTY and pyserial required")
        master, slave=pty.openpty()
        port=os.ttyname(slave)
        closed=False
        try:
            rec=self.make(port_scanner=lambda:[{"device":port}])
            state,_=rec.start("serial",port=port,wire_format="csv_receive_time")
            self.assertTrue(wait_until(lambda:rec.snapshot()["phase"]=="waiting_for_data"))
            os.write(master,b"Motor,")
            time.sleep(.35) # serial timeout must not finalize a partial line
            self.assertEqual(rec.snapshot()["rows_written"],0)
            os.write(master,b"2.5\n")
            self.assertTrue(wait_until(lambda:rec.snapshot()["rows_written"]==1))
            os.write(master,b"partial")
            time.sleep(.4)
            os.close(master); closed=True
            self.assertTrue(wait_until(lambda:rec.snapshot()["phase"]=="disconnected"))
            self.assertEqual(rec.snapshot()["rows_written"],2)
            rec.stop()
            report=clean_folder(self.root/state["run_id"])["summary"]
            self.assertEqual((report["kept"],report["rejected"]),(1,1))
        finally:
            if not closed: os.close(master)
            os.close(slave)


if __name__=="__main__":
    unittest.main()
