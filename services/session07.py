"""SQLite schema, integrity laboratory and SenseFX record forms."""
from __future__ import annotations
import sqlite3
from contextlib import closing
from flask import Blueprint, jsonify, render_template, request
from .aipa_07_09_common import (ROOT, ValidationError, attach_errors, json_body,
    text_value, number, integer, timestamp, csv_bytes, json_bytes, send_zip)

session07_bp=Blueprint("session07",__name__)
attach_errors(session07_bp)
DB_PATH=ROOT/"datasets"/"session07"/"sensefx.sqlite3"
SCHEMA_PATH=ROOT/"database"/"session07_schema.sql"
SENSOR_FIELDS=["id","name","unit","min_value","max_value"]
READING_FIELDS=["id","sensor_id","sensor","unit","observed_at","value"]

def connect(path=None):
    path=DB_PATH if path is None else path
    db=sqlite3.connect(path,timeout=5)
    db.row_factory=sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db

def schema():
    return SCHEMA_PATH.read_text(encoding="utf-8")

def create_tables():
    DB_PATH.parent.mkdir(parents=True,exist_ok=True)
    with closing(connect()) as db:
        db.executescript(schema())
        db.commit()

def ready():
    if not DB_PATH.is_file():return False
    with closing(connect()) as db:
        names={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return {"sensors","readings"}<=names

def require_db():
    if not ready():raise ValidationError("Create the database tables first.")

def create_sensor(data):
    require_db()
    name=text_value(data.get("name"),"Sensor name",80)
    unit=text_value(data.get("unit"),"Unit",30)
    lo,hi=data.get("min_value"),data.get("max_value")
    if lo in ("",None) and hi in ("",None):lo=hi=None
    else:
        lo,hi=number(lo,"Minimum"),number(hi,"Maximum")
        if lo>hi:raise ValidationError("Minimum cannot exceed maximum.")
    with closing(connect()) as db, db:
        return db.execute("INSERT INTO sensors(name,unit,min_value,max_value) VALUES(?,?,?,?)",
                          (name,unit,lo,hi)).lastrowid

def create_reading(data):
    require_db()
    sid=integer(data.get("sensor_id"),"Sensor ID")
    time=timestamp(data.get("observed_at"))
    value=number(data.get("value"))
    with closing(connect()) as db, db:
        return db.execute("INSERT INTO readings(sensor_id,observed_at,value) VALUES(?,?,?)",
                          (sid,time,value)).lastrowid

def browse(query="",limit=200):
    require_db()
    query=text_value(query,"Search",100,False)
    # LIKE metacharacters are escaped so user search is literal.
    q="%"+query.replace("!","!!").replace("%","!%").replace("_","!_")+"%"
    with closing(connect()) as db:
        sensors=[dict(r) for r in db.execute("SELECT * FROM sensors ORDER BY name")]
        readings=[dict(r) for r in db.execute("""SELECT r.id,r.sensor_id,s.name sensor,s.unit,r.observed_at,r.value
            FROM readings r JOIN sensors s ON r.sensor_id=s.id
            WHERE s.name LIKE ? ESCAPE '!' OR r.observed_at LIKE ? ESCAPE '!' OR CAST(r.value AS TEXT) LIKE ? ESCAPE '!'
            ORDER BY r.observed_at DESC,r.id DESC LIMIT ?""",(q,q,q,limit))]
        counts=dict(db.execute("SELECT (SELECT COUNT(*) FROM sensors) sensors,(SELECT COUNT(*) FROM readings) readings").fetchone())
        return {"sensors":sensors,"readings":readings,"counts":counts,
                "foreign_keys":bool(db.execute("PRAGMA foreign_keys").fetchone()[0]),
                "limit":limit}

def integrity_tests():
    """Real SQLite constraints, isolated in memory: does not modify training data."""
    with closing(connect(":memory:")) as db:
        db.executescript(schema())
        db.execute("INSERT INTO sensors(id,name,unit,min_value,max_value) VALUES(1,'Test sensor','unit',0,10)")
        stamp="2026-01-01 10:00:00.000000"
        db.execute("INSERT INTO readings(id,sensor_id,observed_at,value) VALUES(1,1,?,5)",(stamp,))
        cases=[
          ("Primary key","INSERT INTO sensors(id,name,unit) VALUES(1,'Other','unit')",()),
          ("Foreign key","INSERT INTO readings(sensor_id,observed_at,value) VALUES(999,?,1)",(stamp,)),
          ("Required field","INSERT INTO sensors(name,unit) VALUES(NULL,'unit')",()),
          ("Unique sensor","INSERT INTO sensors(name,unit) VALUES('test sensor','unit')",()),
          ("Unique observation","INSERT INTO readings(sensor_id,observed_at,value) VALUES(1,?,6)",(stamp,)),
          ("CHECK range order","INSERT INTO sensors(name,unit,min_value,max_value) VALUES('Bad','unit',9,1)",()),
          ("CHECK numeric type","INSERT INTO readings(sensor_id,observed_at,value) VALUES(1,?,'abc')",("2026-01-01 10:01:00.000000",)),
          ("Configured range trigger","INSERT INTO readings(sensor_id,observed_at,value) VALUES(1,?,99)",("2026-01-01 10:02:00.000000",)),
        ]
        results=[]
        for name,sql,params in cases:
            db.execute("SAVEPOINT trial")
            try:
                db.execute(sql,params)
                results.append({"rule":name,"passed":False,"result":"Unexpectedly accepted"})
            except sqlite3.IntegrityError as e:
                results.append({"rule":name,"passed":True,"result":str(e)})
            finally:
                db.execute("ROLLBACK TO trial");db.execute("RELEASE trial")
        return results

@session07_bp.errorhandler(sqlite3.IntegrityError)
def integrity_error(e):return jsonify(success=False,message=f"Integrity rule rejected the operation: {e}"),409
@session07_bp.errorhandler(sqlite3.Error)
def db_error(e):return jsonify(success=False,message="SQLite error. Check the database file and write permissions."),503
@session07_bp.get("/session/7")
def page():return render_template("session07.html")
@session07_bp.get("/api/session/7/status")
def status():return jsonify(success=True,ready=ready(),schema=schema())
@session07_bp.post("/api/session/7/create")
def initialize():create_tables();return jsonify(success=True,message="Tables created or already present.")
@session07_bp.get("/api/session/7/records")
def records():return jsonify(success=True,**browse(request.args.get("q","")))
@session07_bp.post("/api/session/7/sensors")
def sensors():return jsonify(success=True,id=create_sensor(json_body()),message="Sensor saved."),201
@session07_bp.post("/api/session/7/readings")
def readings():return jsonify(success=True,id=create_reading(json_body()),message="Reading saved."),201
@session07_bp.get("/api/session/7/tests")
def tests():return jsonify(success=True,tests=integrity_tests())
@session07_bp.get("/api/session/7/export")
def export():
    result=browse(limit=100001)
    if len(result["readings"])>100000:raise ValidationError("More than 100,000 readings; export using SQLite tools.")
    return send_zip({"sensors.csv":csv_bytes(result["sensors"],SENSOR_FIELDS),
        "readings.csv":csv_bytes(result["readings"],READING_FIELDS),
        "schema.sql":schema().encode(),"integrity_tests.json":json_bytes(integrity_tests()),
        "summary.json":json_bytes(result["counts"])},"sensefx_session07_evidence.zip")
