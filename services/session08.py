"""LineFX MySQL CRUD + atomic shift totals, uploads and an explicitly configured bridge."""
from __future__ import annotations
import csv
import io
import json
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from contextlib import closing
from flask import Blueprint, jsonify, render_template, request
from .aipa_07_09_common import (ROOT, ValidationError, attach_errors, json_body,
    text_value, timestamp, integer, upload_files, PREVIEW, csv_bytes, json_bytes, send_zip)

session08_bp=Blueprint("session08",__name__)
attach_errors(session08_bp)
SCHEMA_PATH=ROOT/"database"/"session08_schema.sql"
RECORD_FIELDS=["id","inspection_time","part_number","result","reason","shift_id","source","source_ref","event_id"]
SHIFT_FIELDS=["shift_id","shift_name","total_parts","passed_parts","rejected_parts"]
AUDIT_FIELDS=["id","logged_at","operation","status","query_text","details"]
INSERT_SQL="""INSERT INTO inspection_results(inspection_time,part_number,result,reason,shift_id,source,source_ref,event_id)
 VALUES(%s,%s,%s,%s,%s,%s,%s,%s)"""
DELTA_SQL="""UPDATE shift_totals SET total_parts=total_parts+%s,passed_parts=passed_parts+%s,
 rejected_parts=rejected_parts+%s WHERE shift_id=%s"""
UPDATE_SQL="UPDATE inspection_results SET result=%s,reason=%s WHERE id=%s"
DELETE_SQL="DELETE FROM inspection_results WHERE id=%s AND source='MANUAL_TEST'"
LAST_HOUR_SQL="SELECT * FROM inspection_results WHERE result='REJECT' AND inspection_time >= %s AND inspection_time <= %s ORDER BY inspection_time DESC"
REASONS_SQL="SELECT reason,COUNT(*) AS reject_count FROM inspection_results WHERE result='REJECT' GROUP BY reason ORDER BY reject_count DESC,reason"
AUDIT_SQL="INSERT INTO session08_query_log(operation,status,query_text,details) VALUES(%s,%s,%s,%s)"
LOCK_SHIFT="SELECT * FROM shift_totals WHERE shift_id=%s FOR UPDATE"

class DBUnavailable(RuntimeError):pass

def config():
    host=os.getenv("SESSION08_DB_HOST","127.0.0.1")
    user=os.getenv("SESSION08_DB_USER")
    password=os.getenv("SESSION08_DB_PASSWORD")
    database=os.getenv("SESSION08_DB_NAME")
    if not user or password is None or not database:
        raise DBUnavailable("Configure SESSION08_DB_USER, SESSION08_DB_PASSWORD and SESSION08_DB_NAME on the Pi.")
    try:port=integer(os.getenv("SESSION08_DB_PORT","3306"),"MySQL port",1,65535)
    except ValidationError as exc:raise DBUnavailable(str(exc)) from exc
    return dict(host=host,port=port,user=user,password=password,database=database)

def connect():
    try:
        import pymysql
        cfg=config()
        ca=os.getenv("SESSION08_DB_SSL_CA")
        if ca:cfg.update(ssl_ca=ca,ssl_verify_cert=True,ssl_verify_identity=True)
        return pymysql.connect(**cfg,cursorclass=pymysql.cursors.DictCursor,
            autocommit=False,connect_timeout=3,read_timeout=10,write_timeout=10,charset="utf8mb4")
    except ImportError as exc:raise DBUnavailable("PyMySQL is missing from the project virtual environment.") from exc
    except DBUnavailable:raise
    except Exception as exc:
        code=getattr(exc,"args",("unknown",))[0]
        hint={1045:"Authentication rejected; check configured user/password.",1049:"Configured database does not exist.",2003:"Cannot reach MySQL server.",2059:"Check account authentication plugin and TLS."}.get(code,"Check database service, configuration and driver.")
        raise DBUnavailable(hint) from exc

