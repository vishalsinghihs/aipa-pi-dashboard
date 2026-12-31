"""SenseFX multi-format integration; data provenance and reject review."""
from __future__ import annotations
import csv
import io
import json
import re
import uuid
from pathlib import Path
from collections import Counter
from flask import Blueprint, jsonify, render_template, request, send_from_directory
from .aipa_07_09_common import (ROOT, MAX_BYTES, MAX_FILES, MAX_ROWS, PREVIEW, ValidationError,
    attach_errors, upload_files, text_value, timestamp, number, csv_bytes, json_bytes, zip_bytes)
session09_bp=Blueprint("session09",__name__)
attach_errors(session09_bp)
EXPORT_ROOT=ROOT/"exports"/"session09"
S6_EXPORT=ROOT/"exports"/"session06"
S6_RECORD=ROOT/"datasets"/"session06"/"recordings"
FIELDS=["kind","time","sensor_name","value","message","source_file","source_record","prior_source","prior_line","review_flag"]
REJECT_FIELDS=["source_file","source_record","category","reason","raw_record"]
NAMES={"time":"time","timestamp":"time","datetime":"time","observed_at":"time","sensor":"sensor_name","sensor_name":"sensor_name","value":"value","reading":"value","message":"message"}

def raw_text(value):
    if isinstance(value,str):return value
    return json.dumps(value,ensure_ascii=False,default=str)

def candidate(obj):
    if not isinstance(obj,dict):raise ValidationError("Expected an object with timestamp and sensor/value or message.")
    d={}
    for key,value in obj.items():
        canonical=NAMES.get(str(key).strip().lower(),str(key).strip().lower())
        if canonical in d:raise ValidationError(f"Ambiguous field: {canonical}.")
        d[canonical]=value
    if "readings" in d:
        if not isinstance(d["readings"],dict) or not d["readings"]:raise ValidationError("readings must be a nonempty object.")
        return [{"time":d.get("time"),"sensor_name":k,"value":v,"source_file":d.get("source_file"),"line_number":d.get("line_number")} for k,v in d["readings"].items()]
    return [d]

def parse_source(name,data):
    """Yield (record locator, object, raw, parse_error), recovering line-by-line where possible."""
    ext=Path(name).suffix.lower()
    if not data:
        yield "file",None,"","Empty file.";return
    if ext==".json":
        try:
            obj=json.loads(data.decode("utf-8-sig"))
            if isinstance(obj,dict) and isinstance(obj.get("records"),list):obj=obj["records"]
            items=obj if isinstance(obj,list) else [obj]
            if not items:yield "file",None,"","Empty JSON collection."
            for i,item in enumerate(items,1):yield str(i),item,raw_text(item),None
        except (UnicodeError,ValueError,RecursionError) as e:yield "file",None,data.decode("utf-8",errors="replace"),"Invalid JSON document or encoding."
        return
    header=None
    bad_header=False
    for i,raw in enumerate(data.splitlines(),1):
        loc=str(i)
        try:line=raw.decode("utf-8-sig" if i==1 else "utf-8")
        except UnicodeError:yield loc,None,raw.decode("utf-8",errors="replace"),"Invalid UTF-8.";continue
        if not line.strip():
            yield loc,None,line,"Empty line.";continue
        try:
            if ext==".csv":
                cells=next(csv.reader([line],strict=True))
                if header is None:
                    header=[x.strip().lower() for x in cells]
                    canon=[NAMES.get(x,x) for x in header]
                    if len(set(canon))!=len(canon) or "time" not in canon or not ({"sensor_name","value"}<=set(canon) or "message" in canon):
                        bad_header=True
                        yield loc,None,line,"Invalid CSV header; expected timestamp and sensor/value or message."
                    continue
                if bad_header:raise ValidationError("Cannot map this row because the CSV header is invalid.")
                if len(cells)!=len(header):raise ValidationError("Wrong CSV field count.")
                obj=dict(zip(header,cells))
            elif ext==".jsonl":obj=json.loads(line)
            else:
                # Unstructured text is accepted when it has an attributable timestamp.
                # Supported patterns: timestamp | sensor | value, timestamp | message,
                # or ISO timestamp followed by arbitrary event text.
                parts=[p.strip() for p in line.split("|",2)]
                if len(parts)==3:obj=dict(time=parts[0],sensor_name=parts[1],value=parts[2])
                elif len(parts)==2:obj=dict(time=parts[0],message=parts[1])
                else:
                    m=re.match(r"^(\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)?)\s+(.+)$",line)
                    if not m:raise ValidationError("Text must contain a timestamp; supported patterns are shown in the page.")
                    obj=dict(time=m.group(1),message=m.group(2))
            yield loc,obj,line,None
        except (ValueError, csv.Error, RecursionError, StopIteration) as e:
            yield loc,None,line,str(e) if isinstance(e,ValidationError) else "Malformed record."

