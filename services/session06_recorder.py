"""Live-only recording. Hardware protocol is explicitly configured by the operator."""
from __future__ import annotations

import csv
import io
import json
import math
import os
import re
import secrets
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

from .session06_cleaner import MAX_ROWS, MAX_BYTES

MAX_LINE = 16384
WIRE_FORMATS = ("csv_timestamp", "csv_receive_time", "json_event", "json_readings")
BAUD_RATES = (9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600)
MQTT_TOPIC_CHARS = re.compile(r"^[A-Za-z0-9_./+#:-]{1,128}$")


def validate_mqtt_settings(host, port, topic, username="", password=""):
    host = str(host or "").strip()
    if not host or len(host) > 253 or not re.fullmatch(r"[A-Za-z0-9_.:%-]+", host):
        raise ValueError("Enter a broker hostname or IP address.")
    try:
        port = int(port)
    except (TypeError, ValueError) as error:
        raise ValueError("MQTT port must be a number.") from error
    if not 1 <= port <= 65535:
        raise ValueError("MQTT port must be between 1 and 65535.")
    topic = str(topic or "").strip()
    if not MQTT_TOPIC_CHARS.fullmatch(topic):
        raise ValueError("Enter a valid MQTT topic filter.")
    levels = topic.split("/")
    for index, level in enumerate(levels):
        if "#" in level and (level != "#" or index != len(levels) - 1):
            raise ValueError("The MQTT # wildcard must be the final complete topic level.")
        if "+" in level and level != "+":
            raise ValueError("The MQTT + wildcard must be a complete topic level.")
    username, password = str(username or ""), str(password or "")
    if len(username) > 128 or len(password) > 128 or "\x00" in username or "\x00" in password:
        raise ValueError("MQTT credentials are too long or contain invalid characters.")
    if password and not username:
        raise ValueError("Enter the MQTT username with its password.")
    return host, port, topic, username, password


def serial_ports():
    try:
        from serial.tools import list_ports
        return [{"device": p.device, "description": p.description or p.device} for p in list_ports.comports()]
    except (ImportError, OSError):
        return []


def open_serial(port, baud):
    import serial
    # No commands are transmitted. Some controllers may reset when the host opens a port.
    return serial.Serial(port=port, baudrate=baud, timeout=0.25)


def local_now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, (dict, list, bool)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def decode_line(raw, wire_format, received_time):
    """Return CSV-compatible fields. A malformed actual message becomes one rejected row.
    Missing values and bad timestamps are retained for the cleaner; no values invented.
    """
    try:
        text = raw.decode("utf-8")
        if wire_format.startswith("csv"):
            cells = next(csv.reader([text], strict=True), [])
            if wire_format == "csv_timestamp":
                if [x.strip().lower() for x in cells] in (
                    ["time", "sensor_name", "value"], ["timestamp", "sensor", "value"]
                ):
                    return []
                if len(cells) == 3:
                    return [cells]
            else:
                if [x.strip().lower() for x in cells] in (["sensor_name", "value"], ["sensor", "value"]):
                    return []
                if len(cells) == 2:
                    return [[received_time, *cells]]
        else:
            obj = json.loads(text)
            if isinstance(obj, dict):
                # Only omit time when not supplied. Explicit bad/missing data is preserved.
                stamp = _cell(obj["time"]) if "time" in obj else (_cell(obj["timestamp"]) if "timestamp" in obj else received_time)
                if wire_format == "json_event" and ("sensor_name" in obj or "sensor" in obj or "value" in obj):
                    return [[stamp, _cell(obj.get("sensor_name", obj.get("sensor"))), _cell(obj.get("value"))]]
                if wire_format == "json_readings":
                    readings = obj.get("readings")
                    if isinstance(readings, dict) and readings:
                        return [[stamp, str(sensor), _cell(value)] for sensor, value in readings.items()]
                    metadata = {"time", "timestamp", "device_id", "seq", "status", "firmware", "ip"}
                    flat = [(sensor, value) for sensor, value in obj.items()
                            if sensor.casefold() not in metadata and not isinstance(value, (dict, list))]
                    if flat:
                        return [[stamp, str(sensor), _cell(value)] for sensor, value in flat]
    except (UnicodeDecodeError, csv.Error, ValueError, TypeError, RecursionError):
        pass
    return [["[Malformed input] " + raw.decode("utf-8", errors="backslashreplace")]]


