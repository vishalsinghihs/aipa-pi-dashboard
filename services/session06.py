from collections import deque
from datetime import datetime, timezone
from pathlib import Path
import atexit
import csv
import io
import json
import os
import re
import threading
import uuid

from flask import Blueprint, Response, jsonify, render_template, request, send_file

try:
    import paho.mqtt.client as mqtt
    PAHO_AVAILABLE = True
except ImportError:
    mqtt = None
    PAHO_AVAILABLE = False


session06_bp = Blueprint("session06", __name__)

BASE_DIR = Path(__file__).resolve().parent.parent
LOGS_DIR = BASE_DIR / "logs" / "session06"
FIRMWARE_PATH = (
    BASE_DIR / "firmware" / "esp32s3_sensefx_mqtt" / "esp32s3_sensefx_mqtt.ino"
)

MAX_RAW_MESSAGES = 500
MAX_CLEAN_RECORDS = 500
MAX_EXCEPTIONS = 300

ALLOWED_STATUSES = {"OK", "WARN", "ALERT", "INFO", "ERROR"}

TOPIC_DEVICE_RE = re.compile(r"^aipa/session06/([^/]+)/(?:logs|status|cmd)$")
TOPIC_ALLOWED_RE = re.compile(r"^[A-Za-z0-9_/+.#:-]{1,128}$")
DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,48}$")


def utc_now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def parse_timestamp(value):
    """Normalize common date/time formats to UTC 'YYYY-MM-DD HH:MM:SS'.

    Returns (normalized_str, note_or_None, error_or_None).
    """
    if value is None or str(value).strip() == "":
        return utc_now_iso(), "missing_ts_defaulted_to_server_time", None

    if isinstance(value, (int, float)):
        try:
            ts = float(value)
            if ts > 1e12:  # epoch milliseconds
                ts /= 1000.0
            if ts < 946684800 or ts > 4102444800:  # 2000..2100 sanity range
                return None, None, f"Epoch timestamp out of range: {value}"
            dt = datetime.fromtimestamp(ts, tz=timezone.utc)
            return dt.strftime("%Y-%m-%d %H:%M:%S"), "epoch_converted", None
        except (OSError, OverflowError, ValueError):
            return None, None, f"Invalid numeric timestamp: {value}"

    raw = str(value).strip()

    # Numeric string epoch
    if re.fullmatch(r"\d+(\.\d+)?", raw):
        return parse_timestamp(float(raw))

    # ISO-8601 (with optional Z or timezone offset)
    iso_candidate = raw.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(iso_candidate)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        note = None if re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", raw) else "iso_normalized"
        return dt.strftime("%Y-%m-%d %H:%M:%S"), note, None
    except ValueError:
        pass

    formats = [
        ("%d/%m/%Y %H:%M:%S", "dmy_normalized"),
        ("%d-%m-%Y %H:%M:%S", "dmy_normalized"),
        ("%Y/%m/%d %H:%M:%S", "ymd_slash_normalized"),
        ("%d/%m/%Y %H:%M", "dmy_normalized"),
        ("%d-%m-%Y %H:%M", "dmy_normalized"),
        ("%d/%m/%Y", "date_only_normalized"),
        ("%d-%m-%Y", "date_only_normalized"),
        ("%Y/%m/%d", "date_only_normalized"),
        ("%Y-%m-%d", "date_only_normalized"),
    ]
    for fmt, note in formats:
        try:
            dt = datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc)
            return dt.strftime("%Y-%m-%d %H:%M:%S"), note, None
        except ValueError:
            continue

    return None, None, f"Invalid or unsupported date/time format: '{raw}'"


def parse_number(value, field_name, min_val=None, max_val=None, required=False):
    if value is None or str(value).strip() == "":
        if required:
            return None, f"Missing required field '{field_name}'"
        return None, None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None, f"Field '{field_name}' is not numeric: '{value}'"
    if num != num or num in (float("inf"), float("-inf")):
        return None, f"Field '{field_name}' is not finite"
    if min_val is not None and num < min_val:
        return None, f"Field '{field_name}' ({num}) below minimum {min_val}"
    if max_val is not None and num > max_val:
        return None, f"Field '{field_name}' ({num}) above maximum {max_val}"
    return round(num, 3), None


