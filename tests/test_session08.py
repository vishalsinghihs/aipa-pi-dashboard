"""SQLite-backed transaction contract tests are NOT MySQL server tests.
Optional dedicated MySQL test uses explicit test-only environment configuration.
"""
import io
from datetime import datetime, timedelta, timezone
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
from flask import Flask
from services import session08 as s8

ROOT=Path(__file__).resolve().parent.parent
HARNESS_SCHEMA="""
PRAGMA foreign_keys=ON;
CREATE TABLE shift_totals(shift_id INTEGER PRIMARY KEY,shift_name TEXT NOT NULL,total_parts INTEGER NOT NULL DEFAULT 0,passed_parts INTEGER NOT NULL DEFAULT 0,rejected_parts INTEGER NOT NULL DEFAULT 0,CHECK(total_parts>=0 AND passed_parts>=0 AND rejected_parts>=0 AND total_parts=passed_parts+rejected_parts));
INSERT INTO shift_totals VALUES(1,'Shift A',0,0,0);
CREATE TABLE inspection_results(id INTEGER PRIMARY KEY AUTOINCREMENT,inspection_time TEXT NOT NULL,part_number TEXT NOT NULL,result TEXT CHECK(result IN ('PASS','REJECT')),reason TEXT,shift_id INTEGER REFERENCES shift_totals(shift_id),source TEXT,source_ref TEXT,event_id TEXT,UNIQUE(source,event_id));
CREATE TABLE session08_query_log(id INTEGER PRIMARY KEY AUTOINCREMENT,logged_at TEXT DEFAULT CURRENT_TIMESTAMP,operation TEXT,status TEXT,query_text TEXT,details TEXT);
"""
class Cursor:
    def __init__(self,db):self.cur=db.cursor();self.fake=None
    def __enter__(self):return self
    def __exit__(self,*_):self.cur.close()
    @property
    def lastrowid(self):return self.cur.lastrowid
    def execute(self,sql,params=()):
        self.fake=None
        if sql=="SELECT VERSION() AS version":self.fake=[{"version":"SQLite contract harness — not MySQL"}]
        elif "information_schema.TABLES" in sql:self.fake=[{"name":n,"engine":"InnoDB"} for n in ("shift_totals","inspection_results","session08_query_log")]
        else:self.cur.execute(sql.replace(" FOR UPDATE","").replace("%s","?"),params)
    def fetchone(self):
        if self.fake is not None:return self.fake.pop(0) if self.fake else None
        row=self.cur.fetchone();return dict(row) if row else None
    def fetchall(self):
        if self.fake is not None:return self.fake
        return [dict(r) for r in self.cur.fetchall()]

class ContractConnection:
    def __init__(self,path):
        self.db=sqlite3.connect(path)
        self.db.row_factory=sqlite3.Row;self.db.execute("PRAGMA foreign_keys=ON")
    def cursor(self):return Cursor(self.db)
    def begin(self):self.db.execute("BEGIN")
    def commit(self):self.db.commit()
    def rollback(self):self.db.rollback()
    def close(self):self.db.close()