def friendly_error(e):
    code=getattr(e,"args",("unknown",))[0]
    return {1062:"Duplicate event ID or unique constraint violation.",1452:"Referenced shift is missing.",
            1146:"Schema tables missing; run the setup SQL.",1054:"Schema incompatible; use a dedicated database with this package's schema.",
            1213:"Database deadlock; retry the operation.",1205:"Database lock timed out; retry.",3819:"CHECK constraint rejected the operation.",4025:"CHECK constraint rejected the operation."}.get(code,"Database operation failed; check schema, privileges and service.")

def schema_status():
    try:
        with closing(connect()) as db, db.cursor() as cur:
            cur.execute("SELECT VERSION() AS version")
            version=str(cur.fetchone()["version"])
            try:
                cur.execute("SELECT "+",".join(RECORD_FIELDS)+" FROM inspection_results LIMIT 0")
                cur.execute("SELECT "+",".join(SHIFT_FIELDS)+" FROM shift_totals LIMIT 0")
                cur.execute("SELECT "+",".join(AUDIT_FIELDS)+" FROM session08_query_log LIMIT 0")
                cur.execute("SELECT ENGINE AS engine,TABLE_NAME AS name FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN ('inspection_results','shift_totals','session08_query_log')")
                engines={r["name"]:str(r["engine"]).lower() for r in cur.fetchall()}
                if len(engines)!=3 or any(x!="innodb" for x in engines.values()):
                    return {"connected":True,"ready":False,"version":version,"message":"All three tables must use InnoDB."}
                cur.execute("SELECT shift_id FROM shift_totals WHERE shift_id=1")
                if not cur.fetchone():return {"connected":True,"ready":False,"version":version,"message":"Initialize Shift A using setup SQL."}
            except Exception as exc:
                return {"connected":True,"ready":False,"version":version,"message":friendly_error(exc)}
            return {"connected":True,"ready":True,"version":version,"message":"MySQL connected; schema and InnoDB verified."}
    except DBUnavailable as exc:return {"connected":False,"ready":False,"message":str(exc)}

def outcome(data):
    result=text_value(data.get("result"),"Result",10).upper()
    if result not in ("PASS","REJECT"):raise ValidationError("Result must be PASS or REJECT.")
    reason=text_value(data.get("reason"),"Reason",255,required=result=="REJECT")
    if result=="PASS" and reason:raise ValidationError("PASS must not have a reject reason.")
    return result,reason or None

def inspection(data,source="MANUAL_TEST",source_ref="Dashboard form"):
    if not isinstance(data,dict):raise ValidationError("Each record must be an object.")
    result,reason=outcome(data)
    event=data.get("event_id")
    return dict(inspection_time=timestamp(data.get("inspection_time"),mysql=True),
        part_number=text_value(data.get("part_number"),"Part number",50),
        result=result,reason=reason,shift_id=integer(data.get("shift_id") or 1,"Shift ID"),
        source=source,source_ref=text_value(source_ref,"Source reference",255),
        event_id=text_value(event,"Event ID",128,False) or None)

def audit(cur,op,status,sql,details):
    cur.execute(AUDIT_SQL,(op,status,sql,json.dumps(details,default=str,ensure_ascii=False)))

def locked_shift(cur,shift):
    cur.execute(LOCK_SHIFT,(shift,))
    found=cur.fetchone()
    if not found:raise ValidationError(f"Shift {shift} not found.")
    return found

def delta(cur,shift,total,passed,rejected):
    cur.execute(DELTA_SQL,(total,passed,rejected,shift))

def insert_one(cur,row):
    cur.execute(INSERT_SQL,tuple(row[k] for k in RECORD_FIELDS[1:]))
    rid=cur.lastrowid
    delta(cur,row["shift_id"],1,int(row["result"]=="PASS"),int(row["result"]=="REJECT"))
    return rid

def _tx(db,work):
    db.begin()
    try:
        with db.cursor() as cur:result=work(cur)
        db.commit();return result
    except BaseException:
        try:db.rollback()
        except Exception:pass
        raise