def status_topic_for_data_topic(data_topic):
    if data_topic.endswith("/logs"):
        return data_topic[: -len("/logs")] + "/status"
    return None


def extract_device_from_topic(topic):
    match = TOPIC_DEVICE_RE.match(topic or "")
    return match.group(1) if match else None


class SenseFXMqttService:
    def __init__(self):
        self.lock = threading.RLock()
        self.client = None

        self.state = "disconnected"  # disconnected | connecting | connected | error
        self.last_error = ""
        self.config = {
            "host": os.getenv("AIPA_MQTT_HOST", "127.0.0.1"),
            "port": int(os.getenv("AIPA_MQTT_PORT", "1883")),
            "topic": os.getenv("AIPA_MQTT_TOPIC", "aipa/session06/+/logs"),
            "status_topic": "aipa/session06/+/status",
            "client_id": f"aipa-dashboard-{uuid.uuid4().hex[:6]}",
            "username": "",
            "use_tls": False,
            "keepalive": 60,
        }

        self._next_id = 1
        self.raw_messages = deque(maxlen=MAX_RAW_MESSAGES)
        self.clean_records = deque(maxlen=MAX_CLEAN_RECORDS)
        self.exceptions = deque(maxlen=MAX_EXCEPTIONS)
        self.seen_keys = set()
        self.devices = {}

        self.received_count = 0
        self.cleaned_count = 0
        self.error_count = 0
        self.duplicate_count = 0
        self.last_archive_path = ""

    def _next_seq_id(self):
        current = self._next_id
        self._next_id += 1
        return current

    def _build_client(self, client_id):
        if hasattr(mqtt, "CallbackAPIVersion"):
            return mqtt.Client(
                callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
                client_id=client_id,
                clean_session=True,
            )
        return mqtt.Client(client_id=client_id, clean_session=True)

    def connect(
        self,
        host,
        port=1883,
        topic="aipa/session06/+/logs",
        client_id="",
        username="",
        password="",
        use_tls=False,
        keepalive=60,
    ):
        if not PAHO_AVAILABLE:
            raise RuntimeError(
                "paho-mqtt is not installed. Run: python -m pip install paho-mqtt"
            )

        host = str(host or "").strip()
        if not host or len(host) > 253 or re.search(r"\s", host):
            raise ValueError("Enter a valid MQTT broker hostname or IP address")

        port = int(port)
        if not (1 <= port <= 65535):
            raise ValueError("MQTT port must be between 1 and 65535")

        topic = str(topic or "").strip()
        if not TOPIC_ALLOWED_RE.match(topic):
            raise ValueError("Enter a valid MQTT topic filter")

        keepalive = int(keepalive)
        if not (10 <= keepalive <= 300):
            raise ValueError("Keepalive must be between 10 and 300 seconds")

        client_id = str(client_id or "").strip() or f"aipa-dashboard-{uuid.uuid4().hex[:6]}"
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", client_id):
            raise ValueError("Client ID may only contain letters, numbers, '-' and '_'")

        status_topic = status_topic_for_data_topic(topic)

        self.disconnect()

        with self.lock:
            self.config = {
                "host": host,
                "port": port,
                "topic": topic,
                "status_topic": status_topic or "",
                "client_id": client_id,
                "username": str(username or "").strip(),
                "use_tls": bool(use_tls),
                "keepalive": keepalive,
            }
            self.state = "connecting"
            self.last_error = ""

        client = self._build_client(client_id)
        if username:
            client.username_pw_set(username=username, password=password or None)
        if use_tls:
            client.tls_set()

        def on_connect(client_obj, userdata, flags, reason_code, properties=None):
            code = getattr(reason_code, "value", reason_code)
            if code == 0:
                with self.lock:
                    self.state = "connected"
                    self.last_error = ""
                    sub_topic = self.config["topic"]
                    sub_status = self.config["status_topic"]
                client_obj.subscribe(sub_topic, qos=0)
                if sub_status and sub_status != sub_topic:
                    client_obj.subscribe(sub_status, qos=0)
            else:
                with self.lock:
                    self.state = "error"
                    self.last_error = f"Broker rejected connection (code {reason_code})"

        def on_disconnect(client_obj, userdata, *args):
            with self.lock:
                if self.client is client_obj and self.state != "disconnected":
                    # paho v2 passes (flags, reason_code, properties); v1 passes (rc,)
                    rc = args[1] if len(args) >= 2 else (args[0] if args else 0)
                    code = getattr(rc, "value", rc)
                    if code == 0:
                        self.state = "disconnected"
                    else:
                        self.state = "error"
                        self.last_error = f"Disconnected from broker (code {rc})"

        def on_message(client_obj, userdata, message):
            try:
                payload = message.payload.decode("utf-8", errors="replace")
            except Exception:
                payload = repr(message.payload)
            self.ingest_message(
                topic=message.topic,
                payload=payload,
                source="mqtt",
                qos=int(getattr(message, "qos", 0)),
                retain=bool(getattr(message, "retain", False)),
            )

        client.on_connect = on_connect
        client.on_disconnect = on_disconnect
        client.on_message = on_message
        client.reconnect_delay_set(min_delay=1, max_delay=15)

        try:
            client.connect_async(host, port, keepalive=keepalive)
            client.loop_start()
        except Exception as error:
            with self.lock:
                self.state = "error"
                self.last_error = str(error)
                self.client = None
            raise RuntimeError(f"Could not connect to MQTT broker: {error}")

        with self.lock:
            self.client = client

        return self.get_status()

    def disconnect(self):
        with self.lock:
            client = self.client
            self.client = None
            self.state = "disconnected"

        if client is not None:
            try:
                client.disconnect()
            except Exception:
                pass
            try:
                client.loop_stop()
            except Exception:
                pass

    def publish(self, topic, payload, qos=0, retain=False):
        topic = str(topic or "").strip()
        if not TOPIC_ALLOWED_RE.match(topic) or "+" in topic or "#" in topic:
            raise ValueError("Publish topic must be a concrete MQTT topic (no wildcards)")

        qos = int(qos)
        if qos not in (0, 1, 2):
            raise ValueError("QoS must be 0, 1, or 2")

        if isinstance(payload, (dict, list)):
            payload_str = json.dumps(payload)
        else:
            payload_str = str(payload)

        with self.lock:
            client = self.client
            connected = self.state == "connected"

        if client is None or not connected:
            raise RuntimeError("Connect to an MQTT broker before publishing")

        info = client.publish(topic, payload=payload_str, qos=qos, retain=bool(retain))
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError(f"Publish failed (rc={info.rc})")
        return {"topic": topic, "payload": payload_str, "qos": qos, "retain": bool(retain)}

    def _record_device_status(self, topic, payload, received_at):
        device_id = extract_device_from_topic(topic) or "unknown"
        state = "unknown"
        firmware = None
        ip = None
        try:
            data = json.loads(payload)
            if isinstance(data, dict):
                device_id = str(data.get("device_id") or device_id).strip()
                state = str(data.get("state") or data.get("status") or "online").lower()
                firmware = data.get("firmware")
                ip = data.get("ip")
        except json.JSONDecodeError:
            raw_lower = payload.strip().lower()
            if raw_lower in {"online", "offline"}:
                state = raw_lower

        with self.lock:
            entry = self.devices.setdefault(
                device_id,
                {
                    "device_id": device_id,
                    "state": state,
                    "last_seen": received_at,
                    "message_count": 0,
                    "rssi_dbm": None,
                    "temperature_c": None,
                    "humidity_pct": None,
                    "voltage_v": None,
                    "firmware": None,
                    "ip": None,
                },
            )
            entry["state"] = state
            entry["last_seen"] = received_at
            if firmware:
                entry["firmware"] = str(firmware)
            if ip:
                entry["ip"] = str(ip)

    def ingest_message(self, topic, payload, source="mqtt", qos=0, retain=False):
        received_at = utc_now_iso()

        # Route LWT status topics to the device registry instead of log rows.
        if topic.endswith("/status"):
            self._record_device_status(topic, payload, received_at)
            return {"kind": "status"}

        with self.lock:
            raw_id = self._next_seq_id()
            self.received_count += 1
            raw_entry = {
                "id": raw_id,
                "received_at": received_at,
                "topic": topic,
                "payload": payload,
                "source": source,
                "qos": qos,
                "retain": retain,
                "result": "pending",
            }

            def add_exception(error_type, reason, device_id=None):
                self.error_count += 1
                raw_entry["result"] = error_type
                exc_entry = {
                    "id": raw_id,
                    "received_at": received_at,
                    "topic": topic,
                    "device_id": device_id or extract_device_from_topic(topic) or "unknown",
                    "error_type": error_type,
                    "reason": reason,
                    "payload": payload,
                    "source": source,
                }
                self.exceptions.appendleft(exc_entry)
                self.raw_messages.appendleft(raw_entry)
                return {"kind": "exception", "record": exc_entry}

            try:
                data = json.loads(payload)
            except json.JSONDecodeError as error:
                return add_exception("Malformed JSON", f"JSON parse error: {error.msg}")

            if not isinstance(data, dict):
                return add_exception("Invalid Schema", "Payload must be a JSON object")

            notes = []

            device_id = str(
                data.get("device_id") or extract_device_from_topic(topic) or ""
            ).strip()
            if not device_id:
                device_id = "unknown"
                notes.append("missing_device_id")
            elif not DEVICE_ID_RE.match(device_id):
                return add_exception("Invalid Device ID", f"Bad device_id: '{device_id}'", device_id)

            ts_raw = data.get("timestamp", data.get("date"))
            normalized_ts, ts_note, ts_err = parse_timestamp(ts_raw)
            if ts_err:
                return add_exception("Invalid Date", ts_err, device_id)
            if ts_note:
                notes.append(ts_note)

            temp, err = parse_number(
                data.get("temperature_c", data.get("temp")),
                "temperature_c",
                min_val=-40,
                max_val=125,
                required=True,
            )
            if err:
                return add_exception("Invalid Sensor Value", err, device_id)

            humidity, err = parse_number(
                data.get("humidity_pct", data.get("humidity")),
                "humidity_pct",
                min_val=0,
                max_val=100,
                required=False,
            )
            if err:
                return add_exception("Invalid Sensor Value", err, device_id)

            voltage, err = parse_number(
                data.get("voltage_v", data.get("voltage")),
                "voltage_v",
                min_val=0,
                max_val=30,
                required=False,
            )
            if err:
                return add_exception("Invalid Sensor Value", err, device_id)

            rssi, err = parse_number(
                data.get("rssi_dbm", data.get("rssi")),
                "rssi_dbm",
                min_val=-120,
                max_val=0,
                required=False,
            )
            if err:
                return add_exception("Invalid Sensor Value", err, device_id)

            raw_status = str(data.get("status", "OK")).strip().upper()
            if raw_status not in ALLOWED_STATUSES:
                notes.append(f"status_defaulted_from_{raw_status or 'empty'}")
                clean_status = "INFO"
            else:
                clean_status = raw_status

            seq = data.get("seq")
            seq_val = None
            if seq is not None and str(seq).strip() != "":
                try:
                    seq_val = int(seq)
                except (TypeError, ValueError):
                    notes.append("invalid_seq_ignored")

            dedup_key = (
                (device_id, "seq", seq_val)
                if seq_val is not None
                else (device_id, "ts", normalized_ts, temp, humidity)
            )
            if dedup_key in self.seen_keys:
                self.duplicate_count += 1
                return add_exception(
                    "Duplicate Record",
                    f"Duplicate reading detected for {device_id} (key: {seq_val if seq_val is not None else normalized_ts})",
                    device_id,
                )

            self.seen_keys.add(dedup_key)
            if len(self.seen_keys) > 5000:
                self.seen_keys.clear()

            cleaned = {
                "id": raw_id,
                "timestamp": normalized_ts,
                "received_at": received_at,
                "device_id": device_id,
                "seq": seq_val,
                "temperature_c": temp,
                "humidity_pct": humidity,
                "voltage_v": voltage,
                "rssi_dbm": rssi,
                "status": clean_status,
                "source": source,
                "notes": ", ".join(notes) if notes else "clean",
                "topic": topic,
            }

            self.cleaned_count += 1
            raw_entry["result"] = "Cleaned" if not notes else "Normalized"
            self.clean_records.appendleft(cleaned)
            self.raw_messages.appendleft(raw_entry)

            device = self.devices.setdefault(
                device_id,
                {
                    "device_id": device_id,
                    "state": "online",
                    "last_seen": received_at,
                    "message_count": 0,
                    "rssi_dbm": None,
                    "temperature_c": None,
                    "humidity_pct": None,
                    "voltage_v": None,
                    "firmware": None,
                    "ip": None,
                },
            )
            device["state"] = "online"
            device["last_seen"] = received_at
            device["message_count"] += 1
            device["temperature_c"] = temp
            if humidity is not None:
                device["humidity_pct"] = humidity
            if voltage is not None:
                device["voltage_v"] = voltage
            if rssi is not None:
                device["rssi_dbm"] = rssi
            if data.get("firmware"):
                device["firmware"] = str(data["firmware"])
            if data.get("ip"):
                device["ip"] = str(data["ip"])

            return {"kind": "clean", "record": cleaned}

    def save_cleaned_archive(self):
        with self.lock:
            records = list(reversed(self.clean_records))
            errors = list(reversed(self.exceptions))

        day_folder = LOGS_DIR / datetime.now(timezone.utc).strftime("%Y-%m-%d")
        day_folder.mkdir(parents=True, exist_ok=True)

        csv_path = day_folder / "sensefx_cleaned.csv"
        fieldnames = [
            "timestamp",
            "received_at",
            "device_id",
            "seq",
            "temperature_c",
            "humidity_pct",
            "voltage_v",
            "rssi_dbm",
            "status",
            "source",
            "notes",
            "topic",
        ]
        temp_csv = csv_path.with_suffix(".tmp")
        with temp_csv.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            for row in records:
                writer.writerow({k: row.get(k, "") for k in fieldnames})
        temp_csv.replace(csv_path)

        exc_path = day_folder / "exceptions.jsonl"
        temp_exc = exc_path.with_suffix(".tmp")
        with temp_exc.open("w", encoding="utf-8") as handle:
            for item in errors:
                handle.write(json.dumps(item) + "\n")
        temp_exc.replace(exc_path)

        def display_path(path_obj):
            try:
                return path_obj.relative_to(BASE_DIR).as_posix()
            except ValueError:
                return str(path_obj)

        rel_csv = display_path(csv_path)
        with self.lock:
            self.last_archive_path = rel_csv

        return {
            "csv_path": rel_csv,
            "exceptions_path": display_path(exc_path),
            "cleaned_saved": len(records),
            "exceptions_saved": len(errors),
        }

    def clear_buffers(self):
        with self.lock:
            self.raw_messages.clear()
            self.clean_records.clear()
            self.exceptions.clear()
            self.seen_keys.clear()
            self.received_count = 0
            self.cleaned_count = 0
            self.error_count = 0
            self.duplicate_count = 0

    def get_status(self):
        with self.lock:
            return {
                "paho_available": PAHO_AVAILABLE,
                "state": self.state,
                "connected": self.state == "connected",
                "last_error": self.last_error,
                "config": dict(self.config),
                "stats": {
                    "received": self.received_count,
                    "cleaned": self.cleaned_count,
                    "exceptions": self.error_count,
                    "duplicates": self.duplicate_count,
                    "devices": len(self.devices),
                },
                "devices": sorted(
                    self.devices.values(), key=lambda item: item["device_id"]
                ),
                "last_archive_path": self.last_archive_path,
            }

    def get_logs(self, limit=150):
        limit = max(1, min(int(limit), MAX_RAW_MESSAGES))
        with self.lock:
            return {
                "status": self.get_status(),
                "clean_records": list(self.clean_records)[:limit],
                "raw_messages": list(self.raw_messages)[:limit],
                "exceptions": list(self.exceptions)[:limit],
            }

    def export_csv(self):
        with self.lock:
            records = list(reversed(self.clean_records))
        output = io.StringIO()
        fieldnames = [
            "timestamp",
            "received_at",
            "device_id",
            "seq",
            "temperature_c",
            "humidity_pct",
            "voltage_v",
            "rssi_dbm",
            "status",
            "source",
            "notes",
            "topic",
        ]
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        for row in records:
            writer.writerow({k: row.get(k, "") for k in fieldnames})
        return output.getvalue()

    def export_json(self):
        with self.lock:
            return json.dumps(list(reversed(self.clean_records)), indent=2)

    def export_exceptions_jsonl(self):
        with self.lock:
            return "\n".join(json.dumps(item) for item in reversed(self.exceptions))