def integrate(files):
    if not files:raise ValidationError("Upload or select at least one input.")
    if len(files)>MAX_FILES or sum(len(b) for _,b in files)>MAX_BYTES:raise ValidationError("Maximum 100 files and 20 MiB total.")
    combined=[];rejects=[];exact=set();by_time={};counts=Counter();source_counts=[]
    total=0
    def reject(name,loc,raw,category,reason):
        rejects.append(dict(source_file=name,source_record=loc,category=category,reason=reason,raw_record=raw))
        counts[category]+=1
    for name,payload in files:
        before=(total,len(combined),len(rejects))
        for loc,obj,raw,error in parse_source(name,payload):
            if error:
                total+=1;reject(name,loc,raw,"malformed",error)
            else:
                try:items=candidate(obj)
                except ValidationError as e:
                    total+=1;reject(name,loc,raw,"malformed",str(e));items=[]
                for j,item in enumerate(items,1):
                    total+=1
                    keyloc=loc+(f".{j}" if len(items)>1 else "")
                    try:
                        stamp=timestamp(item.get("time"))
                        prior=text_value(item.get("source_file"),"Prior source",255,False)
                        prior_line=str(item.get("line_number") or "")
                        if "sensor_name" in item or "value" in item:
                            kind="measurement"
                            sensor=text_value(item.get("sensor_name"),"Sensor name",100)
                            value=number(item.get("value"))
                            message=""
                            key=(kind,stamp,sensor.casefold(),value)
                        else:
                            kind="event";sensor="";value=""
                            message=text_value(item.get("message"),"Event message",10000)
                            key=(kind,stamp,message)
                        if key in exact:
                            reject(name,keyloc,raw,"duplicate","Exact normalized duplicate; earlier record retained.")
                            continue
                        exact.add(key)
                        row=dict(kind=kind,time=stamp,sensor_name=sensor,value=value,message=message,
                            source_file=name,source_record=keyloc,prior_source=prior,prior_line=prior_line,review_flag="")
                        if kind=="measurement":
                            same=(stamp,sensor.casefold())
                            if same in by_time:
                                row["review_flag"]="conflicting values at same sensor and time"
                                for earlier in by_time[same]:earlier["review_flag"]=row["review_flag"]
                            by_time.setdefault(same,[]).append(row)
                        combined.append(row)
                    except ValidationError as e:
                        reject(name,keyloc,raw,"invalid",str(e))
                    if total>MAX_ROWS:raise ValidationError("More than 100,000 normalized input records.")
            if total>MAX_ROWS:raise ValidationError("More than 100,000 normalized input records.")
        source_counts.append(dict(source_file=name,read=total-before[0],kept=len(combined)-before[1],rejected=len(rejects)-before[2]))
    combined.sort(key=lambda r:(r["time"],r["kind"],r["sensor_name"],r["source_file"],r["source_record"]))
    summary=dict(rows_read=total,kept=len(combined),rejected=len(rejects),duplicates=counts["duplicate"],
        invalid=counts["invalid"],malformed=counts["malformed"],conflicting=sum(bool(r["review_flag"]) for r in combined),
        measurements=sum(r["kind"]=="measurement" for r in combined),events=sum(r["kind"]=="event" for r in combined),
        sources=source_counts,notes=["Inputs are uploaded or saved files; hardware provenance is not verified.",
            "Exact duplicates are rejected; conflicting valid values are kept and flagged for review.",
            "Aware timestamps normalized to UTC; naive timestamps retained on their original clock. Use compatible clocks."])
    return {"summary":summary,"combined":combined,"rejected":rejects}