def insert_many(rows,op="INSERT"):
    if not rows:raise ValidationError("No records to insert.")
    with closing(connect()) as db:
        def work(cur):
            for shift in sorted({r["shift_id"] for r in rows}):locked_shift(cur,shift)
            ids=[insert_one(cur,row) for row in rows]
            audit(cur,op,"COMMITTED",INSERT_SQL+"; "+DELTA_SQL,{"rows":len(ids),"first_id":ids[0],"last_id":ids[-1],"source":rows[0]["source"]})
            return {"inserted":len(ids),"first_id":ids[0],"last_id":ids[-1],"status":"COMMITTED"}
        return _tx(db,work)

def change_record(record_id,data=None,delete=False):
    with closing(connect()) as db:
        def work(cur):
            cur.execute("SELECT * FROM inspection_results WHERE id=%s FOR UPDATE",(record_id,))
            old=cur.fetchone()
            if not old:raise ValidationError("Inspection record not found.")
            shift=old["shift_id"];locked_shift(cur,shift)
            if delete:
                if old["source"]!="MANUAL_TEST":raise ValidationError("Only manual test records can be deleted.")
                cur.execute(DELETE_SQL,(record_id,));delta(cur,shift,-1,-int(old["result"]=="PASS"),-int(old["result"]=="REJECT"))
                op="DELETE";sql=DELETE_SQL
                details={"id":record_id,"old_result":old["result"]}
            else:
                result,reason=outcome(data)
                cur.execute(UPDATE_SQL,(result,reason,record_id))
                delta(cur,shift,0,int(result=="PASS")-int(old["result"]=="PASS"),int(result=="REJECT")-int(old["result"]=="REJECT"))
                op="UPDATE";sql=UPDATE_SQL
                details={"id":record_id,"old_result":old["result"],"new_result":result}
            audit(cur,op,"COMMITTED",sql+"; "+DELTA_SQL,details)
            return {"status":"COMMITTED",**details}
        return _tx(db,work)

def demo(mode):
    if mode not in ("commit","rollback"):raise ValidationError("Choose commit or rollback.")
    row=inspection({"inspection_time":datetime.now().isoformat(sep=" "),"part_number":"TXN-"+uuid.uuid4().hex[:12],"result":"PASS"})
    with closing(connect()) as db:
        db.begin()
        try:
            with db.cursor() as cur:
                before=locked_shift(cur,1)
                rid=insert_one(cur,row)
                cur.execute("SELECT * FROM shift_totals WHERE shift_id=1")
                pending=cur.fetchone()
                if mode=="commit":
                    audit(cur,"DEMO_COMMIT","COMMITTED",INSERT_SQL+"; "+DELTA_SQL+"; COMMIT",{"id":rid,"before":before,"pending":pending})
            if mode=="commit":db.commit()
            else:db.rollback()
        except BaseException:
            try:db.rollback()
            except Exception:pass
            raise
        # Verify database state after the commit or rollback, not merely a simulated count.
        def verify(cur):
            after=locked_shift(cur,1)
            cur.execute("SELECT id FROM inspection_results WHERE id=%s AND part_number=%s",(rid,row["part_number"]))
            present=bool(cur.fetchone())
            expected=mode=="commit"
            consistent=present==expected and all(after[k]==(pending if expected else before)[k] for k in SHIFT_FIELDS[2:])
            details={"record_id":rid,"record_present":present,"before":before,"pending":pending,"after":after,
                     "verified":consistent,"status":"COMMITTED" if expected else "ROLLED_BACK"}
            if not expected:
                audit(cur,"DEMO_ROLLBACK","ROLLED_BACK",INSERT_SQL+"; "+DELTA_SQL+"; ROLLBACK",details)
            else:
                audit(cur,"DEMO_VERIFY","COMPLETED","SELECT inspection row and shift totals",details)
            return details
        return _tx(db,verify)

