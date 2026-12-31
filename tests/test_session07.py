import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
from flask import Flask
from services import session07 as s7

ROOT=Path(__file__).resolve().parent.parent

class Session07Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.patch=patch.object(s7,"DB_PATH",Path(self.tmp.name)/"sensefx.sqlite3")
        self.patch.start();self.addCleanup(self.patch.stop)
        app=Flask(__name__,template_folder=str(ROOT/"templates"),static_folder=str(ROOT/"static"))
        app.register_blueprint(s7.session07_bp)
        self.client=app.test_client()

    def create(self):
        self.assertEqual(self.client.post("/api/session/7/create").status_code,200)

    def test_page_and_idempotent_setup(self):
        self.assertEqual(self.client.get("/session/7").status_code,200)
        self.assertFalse(self.client.get("/api/session/7/status").json["ready"])
        self.create()
        self.assertTrue(self.client.get("/api/session/7/status").json["ready"])
        self.assertEqual(s7.create_sensor(dict(name="Temp",unit="C")),1)
        self.create()
        self.assertEqual(s7.browse()["counts"]["sensors"],1)

    def test_integrity_and_search_and_export(self):
        self.create()
        result=self.client.post("/api/session/7/sensors",json=dict(name="Temp",unit="C",min_value=0,max_value=100))
        self.assertEqual(result.status_code,201)
        sid=result.json["id"]
        self.assertEqual(self.client.post("/api/session/7/sensors",json=dict(name="temp",unit="C")).status_code,409)
        row=dict(sensor_id=sid,observed_at="2026-12-31 10:00:00",value=35.5)
        self.assertEqual(self.client.post("/api/session/7/readings",json=row).status_code,201)
        self.assertEqual(self.client.post("/api/session/7/readings",json=row).status_code,409)
        self.assertEqual(self.client.post("/api/session/7/readings",json={**row,"sensor_id":999}).status_code,409)
        self.assertEqual(self.client.post("/api/session/7/readings",json={**row,"value":500,"observed_at":"2026-12-31 10:00:01"}).status_code,409)
        self.assertEqual(self.client.post("/api/session/7/readings",json={**row,"observed_at":"2026-02-30 10:00:01"}).status_code,400)
        self.assertEqual(self.client.post("/api/session/7/readings",json={**row,"value":"NaN"}).status_code,400)
        self.assertEqual(len(self.client.get("/api/session/7/records?q=Temp").json["readings"]),1)
        self.assertEqual(len(self.client.get("/api/session/7/records?q=%25").json["readings"]),0)
        res=self.client.get("/api/session/7/export")
        self.assertEqual(res.status_code,200)
        with ZipFile(io.BytesIO(res.data)) as z:
            self.assertIn(b"35.5",z.read("readings.csv"))
            self.assertIn("schema.sql",z.namelist())

    def test_real_sqlite_constraints(self):
        results=self.client.get("/api/session/7/tests").json["tests"]
        self.assertEqual(len(results),8)
        self.assertTrue(all(r["passed"] for r in results))
        self.assertFalse(s7.DB_PATH.exists())
        self.create()
        sid=s7.create_sensor(dict(name="One",unit="X"))
        with s7.connect() as db, self.assertRaises(sqlite3.IntegrityError):
            db.execute("INSERT INTO readings(sensor_id,observed_at,value) VALUES(?,?,?)",(sid,"2026-02-30 10:00:00.000000",1))

if __name__=="__main__":unittest.main()
