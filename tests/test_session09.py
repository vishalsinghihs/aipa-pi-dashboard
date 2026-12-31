import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
from flask import Flask
from services import session09 as s9

ROOT=Path(__file__).resolve().parent.parent
T="2026-12-31 10:00:00"
class Session09Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        for k,v in {"EXPORT_ROOT":self.root/"output","S6_EXPORT":self.root/"s6_exports","S6_RECORD":self.root/"recordings"}.items():
            p=patch.object(s9,k,v);p.start();self.addCleanup(p.stop)
        app=Flask(__name__,template_folder=str(ROOT/"templates"),static_folder=str(ROOT/"static"));app.register_blueprint(s9.session09_bp);self.client=app.test_client()

    def test_formats_duplicates_conflicts_and_export(self):
        files=[
            (io.BytesIO(f"time,sensor_name,value\n{T},Temp,30\n{T},Temp,31\n{T},Temp,NaN\nmalformed\n".encode()),"measurements.csv"),
            (io.BytesIO(json.dumps([{"time":T,"sensor":"Temp","value":30},{"timestamp":T,"readings":{"Speed":60,"Current":2}}]).encode()),"data.json"),
            (io.BytesIO(f'{{"time":"{T}","message":"connected"}}\ninvalid\n{{"time":"bad","sensor":"Temp","value":1}}\n'.encode()),"events.jsonl"),
            (io.BytesIO(f"{T} | Sensor detached\n{T} | Current | 2\nno timestamp here\n".encode()),"notes.txt")
        ]
        r=self.client.post("/api/session/9/integrate",data={"files":files})
        self.assertEqual(r.status_code,200,r.data)
        d=r.json;s=d["summary"]
        self.assertEqual((s["rows_read"],s["kept"],s["rejected"],s["duplicates"],s["conflicting"]),(13,6,7,2,2))
        self.assertEqual(s["events"],2)
        self.assertEqual({row["source_file"] for row in d["combined"]},{"measurements.csv","data.json","events.jsonl","notes.txt"})
        resp=self.client.get(d["downloads"]["evidence.zip"]);self.addCleanup(resp.close);self.assertEqual(resp.status_code,200)
        with ZipFile(io.BytesIO(resp.data)) as z:
            self.assertEqual(set(z.namelist()),{"combined.csv","rejected.csv","summary.json"})
            self.assertEqual(json.loads(z.read("summary.json"))["kept"],6)
            self.assertIn(b"conflicting values",z.read("combined.csv"))
            self.assertIn(b"duplicate",z.read("rejected.csv"))

    def test_session06_sources_path_and_provenance(self):
        rid="a"*32;folder=s9.S6_EXPORT/rid;folder.mkdir(parents=True)
        source=folder/"cleaned_logs.csv";source.write_text(f"time,sensor_name,value,source_file,line_number\n{T},Temp,33,original.csv,7\n")
        self.assertEqual(self.client.get("/session/9").status_code,200)
        sources=self.client.get("/api/session/9/sources").json["sources"]
        self.assertEqual(len(sources),1)
        before=source.read_bytes()
        r=self.client.post("/api/session/9/integrate",data={"session6":"cleaned:"+rid})
        self.assertEqual(r.status_code,200,r.data)
        row=r.json["combined"][0];self.assertEqual(row["prior_source"],"original.csv");self.assertEqual(row["prior_line"],"7")
        self.assertTrue(row["source_file"].endswith("cleaned_logs.csv"));self.assertEqual(source.read_bytes(),before)
        self.assertEqual(self.client.post("/api/session/9/integrate",data={"session6":"../../etc/passwd"}).status_code,400)

    def test_event_log_as_input(self):
        rid="b"*32;folder=s9.S6_RECORD/rid;folder.mkdir(parents=True)
        (folder/"events.jsonl").write_text(json.dumps({"time":T,"message":"MQTT disconnected"})+"\n")
        r=self.client.post("/api/session/9/integrate",data={"session6":"event:"+rid})
        self.assertEqual(r.status_code,200,r.data);self.assertEqual(r.json["summary"]["events"],1)

    def test_malformed_header_dates_empty_and_safe_export(self):
        r=s9.integrate([("bad.csv",b"x,y\n1,2\n3,4\n"),("empty.csv",b""),("bad.json",b"{bad")])
        self.assertEqual(r["summary"]["rejected"],5)
        r=s9.integrate([("times.jsonl",b'{"time":"2026-02-30 10:00:00","sensor":"X","value":1}\n{"time":"2026-12-31T11:00:00+01:00","sensor":"X","value":1}\n')])
        self.assertEqual(r["summary"]["kept"],1);self.assertEqual(r["combined"][0]["time"],"2026-12-31 10:00:00.000000")
        self.assertEqual(self.client.get("/api/session/9/download/abc/evidence.zip").status_code,404)
        self.assertEqual(self.client.post("/api/session/9/integrate",data={}).status_code,400)

if __name__=="__main__":unittest.main()