def browse(search="",limit=200):
    q="%"+text_value(search,"Search",100,False).replace("!","!!").replace("%","!%").replace("_","!_")+"%"
    with closing(connect()) as db, db.cursor() as cur:
        cur.execute("SELECT * FROM inspection_results WHERE part_number LIKE %s ESCAPE '!' OR result LIKE %s ESCAPE '!' OR COALESCE(reason,'') LIKE %s ESCAPE '!' ORDER BY inspection_time DESC,id DESC LIMIT %s",(q,q,q,limit))
        records=cur.fetchall()
        cur.execute("SELECT * FROM shift_totals ORDER BY shift_id");shifts=cur.fetchall()
        cur.execute("SELECT shift_id,COUNT(*) total_parts,SUM(CASE WHEN result='PASS' THEN 1 ELSE 0 END) passed_parts,SUM(CASE WHEN result='REJECT' THEN 1 ELSE 0 END) rejected_parts FROM inspection_results GROUP BY shift_id")
        actual={r["shift_id"]:r for r in cur.fetchall()}
        consistent=all(all(int(s[k])==int(actual.get(s["shift_id"],{}).get(k,0)) for k in SHIFT_FIELDS[2:]) for s in shifts)
        cur.execute("SELECT * FROM session08_query_log ORDER BY id DESC LIMIT 100");history=cur.fetchall()
        totals={k:sum(int(s[k]) for s in shifts) for k in SHIFT_FIELDS[2:]}
        totals["reject_rate"]=round(100*totals["rejected_parts"]/totals["total_parts"],2) if totals["total_parts"] else 0
        cur.execute("SELECT MAX(inspection_time) AS latest FROM inspection_results WHERE source='ADAPTER_UNVERIFIED'")
        latest=cur.fetchone()["latest"]
        return {"records":records,"shifts":shifts,"totals":totals,"consistent":consistent,"history":history,
                "limit":limit,"latest_adapter":latest}

def query_lab(mode):
    if mode not in ("last_hour","reasons","all"):raise ValidationError("Unknown query.")
    if mode=="last_hour":
        sql=LAST_HOUR_SQL
        now=datetime.now(timezone.utc).replace(tzinfo=None)
        params=((now-timedelta(hours=1)).isoformat(sep=" ",timespec="microseconds"),now.isoformat(sep=" ",timespec="microseconds"))
    elif mode=="reasons":sql,params=REASONS_SQL,()
    else:sql,params="SELECT * FROM inspection_results ORDER BY inspection_time DESC,id DESC",()
    with closing(connect()) as db:
        def work(cur):
            cur.execute(sql+" LIMIT 200",params);rows=cur.fetchall()
            audit(cur,"SELECT","COMPLETED",sql+" LIMIT 200",{"returned":len(rows),"mode":mode,"parameters":params})
            return {"query":sql+" LIMIT 200","parameters":params,"rows":rows,"limit":200}
        return _tx(db,work)

def csv_import(files):
    rows=[]
    for name,raw in files:
        try:
            reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig")),strict=True)
            if not reader.fieldnames:raise ValidationError(f"{name}: no CSV header.")
            if not {"inspection_time","part_number","result"}<=set(reader.fieldnames):raise ValidationError(f"{name}: expected inspection_time,part_number,result columns.")
            for line in reader:
                if len(rows)>=10000:raise ValidationError("Import limited to 10,000 records per transaction.")
                if None in line:raise ValidationError(f"{name}, line {reader.line_num}: extra CSV fields.")
                try:rows.append(inspection(line,"CSV_UPLOAD",name))
                except ValidationError as e:raise ValidationError(f"{name}, line {reader.line_num}: {e}") from e
        except (UnicodeDecodeError,csv.Error) as e:raise ValidationError(f"{name}: invalid CSV or UTF-8.") from e
    return insert_many(rows,"CSV_IMPORT")

@session08_bp.errorhandler(DBUnavailable)
def unavailable(e):return jsonify(success=False,message=str(e)),503
# PyMySQL has optional import at runtime; avoid import-time crash if library missing.
def plain(value):
    if isinstance(value,datetime):return value.isoformat(sep=" ",timespec="microseconds")
    if isinstance(value,dict):return {k:plain(v) for k,v in value.items()}
    if isinstance(value,(tuple,list)):return [plain(v) for v in value]
    return value