class Session08Tests(unittest.TestCase):
    """Execute the service's SQL and transaction logic on a temporary SQLite fixture."""
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"contract.sqlite"
        with sqlite3.connect(self.path) as db:db.executescript(HARNESS_SCHEMA)
        self.patch=patch.object(s8,"connect",lambda:ContractConnection(self.path));self.patch.start();self.addCleanup(self.patch.stop)
        app=Flask(__name__,template_folder=str(ROOT/"templates"),static_folder=str(ROOT/"static"));app.register_blueprint(s8.session08_bp)
        self.client=app.test_client()

    def row(self,**extra):
        return {"inspection_time":"2026-12-31 10:00:00","part_number":"TEST-1","result":"REJECT","reason":"Test defect",**extra}

    def test_page_and_status(self):
        self.assertEqual(self.client.get("/session/8").status_code,200)
        d=self.client.get("/api/session/8/status").json
        self.assertTrue(d["ready"])
        self.assertIn("UNVERIFIED",d["hardware"])

    def test_crud_totals_and_queries(self):
        r=self.client.post("/api/session/8/records",json=self.row())
        self.assertEqual(r.status_code,201);rid=r.json["first_id"]
        d=s8.browse();self.assertTrue(d["consistent"]);self.assertEqual(d["totals"]["rejected_parts"],1)
        reasons=self.client.post("/api/session/8/query",json={"mode":"reasons"}).json
        self.assertEqual(reasons["rows"][0]["reject_count"],1)
        self.assertEqual(self.client.put(f"/api/session/8/records/{rid}",json={"result":"PASS"}).status_code,200)
        d=s8.browse();self.assertTrue(d["consistent"]);self.assertEqual(d["totals"]["passed_parts"],1)
        res=self.client.get("/api/session/8/export")
        self.assertEqual(res.status_code,200)
        with ZipFile(io.BytesIO(res.data)) as z:self.assertIn(b"TEST-1",z.read("inspection_results.csv"))
        self.assertEqual(self.client.delete(f"/api/session/8/records/{rid}").status_code,200)
        self.assertEqual(s8.browse()["totals"]["total_parts"],0);self.assertTrue(s8.browse()["consistent"])

    def test_last_hour_query_utc(self):
        now=datetime.now(timezone.utc)
        for name,when,result,reason in [
            ("recent",now-timedelta(minutes=10),"REJECT","Defect"),
            ("old",now-timedelta(hours=2),"REJECT","Defect"),
            ("future",now+timedelta(minutes=10),"REJECT","Defect"),
            ("pass",now-timedelta(minutes=5),"PASS",None),
        ]:
            self.assertEqual(self.client.post("/api/session/8/records",json=self.row(
                part_number=name,inspection_time=when.isoformat(),result=result,reason=reason)).status_code,201)
        r=self.client.post("/api/session/8/query",json={"mode":"last_hour"})
        self.assertEqual(r.status_code,200)
        self.assertEqual([row["part_number"] for row in r.json["rows"]],["recent"])

    def test_validation_and_missing_shift(self):
        for bad in [self.row(reason=""),self.row(result="foo"),self.row(inspection_time="bad"),self.row(shift_id=2)]:
            self.assertEqual(self.client.post("/api/session/8/records",json=bad).status_code,400)
        self.assertEqual(s8.browse()["totals"]["total_parts"],0)

    def test_real_transaction_rollback_contract(self):
        committed=self.client.post("/api/session/8/transaction",json={"mode":"commit"}).json
        self.assertTrue(committed["verified"]);self.assertTrue(committed["record_present"])
        rolled=self.client.post("/api/session/8/transaction",json={"mode":"rollback"}).json
        self.assertEqual(rolled["status"],"ROLLED_BACK");self.assertTrue(rolled["verified"]);self.assertFalse(rolled["record_present"])
        self.assertEqual(rolled["before"],rolled["after"])
        self.assertEqual(s8.browse()["totals"]["total_parts"],1);self.assertTrue(s8.browse()["consistent"])

    def test_csv_import_atomic_and_delete_protection(self):
        good=b"inspection_time,part_number,result,reason,event_id\n2026-12-31 10:00:00,P1,PASS,,id1\n"
        upload=lambda raw:self.client.post("/api/session/8/import",data={"files":(io.BytesIO(raw),"actual.csv")})
        bad=good+b"2026-12-31 10:00:01,P2,REJECT,,id2\n"
        self.assertEqual(upload(bad).status_code,400)
        self.assertEqual(s8.browse()["totals"]["total_parts"],0)
        self.assertEqual(upload(good).status_code,200)
        rid=s8.browse()["records"][0]["id"]
        self.assertEqual(self.client.delete(f"/api/session/8/records/{rid}").status_code,400)
        duplicate=good.replace(b"P1,PASS,,id1",b"P3,PASS,,id3")+b"2026-12-31 10:00:02,P4,PASS,,id1\n"
        self.assertNotEqual(upload(duplicate).status_code,200)
        self.assertEqual(s8.browse()["totals"]["total_parts"],1);self.assertTrue(s8.browse()["consistent"])

    def test_configured_adapter(self):
        with patch.dict(os.environ,{"SESSION08_ADAPTER_TOKEN":"test-token-only","SESSION08_ADAPTER_MAP":'{"inspection_time":"stamp","part_number":"part","result":"decision","event_id":"identifier"}'}):
            data={"stamp":"2026-12-31T10:00:00","part":"ACTUAL-INPUT-TEST","decision":"PASS","identifier":"a1"}
            self.assertEqual(self.client.post("/api/session/8/adapter",json=data).status_code,403)
            headers={"X-LineFX-Token":"test-token-only"}
            self.assertEqual(self.client.post("/api/session/8/adapter",json=data,headers=headers,environ_base={"REMOTE_ADDR":"192.0.2.1"}).status_code,403)
            self.assertEqual(self.client.post("/api/session/8/adapter",json=data,headers=headers).status_code,201)
            self.assertEqual(s8.browse()["records"][0]["source"],"ADAPTER_UNVERIFIED")
            self.assertNotEqual(self.client.post("/api/session/8/adapter",json=data,headers=headers).status_code,201)
            self.assertEqual(s8.browse()["totals"]["total_parts"],1)

    def test_missing_configuration(self):
        with patch.dict(os.environ,{},clear=True):
            with self.assertRaises(s8.DBUnavailable):s8.config()

@unittest.skipUnless(os.getenv("SESSION08_RUN_REAL_TESTS")=="1","Opt-in MySQL server integration: dedicated empty test database required")
class RealMySQLTests(unittest.TestCase):
    def test_real_mysql_commit_rollback(self):
        # Explicitly separate test settings: never use current production DB credentials.
        test={k:os.getenv("SESSION08_TEST_DB_"+k) for k in ("HOST","PORT","NAME","USER","PASSWORD","SSL_CA")}
        prod=os.getenv("SESSION08_DB_NAME")
        if not test["NAME"] or not test["NAME"].endswith("_test") or test["NAME"]==prod or not test["USER"] or test["PASSWORD"] is None:
            self.fail("Set separate SESSION08_TEST_DB_* credentials and a database name ending in _test; not the current production database.")
        settings={"SESSION08_DB_"+k:v for k,v in test.items() if v is not None}
        with patch.dict(os.environ,settings,clear=True):
            self.assertTrue(s8.schema_status()["ready"])
            self.assertEqual(s8.browse()["totals"]["total_parts"],0,"Use a new empty test database.")
            r=s8.demo("commit");self.assertTrue(r["verified"])
            r2=s8.demo("rollback");self.assertTrue(r2["verified"]);self.assertFalse(r2["record_present"])
            self.assertEqual(s8.browse()["totals"]["total_parts"],1)
            s8.change_record(r["record_id"],{"result":"REJECT","reason":"Contract correction"})
            self.assertEqual(s8.browse()["totals"]["rejected_parts"],1)
            s8.change_record(r["record_id"],delete=True)
            self.assertEqual(s8.browse()["totals"]["total_parts"],0)

if __name__=="__main__":unittest.main()