mqtt_service = SenseFXMqttService()
atexit.register(mqtt_service.disconnect)


def _json_body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError("Invalid JSON request body")
    return data


def _error(message, status=400):
    return jsonify({"success": False, "message": message}), status


# ==========================================
# PAGE ROUTE
# ==========================================

@session06_bp.route("/session/6")
def session06():
    return render_template("session06.html")


# ==========================================
# API ROUTES
# ==========================================

@session06_bp.route("/api/session/6/status")
def session06_status():
    return jsonify({"success": True, **mqtt_service.get_status()})


@session06_bp.route("/api/session/6/logs")
def session06_logs():
    try:
        limit = request.args.get("limit", 150, type=int)
        data = mqtt_service.get_logs(limit=limit)
        return jsonify({"success": True, **data})
    except (ValueError, TypeError) as error:
        return _error(str(error))


@session06_bp.route("/api/session/6/connect", methods=["POST"])
def session06_connect():
    try:
        data = _json_body()
        status = mqtt_service.connect(
            host=data.get("host", "127.0.0.1"),
            port=data.get("port", 1883),
            topic=data.get("topic", "aipa/session06/+/logs"),
            client_id=data.get("client_id", ""),
            username=data.get("username", ""),
            password=data.get("password", ""),
            use_tls=bool(data.get("use_tls", False)),
            keepalive=data.get("keepalive", 60),
        )
        return jsonify({
            "success": True,
            "message": f"Connecting to {status['config']['host']}:{status['config']['port']}...",
            **status,
        })
    except (ValueError, TypeError) as error:
        return _error(str(error), 400)
    except RuntimeError as error:
        return _error(str(error), 503)