def db_route(fn):
    from functools import wraps
    @wraps(fn)
    def wrapper(*a,**kw):
        try:return fn(*a,**kw)
        except (ValidationError,DBUnavailable):raise
        except Exception as e:
            return jsonify(success=False,message=friendly_error(e)),503
    return wrapper

@session08_bp.get("/session/8")
def page():return render_template("session08.html")
@session08_bp.get("/api/session/8/status")
def status():
    return jsonify(success=True,**schema_status(),adapter_configured=bool(os.getenv("SESSION08_ADAPTER_TOKEN")),
        hardware="UNVERIFIED — no LineFX protocol confirmed")
@session08_bp.get("/api/session/8/records")
@db_route
def records():return jsonify(success=True,**plain(browse(request.args.get("q",""))))
@session08_bp.post("/api/session/8/records")
@db_route
def insert():return jsonify(success=True,**insert_many([inspection(json_body())])),201
@session08_bp.put("/api/session/8/records/<int:record_id>")
@db_route
def update(record_id):return jsonify(success=True,**change_record(record_id,json_body()))
@session08_bp.delete("/api/session/8/records/<int:record_id>")
@db_route
def remove(record_id):return jsonify(success=True,**change_record(record_id,delete=True))
@session08_bp.post("/api/session/8/transaction")
@db_route
def transactions():return jsonify(success=True,**plain(demo(json_body().get("mode"))))
@session08_bp.post("/api/session/8/import")
@db_route
def import_csv():return jsonify(success=True,**csv_import(upload_files(extensions={".csv"})))
@session08_bp.post("/api/session/8/query")
@db_route
def queries():return jsonify(success=True,**plain(query_lab(json_body().get("mode"))))
@session08_bp.post("/api/session/8/adapter")
@db_route
def ingest():
    # A local existing driver maps actual hardware readings to this application boundary.
    token=os.getenv("SESSION08_ADAPTER_TOKEN")
    supplied=request.headers.get("X-LineFX-Token","")
    if request.remote_addr not in ("127.0.0.1","::1","::ffff:127.0.0.1") or not token or not secrets.compare_digest(supplied,token):
        return jsonify(success=False,message="Local adapter not configured or authorization failed."),403
    if request.content_length is None or request.content_length>65536:raise ValidationError("Adapter message limit: 64 KiB.")
    data=json_body()
    try:mapping=json.loads(os.getenv("SESSION08_ADAPTER_MAP","{}"))
    except ValueError:raise ValidationError("SESSION08_ADAPTER_MAP must contain JSON.")
    if not isinstance(mapping,dict) or any(k not in RECORD_FIELDS[1:6]+["event_id"] or not isinstance(v,str) for k,v in mapping.items()):
        raise ValidationError("Invalid adapter field mapping.")
    canonical={k:data.get(mapping.get(k,k)) for k in RECORD_FIELDS[1:6]+["event_id"]}
    if not canonical.get("event_id"):raise ValidationError("Adapter requires a stable event_id to prevent duplicate writes.")
    return jsonify(success=True,**insert_many([inspection(canonical,"ADAPTER_UNVERIFIED","Configured local driver")],"ADAPTER_INSERT")),201
@session08_bp.get("/api/session/8/export")
@db_route
def export():
    result=browse(limit=100001)
    if len(result["records"])>100000:raise ValidationError("Too many records for dashboard export; use database tools.")
    with closing(connect()) as db,db.cursor() as cur:
        cur.execute("SELECT * FROM session08_query_log ORDER BY id LIMIT 100001");history=cur.fetchall()
    if len(history)>100000:raise ValidationError("Query log exceeds export limit.")
    return send_zip({"inspection_results.csv":csv_bytes(result["records"],RECORD_FIELDS),
        "shift_totals.csv":csv_bytes(result["shifts"],SHIFT_FIELDS),
        "query_history.csv":csv_bytes(history,AUDIT_FIELDS),
        "summary.json":json_bytes({"totals":result["totals"],"consistent":result["consistent"],"hardware":"unverified"}),
        "schema.sql":SCHEMA_PATH.read_bytes()},"linefx_session08_evidence.zip")