def valid_run_id(run_id):
    return isinstance(run_id, str) and len(run_id) == 32 and all(c in "0123456789abcdef" for c in run_id)


class Recorder:
    def __init__(self, root, port_opener=open_serial, port_scanner=serial_ports,
                 clock=time.monotonic, mqtt_client_factory=None):
        self.root = Path(root)
        self.port_opener, self.port_scanner, self.clock = port_opener, port_scanner, clock
        self.mqtt_client_factory = mqtt_client_factory
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.thread = None
        self.active = False
        self.run_id = None
        self.phase = "disconnected"
        self.last_error = ""
        self.latest = {}
        self.events = []
        self.rows = self.byte_count = self.malformed = 0
        self.last_received = None
        self.started = self.ended = None
        self.config = {}
        self.mqtt_client = None
        self.token = None
        self.stop_reason = ""
        self.elapsed = 0

    def _folder(self):
        return self.root / self.run_id

    def _event(self, message):
        item = {"time": local_now(), "message": message}
        self.events.append(item)
        if len(self.events) > 100:
            self.events = self.events[-100:]
        if self.run_id:
            with (self._folder() / "events.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")
                f.flush()
                os.fsync(f.fileno())

    def _manifest(self, state):
        manifest = {
            "run_id": self.run_id, "state": state, "started_at": self.started,
            "ended_at": self.ended, "duration_seconds": self.config.get("duration_seconds"),
            "source": self.config.get("source"), "port": self.config.get("port"),
            "baud": self.config.get("baud"), "wire_format": self.config.get("wire_format"),
            "mqtt_host": self.config.get("mqtt_host"),
            "mqtt_port": self.config.get("mqtt_port"),
            "mqtt_topic": self.config.get("mqtt_topic"),
            "rows_written": self.rows, "malformed_rows": self.malformed,
            "stop_reason": self.stop_reason
        }
        target = self._folder() / "recording.json"
        temp = target.with_suffix(".tmp")
        with temp.open("w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        temp.replace(target)

    def start(self, source, port="", baud=115200, wire_format="csv_timestamp",
              duration_seconds=3600, mqtt_host="127.0.0.1", mqtt_port=1883,
              mqtt_topic="aipa/session06/+/logs", mqtt_username="", mqtt_password=""):
        if source not in ("serial", "bridge", "mqtt"):
            raise ValueError("Choose MQTT, USB serial, or the local driver bridge.")
        if wire_format not in WIRE_FORMATS:
            raise ValueError("Choose the actual controller data format.")
        duration_seconds = int(duration_seconds)
        if not 1 <= duration_seconds <= 3600:
            raise ValueError("Duration must be 1–3600 seconds.")
        if source == "serial":
            baud = int(baud)
            if baud not in BAUD_RATES:
                raise ValueError("Unsupported baud rate.")
        if source == "serial" and port not in {p["device"] for p in self.port_scanner()}:
            raise ValueError("Select a detected serial port on the Raspberry Pi or host.")
        if source == "mqtt":
            mqtt_host, mqtt_port, mqtt_topic, mqtt_username, mqtt_password = validate_mqtt_settings(
                mqtt_host, mqtt_port, mqtt_topic, mqtt_username, mqtt_password
            )
        with self.lock:
            if self.active or (self.thread and self.thread.is_alive()):
                raise ValueError("A recording is already active or stopping.")
            self.run_id = uuid.uuid4().hex
            self._folder().mkdir(parents=True, exist_ok=False)
            self.config = dict(source=source, port=port if source=="serial" else "",
                               baud=baud if source=="serial" else None,
                               wire_format=wire_format, duration_seconds=duration_seconds,
                               mqtt_host=mqtt_host if source=="mqtt" else "",
                               mqtt_port=mqtt_port if source=="mqtt" else None,
                               mqtt_topic=mqtt_topic if source=="mqtt" else "",
                               mqtt_username=mqtt_username if source=="mqtt" else "",
                               mqtt_password=mqtt_password if source=="mqtt" else "")
            self.token = secrets.token_urlsafe(24) if source == "bridge" else None
            self.started, self.ended = local_now(), None
            self.start_tick = self.clock()
            self.elapsed = 0
            self.last_received = None
            self.latest, self.events = {}, []
            self.rows = self.byte_count = self.malformed = 0
            self.last_error = self.stop_reason = ""
            self.phase = "connecting" if source in ("serial", "mqtt") else "waiting_for_data"
            self.stop_event.clear()
            self._manifest("recording")
            self._event("Recording started; waiting for actual input.")
            self.active = True
            self.thread = threading.Thread(target=self._worker, daemon=True, name="sensefx-recorder")
            self.thread.start()
            return self.snapshot(), self.token

    def _new_mqtt_client(self, client_id):
        if self.mqtt_client_factory is not None:
            return self.mqtt_client_factory(client_id)
        import paho.mqtt.client as mqtt
        if hasattr(mqtt, "CallbackAPIVersion"):
            return mqtt.Client(
                callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
                client_id=client_id,
            )
        return mqtt.Client(client_id=client_id, clean_session=True)

    def _mqtt_worker(self):
        client = None
        try:
            client = self._new_mqtt_client("aipa-s6-" + uuid.uuid4().hex[:12])
            username = self.config.get("mqtt_username", "")
            if username:
                client.username_pw_set(username, self.config.get("mqtt_password") or None)
            with self.lock:
                self.config["mqtt_password"] = ""

            def on_connect(client_obj, _userdata, _flags, reason_code, _properties=None):
                code = getattr(reason_code, "value", reason_code)
                try:
                    connected = int(code) == 0
                except (TypeError, ValueError):
                    connected = False
                with self.lock:
                    if self.stop_event.is_set():
                        return
                    if connected:
                        self.phase, self.last_error = "waiting_for_data", ""
                        client_obj.subscribe(self.config["mqtt_topic"], qos=0)
                        self._event("Connected to MQTT broker; subscribed to the ESP32-S3 topic.")
                    else:
                        self.phase = "disconnected"
                        self.last_error = f"MQTT broker rejected the connection (code {code})."
                        self._event(self.last_error)

            def on_connect_fail(_client_obj, _userdata):
                with self.lock:
                    if not self.stop_event.is_set():
                        self.phase = "disconnected"
                        self.last_error = "Could not connect to the MQTT broker. Check host, port, and broker status."
                        if not self.events or self.events[-1]["message"] != self.last_error:
                            self._event(self.last_error)

            def on_disconnect(_client_obj, _userdata, *args):
                if self.stop_event.is_set():
                    return
                reason_code = args[1] if len(args) >= 2 else (args[0] if args else "unknown")
                code = getattr(reason_code, "value", reason_code)
                with self.lock:
                    self.phase = "disconnected"
                    self.last_error = f"Disconnected from MQTT broker (code {code}). Reconnecting."
                    if not self.events or self.events[-1]["message"] != self.last_error:
                        self._event(self.last_error)

            def on_message(_client_obj, _userdata, message):
                if self.stop_event.is_set():
                    return
                payload = bytes(message.payload)
                if len(payload) > MAX_LINE:
                    self.ingest(payload[:MAX_LINE], incomplete=True)
                else:
                    self.ingest(payload)

            client.on_connect = on_connect
            client.on_connect_fail = on_connect_fail
            client.on_disconnect = on_disconnect
            client.on_message = on_message
            with self.lock:
                self.mqtt_client = client
                self._event(f"Connecting to MQTT broker {self.config['mqtt_host']}:{self.config['mqtt_port']}.")
            client.connect_async(self.config["mqtt_host"], self.config["mqtt_port"], keepalive=60)
            client.loop_start()
            while not self.stop_event.is_set() and not self._expired():
                self.stop_event.wait(0.25)
        except Exception as exc:
            with self.lock:
                self.phase = "disconnected"
                self.last_error = f"MQTT recorder failed ({type(exc).__name__}). Check broker settings and dependency."
                self.stop_reason = self.last_error
                self.stop_event.set()
                self._event(self.last_error)
        finally:
            # Mark the worker as intentionally finished before closing MQTT so
            # a clean disconnect at the duration limit is not logged as a retry.
            self.stop_event.set()
            if client is not None:
                try:
                    client.disconnect()
                except Exception:
                    pass
                try:
                    client.loop_stop()
                except Exception:
                    pass
            with self.lock:
                self.mqtt_client = None
                self.config["mqtt_password"] = ""

    def _expired(self):
        return self.clock() - self.start_tick >= self.config["duration_seconds"]

    def _write_rows(self, rows):
        if not rows:
            return
        with self.lock:
            if not self.active:
                return
            stamp = local_now()
            path = self._folder() / f"sensor_log_{stamp[:10]}.csv"
            fresh = not path.exists()
            buffer = io.StringIO(newline="")
            writer = csv.writer(buffer, lineterminator="\n")
            if fresh:
                writer.writerow(["time", "sensor_name", "value"])
            for row in rows:
                # A physical line per record, even for malformed input.
                writer.writerow([str(x).replace("\r", "\\r").replace("\n", "\\n") for x in row])
            data = buffer.getvalue().encode("utf-8")
            if self.rows + len(rows) > MAX_ROWS or self.byte_count + len(data) > MAX_BYTES:
                self.stop_reason = "Recording limit reached (100,000 rows or 20 MiB); stopped without fabricating data."
                self.stop_event.set()
                return
            try:
                with path.open("ab") as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
            except OSError:
                self.last_error = "Unable to write recording to disk."
                self.stop_reason = self.last_error
                self.stop_event.set()
                return
            self.rows += len(rows)
            self.byte_count += len(data)
            self.last_received = self.clock()
            self.phase = "receiving"
            for row in rows:
                if len(row) != 3:
                    self.malformed += 1
                    continue
                sensor = row[1].strip()
                if sensor:
                    self.latest[sensor] = {"sensor": sensor, "time": row[0], "value": row[2]}
                    if len(self.latest) > 100:
                        self.latest.pop(next(iter(self.latest)))

    def ingest(self, raw, *, incomplete=False):
        with self.lock:
            if not self.active or self.stop_event.is_set() or self._expired():
                return
            stamp = local_now()
            if incomplete:
                rows = [["[Incomplete input] " + raw[:MAX_LINE].decode("utf-8", errors="backslashreplace")]]
            else:
                rows = decode_line(raw, self.config["wire_format"], stamp)
            self._write_rows(rows)

    def bridge_ingest(self, raw, token):
        with self.lock:
            if not self.active or self.config.get("source") != "bridge" or self.stop_event.is_set() or self._expired():
                raise ValueError("No active local bridge recording.")
            if not isinstance(token, str) or not self.token or not secrets.compare_digest(token, self.token):
                raise PermissionError("Invalid recording token.")
            if len(raw) > MAX_LINE:
                raise ValueError("Message exceeds 16 KiB.")
            lines = raw.splitlines()
            if not lines:
                raise ValueError("No input message.")
            for line in lines:
                self.ingest(line)
            return self.rows

    def _worker(self):
        pending = bytearray()
        connection = None
        discard = False
        try:
            if self.config["source"] == "mqtt":
                self._mqtt_worker()
            else:
                while not self.stop_event.is_set() and not self._expired():
                    if self.config["source"] == "bridge":
                        self.stop_event.wait(0.2)
                        continue
                    if connection is None:
                        try:
                            connection = self.port_opener(self.config["port"], self.config["baud"])
                            with self.lock:
                                self.phase, self.last_error = "waiting_for_data", ""
                                self._event("Serial port opened; awaiting controller readings.")
                        except Exception as exc:
                            with self.lock:
                                message = f"Serial unavailable ({type(exc).__name__}); retrying selected port."
                                if message != self.last_error:
                                    self._event(message)
                                self.phase, self.last_error = "disconnected", message
                            self.stop_event.wait(1)
                            continue
                    try:
                        chunk = connection.read(min(4096, max(1, getattr(connection, "in_waiting", 1))))
                        for byte in chunk:
                            if byte == 10:
                                if not discard:
                                    self.ingest(bytes(pending).rstrip(b"\r"))
                                pending.clear()
                                discard = False
                            elif not discard:
                                pending.append(byte)
                                if len(pending) > MAX_LINE:
                                    self.ingest(bytes(pending), incomplete=True)
                                    pending.clear()
                                    discard = True
                    except Exception as exc:
                        if pending:
                            self.ingest(bytes(pending), incomplete=True)
                        pending.clear()
                        discard = False
                        try:
                            connection.close()
                        except Exception:
                            pass
                        connection = None
                        with self.lock:
                            self.phase = "disconnected"
                            self.last_error = f"Serial read failed ({type(exc).__name__}); retrying."
                            self._event(self.last_error)
                        self.stop_event.wait(1)
        except Exception as exc:
            with self.lock:
                self.last_error = f"Recorder failed ({type(exc).__name__})."
                self.stop_reason = self.last_error
        finally:
            if connection is not None:
                try:
                    connection.close()
                except Exception:
                    pass
            with self.lock:
                # Preserve a final partial actual line even if time expired or Stop was clicked.
                if pending:
                    self._write_rows([["[Incomplete input] " + bytes(pending).decode("utf-8", errors="backslashreplace")]])
                self.elapsed = min(self.config["duration_seconds"], max(0, int(self.clock()-self.start_tick)))
                self.ended = local_now()
                self.stop_reason = self.stop_reason or ("Duration complete." if self._expired() else "Stopped by operator.")
                self.active = False
                self.phase = "finished"
                self.token = None
                try:
                    self._event(self.stop_reason)
                    self._manifest("finished")
                except OSError:
                    self.last_error = "Recording stopped; unable to update metadata. Previously saved CSV files are retained."

    def stop(self):
        with self.lock:
            if self.active:
                self.stop_event.set()
            thread = self.thread
        if thread and thread.is_alive():
            thread.join(timeout=3)
        return self.snapshot()

    def snapshot(self):
        with self.lock:
            elapsed = min(self.config.get("duration_seconds", 0), max(0, int(self.clock()-self.start_tick))) if self.active else self.elapsed
            phase = self.phase
            if self.active and self.stop_event.is_set():
                phase = "stopping"
            elif self.active and phase == "receiving" and self.last_received is not None and self.clock()-self.last_received > 5:
                phase = "no_recent_data"
            return {
                "active": self.active, "run_id": self.run_id, "phase": phase,
                "elapsed_seconds": elapsed, "duration_seconds": self.config.get("duration_seconds", 3600),
                "rows_written": self.rows, "malformed_rows": self.malformed,
                "latest": list(self.latest.values()), "events": self.events[-20:],
                "last_error": self.last_error, "stop_reason": self.stop_reason,
                "source": self.config.get("source"), "port": self.config.get("port"),
                "wire_format": self.config.get("wire_format"),
                "mqtt_host": self.config.get("mqtt_host"),
                "mqtt_port": self.config.get("mqtt_port"),
                "mqtt_topic": self.config.get("mqtt_topic"),
            }

    def recordings(self):
        with self.lock:
            records = []
            if self.root.exists():
                for folder in self.root.iterdir():
                    if not folder.is_dir() or not valid_run_id(folder.name):
                        continue
                    try:
                        meta = json.loads((folder / "recording.json").read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        meta = {"run_id": folder.name, "state": "metadata unavailable"}
                    meta["run_id"] = folder.name
                    if self.active and folder.name == self.run_id:
                        meta["state"] = "recording"
                        meta["rows_written"] = self.rows
                    elif meta.get("state") == "recording":
                        meta["state"] = "interrupted"
                        meta["rows_written"] = None
                    meta["files"] = sorted(p.name for p in folder.glob("sensor_log_*.csv") if p.is_file())
                    records.append(meta)
            return sorted(records, key=lambda r: str(r.get("started_at", "")), reverse=True)
