"""Flask integration for the AIPA Session 06 dashboard."""
from pathlib import Path
import json
import atexit
import uuid
import io
from zipfile import ZipFile, ZIP_DEFLATED

from flask import Blueprint, jsonify, render_template, request, send_from_directory, send_file
from werkzeug.exceptions import RequestEntityTooLarge

from .session06_cleaner import (
    MAX_BYTES, MAX_FILES, PREVIEW, clean_files,
    clean_folder, run_exception_tests, write_outputs,
)

from .session06_recorder import Recorder, serial_ports, valid_run_id, MAX_LINE

BASE = Path(__file__).resolve().parent.parent
EXPORT_ROOT = BASE / "exports" / "session06"
RECORDER = Recorder(BASE / "datasets" / "session06" / "recordings")
atexit.register(RECORDER.stop)
session06_bp = Blueprint("session06", __name__)
DOWNLOADS = {"cleaned_logs.csv", "rejected_logs.csv", "summary.json",
             "exception_tests.json", "evidence.zip"}


@session06_bp.get("/session/6")
def session06_dashboard():
    return render_template("session06.html")


@session06_bp.post("/api/session/6/clean")
def run_cleaner():
    # Check the request before reading multipart data.
    if request.content_length is not None and request.content_length > MAX_BYTES + 1024 * 1024:
        return jsonify(success=False, message="Upload exceeds the request size limit."), 413
    try:
        mode = request.form.get("mode", "upload")
        format_key = request.form.get("format", "standard")
        ranges = json.loads(request.form.get("ranges") or "{}")
        interval = request.form.get("interval")
        if mode == "recording":
            run_id = request.form.get("recording_id", "")
            with RECORDER.lock:
                if RECORDER.active:
                    raise ValueError("Stop the active recording before running the cleaner.")
                if run_id == "all":
                    folder = RECORDER.root
                    records = RECORDER.recordings()
                elif valid_run_id(run_id) and (RECORDER.root / run_id).is_dir():
                    folder = RECORDER.root / run_id
                    records = [r for r in RECORDER.recordings() if r["run_id"] == run_id]
                else:
                    raise ValueError("Select a saved recording.")
                result = clean_folder(folder, format_key=format_key, ranges=ranges,
                                      expected_interval=interval,
                                      source="Recorded device input — provenance depends on selected SenseFX interface")
                result["summary"]["recordings"] = records
                result["summary"]["recording_events"] = []
                for record in records[:100]:
                    event_file = RECORDER.root / record["run_id"] / "events.jsonl"
                    if event_file.is_file():
                        try:
                            from collections import deque
                            with event_file.open(encoding="utf-8") as handle:
                                events = [json.loads(line) for line in deque(handle, maxlen=100)]
                            result["summary"]["recording_events"].append({"run_id":record["run_id"], "events":events})
                        except (OSError, ValueError):
                            result["summary"]["issues"].append("A recording event log could not be read.")
        elif mode == "upload":
            uploaded = request.files.getlist("files")
            if not uploaded or len(uploaded) > MAX_FILES:
                raise ValueError(f"Select 1–{MAX_FILES} CSV files.")
            files = []
            total = 0
            for f in uploaded:
                # Names are metadata only: never use uploaded paths for writes.
                name = (f.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
                if not name.lower().endswith(".csv"):
                    raise ValueError("Only CSV files are accepted.")
                data = f.stream.read(MAX_BYTES - total + 1)
                total += len(data)
                if total > MAX_BYTES:
                    raise ValueError("Combined file size exceeds 20 MiB.")
                files.append((name, data))
            result = clean_files(files, format_key=format_key, ranges=ranges,
                                 expected_interval=interval)
        else:
            raise ValueError("Invalid input mode.")
        tests = run_exception_tests()
        run_id = uuid.uuid4().hex
        write_outputs(result, EXPORT_ROOT / run_id, tests)
        return jsonify(success=True, run_id=run_id, summary=result["summary"],
                       cleaned=result["cleaned"][:PREVIEW], rejected=result["rejected"][:PREVIEW],
                       tests=tests, preview_limit=PREVIEW,
                       downloads={n: f"/api/session/6/download/{run_id}/{n}" for n in sorted(DOWNLOADS)})
    except RequestEntityTooLarge:
        return jsonify(success=False, message="Upload too large."), 413
    except (ValueError, TypeError, OverflowError) as error:
        return jsonify(success=False, message=str(error)), 400
    except OSError:
        return jsonify(success=False, message="Unable to access log files or write output."), 500


@session06_bp.get("/api/session/6/tests")
def exception_tests():
    return jsonify(success=True, tests=run_exception_tests())


@session06_bp.get("/api/session/6/download/<run_id>/<filename>")
def download(run_id, filename):
    if len(run_id) != 32 or any(c not in "0123456789abcdef" for c in run_id) or filename not in DOWNLOADS:
        return jsonify(success=False, message="Invalid download."), 404
    return send_from_directory(EXPORT_ROOT / run_id, filename, as_attachment=True)


@session06_bp.get("/api/session/6/recording/status")
def recording_status():
    return jsonify(success=True, status=RECORDER.snapshot(), recordings=RECORDER.recordings())


@session06_bp.get("/api/session/6/recording/ports")
def recording_ports():
    return jsonify(success=True, ports=serial_ports())


@session06_bp.post("/api/session/6/recording/start")
def recording_start():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(success=False, message="Invalid JSON."), 400
    try:
        state, token = RECORDER.start(
            source=data.get("source", "serial"), port=data.get("port", ""),
            baud=data.get("baud", 115200), wire_format=data.get("wire_format", "csv_timestamp"),
            duration_seconds=data.get("duration_seconds", 3600),
            mqtt_host=data.get("mqtt_host", "127.0.0.1"),
            mqtt_port=data.get("mqtt_port", 1883),
            mqtt_topic=data.get("mqtt_topic", "aipa/session06/+/logs"),
            mqtt_username=data.get("mqtt_username", ""),
            mqtt_password=data.get("mqtt_password", ""),
        )
        return jsonify(success=True, status=state, bridge_token=token)
    except (ValueError, TypeError, OverflowError) as error:
        return jsonify(success=False, message=str(error)), 400
    except OSError:
        return jsonify(success=False, message="Unable to create recording folder."), 500


@session06_bp.post("/api/session/6/recording/stop")
def recording_stop():
    return jsonify(success=True, status=RECORDER.stop())


@session06_bp.post("/api/session/6/recording/ingest")
def recording_ingest():
    # Only an existing driver running on this host may push, with the per-run token.
    if request.remote_addr not in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
        return jsonify(success=False, message="Local driver bridge is loopback-only."), 403
    if request.content_length is None or request.content_length > MAX_LINE:
        return jsonify(success=False, message="Message length must be provided and <=16 KiB."), 413
    try:
        count = RECORDER.bridge_ingest(request.get_data(), request.headers.get("X-Recording-Token"))
        return jsonify(success=True, rows_written=count)
    except PermissionError as error:
        return jsonify(success=False, message=str(error)), 403
    except ValueError as error:
        return jsonify(success=False, message=str(error)), 400


@session06_bp.get("/api/session/6/recording/raw/<run_id>")
def raw_recording(run_id):
    if not valid_run_id(run_id):
        return jsonify(success=False, message="Invalid recording."), 404
    with RECORDER.lock:
        if RECORDER.active and RECORDER.run_id == run_id:
            return jsonify(success=False, message="Stop the recording first."), 409
        folder = RECORDER.root / run_id
        if not folder.is_dir():
            return jsonify(success=False, message="Recording not found."), 404
        archive = io.BytesIO()
        files = [p for p in folder.glob("sensor_log_*.csv") if p.is_file()]
        files += [folder / name for name in ("recording.json", "events.jsonl") if (folder / name).is_file()]
        if sum(p.stat().st_size for p in files) > MAX_BYTES + 2*1024*1024:
            return jsonify(success=False, message="Archive exceeds size limit."), 413
        with ZipFile(archive, "w", ZIP_DEFLATED) as z:
            for p in files:
                z.write(p, p.name)
        archive.seek(0)
    return send_file(archive, mimetype="application/zip", as_attachment=True,
                     download_name=f"sensefx_raw_{run_id}.zip")
