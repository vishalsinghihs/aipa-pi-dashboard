"""Shared, dependency-free validation/export helpers for Sessions 07–09."""
from __future__ import annotations
import csv
import io
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from flask import jsonify, request, send_file
from werkzeug.exceptions import RequestEntityTooLarge

ROOT = Path(__file__).resolve().parent.parent
MAX_BYTES = 20 * 1024 * 1024
MAX_ROWS = 100_000
MAX_FILES = 100
PREVIEW = 200

class ValidationError(ValueError):
    pass

def text_value(value, name, maxlen=200, required=True):
    if value is None and not required:
        return ""
    if not isinstance(value, str):
        raise ValidationError(f"{name} must be text.")
    value = value.strip()
    if required and not value:
        raise ValidationError(f"{name} is required.")
    if len(value) > maxlen or any(ord(c)<32 for c in value):
        raise ValidationError(f"{name}: maximum {maxlen} characters and no control characters.")
    return value

def number(value, name="Value"):
    if isinstance(value, bool) or value is None or (isinstance(value,str) and not value.strip()):
        raise ValidationError(f"{name} must be a finite number.")
    try:
        value = float(value)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValidationError(f"{name} must be a finite number.") from exc
    if not math.isfinite(value) or abs(value)>1e308:
        raise ValidationError(f"{name} must be a finite number within ±1e308.")
    return value

def integer(value, name="ID", minimum=1, maximum=2**31-1):
    if isinstance(value,bool) or not re.fullmatch(r"[0-9]+",str(value or "")):
        raise ValidationError(f"{name} must be a whole number.")
    value=int(value)
    if not minimum<=value<=maximum:
        raise ValidationError(f"{name} must be between {minimum} and {maximum}.")
    return value

def timestamp(value, *, mysql=False):
    """Aware timestamps normalize to UTC; MySQL also converts naive Pi-local times to UTC."""
    value=text_value(value,"Timestamp",64)
    if not re.match(r"^\d{4}-\d\d-\d\d[ T]\d\d:\d\d",value):
        raise ValidationError("Timestamp must include date and time (ISO / YYYY-MM-DD HH:MM:SS).")
    try:
        dt=datetime.fromisoformat(value.replace("Z","+00:00"))
        if dt.tzinfo or mysql:
            dt=dt.astimezone(timezone.utc).replace(tzinfo=None)
        if mysql and not 1000<=dt.year<=9999:
            raise ValueError()
    except (ValueError, OverflowError):
        raise ValidationError("Invalid date/time.")
    return dt.isoformat(sep=" ",timespec="microseconds")

def json_body():
    data=request.get_json(silent=True)
    if not isinstance(data,dict):
        raise ValidationError("Expected a JSON object.")
    return data

def upload_files(field="files", extensions=None, allow_empty=False):
    files=request.files.getlist(field)
    if not files and not allow_empty:
        raise ValidationError("Select at least one file.")
    if len(files)>MAX_FILES:
        raise ValidationError(f"Maximum {MAX_FILES} files.")
    result=[]; size=0
    for f in files:
        name=(f.filename or "").replace("\\","/").rsplit("/",1)[-1]
        name=text_value(name,"Filename",240)
        if extensions and Path(name).suffix.lower() not in extensions:
            raise ValidationError(f"Unsupported file: {name}.")
        raw=f.stream.read(MAX_BYTES-size+1);size+=len(raw)
        if size>MAX_BYTES:
            raise ValidationError("Total input exceeds 20 MiB.")
        result.append((name,raw))
    return result

def csv_bytes(rows, fields):
    out=io.StringIO(newline="")
    writer=csv.DictWriter(out, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    def safe(v):
        if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")):
            return "'"+v
        return v
    for row in rows:
        writer.writerow({k:safe(row.get(k,"")) for k in fields})
    return out.getvalue().encode("utf-8")

def json_bytes(data):
    return json.dumps(data,ensure_ascii=False,indent=2,default=str,allow_nan=False).encode("utf-8")

def zip_bytes(files):
    out=io.BytesIO()
    with ZipFile(out,"w",ZIP_DEFLATED) as z:
        for name, data in files.items():z.writestr(name,data)
    out.seek(0);return out

def send_zip(files,name):
    return send_file(zip_bytes(files),mimetype="application/zip",as_attachment=True,download_name=name)

def attach_errors(bp):
    @bp.errorhandler(ValidationError)
    def invalid(err):return jsonify(success=False,message=str(err)),400
    @bp.errorhandler(RequestEntityTooLarge)
    def too_large(err):return jsonify(success=False,message="Input exceeds the upload limit."),413