@session06_bp.route("/api/session/6/disconnect", methods=["POST"])
def session06_disconnect():
    mqtt_service.disconnect()
    return jsonify({
        "success": True,
        "message": "Disconnected from MQTT broker",
        **mqtt_service.get_status(),
    })


@session06_bp.route("/api/session/6/publish", methods=["POST"])
def session06_publish():
    try:
        data = _json_body()
        topic = data.get("topic", "")
        payload = data.get("payload", "")
        qos = data.get("qos", 0)
        retain = bool(data.get("retain", False))
        sent = mqtt_service.publish(topic, payload, qos=qos, retain=retain)
        return jsonify({
            "success": True,
            "message": f"Published to {sent['topic']}",
            "sent": sent,
        })
    except (ValueError, TypeError) as error:
        return _error(str(error), 400)
    except RuntimeError as error:
        return _error(str(error), 409)


@session06_bp.route("/api/session/6/simulate", methods=["POST"])
def session06_simulate():
    try:
        data = _json_body()
        mode = str(data.get("mode", "valid")).strip().lower()
        device_id = str(data.get("device_id", "esp32s3_sim")).strip() or "esp32s3_sim"
        topic = f"aipa/session06/{device_id}/logs"

        if mode == "valid":
            seq = mqtt_service._next_id
            payload = json.dumps({
                "device_id": device_id,
                "seq": seq,
                "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "temperature_c": round(24.5 + (seq % 7) * 0.6, 2),
                "humidity_pct": round(52.0 + (seq % 9) * 1.1, 1),
                "voltage_v": round(3.28 + (seq % 4) * 0.02, 2),
                "rssi_dbm": -58 - (seq % 10),
                "status": "OK",
                "firmware": "1.0.0-sim",
            })
        elif mode == "messy_date":
            seq = mqtt_service._next_id
            payload = json.dumps({
                "device_id": device_id,
                "seq": seq,
                "date": "30/12/2026 14:35:08",
                "temperature_c": "27.4",
                "humidity_pct": "61.2",
                "voltage_v": 3.31,
                "rssi_dbm": -64,
                "status": "ok",
            })
        elif mode == "invalid_date":
            payload = json.dumps({
                "device_id": device_id,
                "seq": mqtt_service._next_id,
                "date": "31/02/2026 09:00:00",
                "temperature_c": 26.0,
                "status": "WARN",
            })
        elif mode == "out_of_range":
            payload = json.dumps({
                "device_id": device_id,
                "seq": mqtt_service._next_id,
                "timestamp": utc_now_iso(),
                "temperature_c": 185.0,
                "humidity_pct": 120.0,
                "status": "ALERT",
            })
        elif mode == "malformed":
            payload = '{"device_id":"esp32s3_sim","temperature_c":26.5, broken_json'
        elif mode == "duplicate":
            with mqtt_service.lock:
                latest = mqtt_service.clean_records[0] if mqtt_service.clean_records else None
            if latest:
                payload = json.dumps({
                    "device_id": latest["device_id"],
                    "seq": latest["seq"],
                    "timestamp": latest["timestamp"],
                    "temperature_c": latest["temperature_c"],
                    "humidity_pct": latest["humidity_pct"],
                    "voltage_v": latest["voltage_v"],
                    "rssi_dbm": latest["rssi_dbm"],
                    "status": latest["status"],
                })
            else:
                payload = json.dumps({
                    "device_id": device_id,
                    "seq": 100,
                    "timestamp": utc_now_iso(),
                    "temperature_c": 25.0,
                    "humidity_pct": 55.0,
                    "status": "OK",
                })
        elif mode == "custom":
            payload = str(data.get("payload", ""))
        else:
            return _error("Unknown simulation mode")

        result = mqtt_service.ingest_message(topic=topic, payload=payload, source="simulated")
        return jsonify({
            "success": True,
            "message": f"Simulated '{mode}' message processed ({result['kind']})",
            "result": result,
            "stats": mqtt_service.get_status()["stats"],
        })
    except (ValueError, TypeError) as error:
        return _error(str(error), 400)