def s6_sources():
    sources={}
    for base,name,pattern in [(S6_EXPORT,"Session 6 cleaned CSV","*/cleaned_logs.csv"),(S6_RECORD,"Session 6 event log","*/events.jsonl")]:
        if not base.is_dir():continue
        for p in sorted(base.glob(pattern),reverse=True):
            # Limit to the UUID-shaped run folders emitted by Session 6.
            if not re.fullmatch(r"[0-9a-f]{32}",p.parent.name) or p.is_symlink() or p.parent.is_symlink() or not p.is_file():continue
            if not p.resolve().is_relative_to(base.resolve()):continue
            key=("cleaned" if base==S6_EXPORT else "event")+":"+p.parent.name
            sources[key]=(f"session06/{p.parent.name}/{p.name}",p,name)
    return sources

def selected_s6(ids,uploaded):
    if len(ids)!=len(set(ids)):raise ValidationError("Duplicate Session 6 selections.")
    sources=s6_sources()
    total=sum(len(raw) for _,raw in uploaded)
    if len(uploaded)+len(ids)>MAX_FILES:raise ValidationError("Maximum 100 files.")
    for key in ids:
        if key not in sources:raise ValidationError("Session 6 source unavailable; refresh the source list.")
        filename,path,_=sources[key]
        # Existing Session 6 recorder exposes a lock; never read active event logs.
        if key.startswith("event:"):
            from .session06 import RECORDER
            with RECORDER.lock:
                if RECORDER.active and RECORDER.run_id==path.parent.name:
                    raise ValidationError("Stop the selected Session 6 recording before using its event log.")
                with path.open("rb") as f:raw=f.read(MAX_BYTES-total+1)
        else:
            with path.open("rb") as f:raw=f.read(MAX_BYTES-total+1)
        total+=len(raw)
        if total>MAX_BYTES:raise ValidationError("Combined files exceed 20 MiB.")
        uploaded.append((filename,raw))
    return uploaded

@session09_bp.get("/session/9")
def page():return render_template("session09.html")
@session09_bp.get("/api/session/9/sources")
def sources():
    return jsonify(success=True,sources=[{"id":k,"name":v[0],"type":v[2]} for k,v in s6_sources().items()])
@session09_bp.post("/api/session/9/integrate")
def run():
    files=upload_files(extensions={".csv",".json",".jsonl",".txt",".log"},allow_empty=True)
    result=integrate(selected_s6(request.form.getlist("session6"),files))
    run_id=uuid.uuid4().hex
    folder=EXPORT_ROOT/run_id;folder.mkdir(parents=True,exist_ok=False)
    artifacts={"combined.csv":csv_bytes(result["combined"],FIELDS),"rejected.csv":csv_bytes(result["rejected"],REJECT_FIELDS),
        "summary.json":json_bytes(result["summary"])}
    for name,data in artifacts.items():(folder/name).write_bytes(data)
    (folder/"evidence.zip").write_bytes(zip_bytes(artifacts).getvalue())
    return jsonify(success=True,run_id=run_id,summary=result["summary"],combined=result["combined"][:PREVIEW],
        rejected=result["rejected"][:PREVIEW],downloads={n:f"/api/session/9/download/{run_id}/{n}" for n in (*artifacts,"evidence.zip")})
@session09_bp.get("/api/session/9/download/<run_id>/<filename>")
def download(run_id,filename):
    if not re.fullmatch(r"[0-9a-f]{32}",run_id) or filename not in {"combined.csv","rejected.csv","summary.json","evidence.zip"}:
        return jsonify(success=False,message="Unknown export."),404
    return send_from_directory(EXPORT_ROOT/run_id,filename,as_attachment=True)
@session09_bp.errorhandler(OSError)
def file_error(e):return jsonify(success=False,message="Unable to read source files or write the export; check filesystem permissions."),503