@session06_bp.route("/api/session/6/clean", methods=["POST"])
def session06_clean():
    try:
        summary = mqtt_service.save_cleaned_archive()
        return jsonify({
            "success": True,
            "message": f"Saved {summary['cleaned_saved']} cleaned rows and {summary['exceptions_saved']} exceptions to {summary['csv_path']}",
            **summary,
        })
    except OSError as error:
        return _error(f"Could not save log files: {error}", 500)


@session06_bp.route("/api/session/6/clear", methods=["POST"])
def session06_clear():
    mqtt_service.clear_buffers()
    return jsonify({
        "success": True,
        "message": "In-memory message buffers cleared",
        **mqtt_service.get_status(),
    })


@session06_bp.route("/api/session/6/export/<fmt>")
def session06_export(fmt):
    fmt = fmt.lower()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    if fmt == "csv":
        return Response(
            mqtt_service.export_csv(),
            mimetype="text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="sensefx_cleaned_{stamp}.csv"'
            },
        )
    if fmt == "json":
        return Response(
            mqtt_service.export_json(),
            mimetype="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="sensefx_cleaned_{stamp}.json"'
            },
        )
    if fmt == "exceptions":
        return Response(
            mqtt_service.export_exceptions_jsonl(),
            mimetype="application/x-ndjson",
            headers={
                "Content-Disposition": f'attachment; filename="sensefx_exceptions_{stamp}.jsonl"'
            },
        )
    return _error("Unsupported export format", 404)


@session06_bp.route("/api/session/6/firmware")
def session06_firmware():
    if not FIRMWARE_PATH.is_file():
        return _error("ESP32-S3 firmware file not found", 404)
    if request.args.get("download") == "1":
        return send_file(
            FIRMWARE_PATH,
            as_attachment=True,
            download_name="esp32s3_sensefx_mqtt.ino",
            mimetype="text/plain",
        )
    return jsonify({
        "success": True,
        "filename": FIRMWARE_PATH.name,
        "path": FIRMWARE_PATH.relative_to(BASE_DIR).as_posix(),
        "code": FIRMWARE_PATH.read_text(encoding="utf-8"),
    })
