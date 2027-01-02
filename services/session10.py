"""Simple Session 10 box inspection based on the ITI Session 12 flow."""
from __future__ import annotations

import atexit
import threading
import time

import cv2
import numpy as np
from flask import Blueprint, Response, jsonify, render_template, request

from .camera import camera_service
from .session10_camera import CameraError, open_capture
from .session10_iti_model import BoxClassifier

session10_bp = Blueprint("session10", __name__)
BELT = (slice(22, 77), slice(24, 96))
EXPOSURE = (slice(6, 18), slice(24, 96))
ARRIVAL_STRIP = slice(23, 49)


class InputError(ValueError):
    pass


class BoxPresence:
    """Detect a box against a short, clean-belt reference."""

    @staticmethod
    def image(jpeg):
        frame = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            raise InputError("Could not read a camera frame.")
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        return cv2.resize(rgb, (120, 90), interpolation=cv2.INTER_LINEAR).astype(np.int16)

    @staticmethod
    def visible(frame):
        region = frame[18:83, 16:106]
        red, green, blue = region[..., 0], region[..., 1], region[..., 2]
        brown = (red >= 45) & (red - blue >= 18) & (red - green >= 5) & (green - blue >= 6)
        if (brown.mean() >= .055 and (brown.sum(axis=0) >= 5).sum() >= 18
                and (brown.sum(axis=1) >= 5).sum() >= 16):
            return True
        dark = region.max(axis=2) <= 120
        return bool(dark.mean() >= .10 and (dark.sum(axis=0) >= 7).sum() >= 21
                    and (dark.sum(axis=1) >= 7).sum() >= 18)

    def __init__(self, samples):
        samples = np.stack(samples)
        self.reference = np.median(samples, axis=0).astype(np.int16)
        delta = np.abs(samples[:, BELT[0], BELT[1]] - self.reference[BELT])
        if np.any(delta.mean(axis=(1, 2, 3)) > 12):
            raise InputError("The camera moved during setup. Keep it still and start again.")

    def read(self, frame):
        delta = frame - self.reference
        offset = np.median(delta[EXPOSURE], axis=(0, 1)).clip(-24, 24)
        belt = delta[BELT]
        changed = np.abs(belt - offset).mean(axis=2) > 25
        brown = belt[..., 0] - belt[..., 2] > 13
        strip = float(changed[:, ARRIVAL_STRIP].mean())
        occupied = strip >= .36 and changed.mean() >= .20 and (changed & brown).mean() >= .025
        return bool(occupied), strip <= .08


class Arrival:
    """Emit one event when a box enters after the belt has cleared."""

    def __init__(self):
        self.armed = False
        self.clear_samples = self.occupied_samples = 0

    def observe(self, occupied, clear):
        self.clear_samples = self.clear_samples + 1 if clear else 0
        if self.clear_samples >= 3:
            self.armed = True
        self.occupied_samples = self.occupied_samples + 1 if occupied else 0
        if self.armed and self.occupied_samples >= 2:
            self.armed = False
            self.occupied_samples = 0
            return True
        return False


class BoxMonitor:
    def __init__(self):
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.thread = None
        self.owner = object()
        self.model = BoxClassifier()
        self.running = False
        self.camera_status = "Camera stopped"
        self.detail = "Select Start inspection to begin."
        self.label = "waiting"
        self.jpeg = None
        self.jpeg_time = 0.0
        self.counts = {"perfect": 0, "damaged": 0}
        self.recent = []
        self.backend, self.index = "usb", 0

    def start(self, backend="usb", index=0):
        if backend not in ("usb", "csi"):
            raise InputError("Choose the connected camera.")
        try:
            index = int(index)
        except (TypeError, ValueError, OverflowError) as exc:
            raise InputError("Camera index must be a whole number.") from exc
        if not 0 <= index <= 63:
            raise InputError("Camera index must be from 0 to 63.")
        with self.lock:
            if self.running or (self.thread and self.thread.is_alive()):
                raise InputError("Session 10 is already running. Stop it before restarting.")
        try:
            if not self.model.ready:
                self.model.load(approved=True)
        except ValueError as exc:
            raise InputError(str(exc)) from exc
        if not camera_service.reserve_session10(self.owner):
            raise InputError("Camera is busy. Close its preview in the other AIPA session first.")
        with self.lock:
            self.stop_event.clear()
            self.running = True
            self.camera_status = "Opening camera"
            self.detail = "Clear the belt. Setting the camera reference."
            self.label = "waiting"
            self.jpeg = None
            self.jpeg_time = 0.0
            self.counts = {"perfect": 0, "damaged": 0}
            self.recent = []
            self.backend, self.index = backend, index
            self.thread = threading.Thread(target=self._work, daemon=True, name="session10-box-camera")
            self.thread.start()

    def stop(self):
        self.stop_event.set()
        with self.lock:
            thread = self.thread
            self.running = False
            self.camera_status = "Stopping camera" if thread and thread.is_alive() else "Camera stopped"
        if thread and thread.is_alive():
            thread.join(timeout=2)
        with self.lock:
            if not thread or not thread.is_alive():
                self.camera_status = "Camera stopped"
                self.detail = "Inspection stopped. Start again for a new count."
                self.jpeg = None

    def _work(self):
        capture = None
        try:
            capture = open_capture(self.backend, self.index)
            samples, presence, arrival = [], None, Arrival()
            with self.lock:
                self.camera_status = "Camera open · real frames"
            while not self.stop_event.is_set():
                ok, frame = capture.read()
                if not ok or frame is None or frame.ndim != 3 or frame.shape[2] != 3 or not frame.size:
                    with self.lock:
                        self.camera_status = "Waiting for camera frames"
                    self.stop_event.wait(.1)
                    continue
                success, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
                if not success:
                    continue
                raw = encoded.tobytes()
                small = BoxPresence.image(raw)
                if presence is None:
                    if BoxPresence.visible(small):
                        samples.clear()
                        with self.lock:
                            self.detail = "Remove the box from the camera area for setup."
                    else:
                        samples.append(small)
                        if len(samples) >= 4:
                            try:
                                presence = BoxPresence(samples[-4:])
                                samples.clear()
                                with self.lock:
                                    self.detail = "Ready. Move one box through the camera area at a time."
                            except InputError:
                                samples.clear()
                                with self.lock:
                                    self.detail = "Keep the camera still. Rechecking the clear belt."
                else:
                    occupied, clear = presence.read(small)
                    if arrival.observe(occupied, clear):
                        label, reason, confidence = self.model.classify(frame, {})
                        key = {"PERFECT": "perfect", "DAMAGED": "damaged"}.get(label, "unknown")
                        with self.lock:
                            self.label = key
                            if key in self.counts:
                                self.counts[key] += 1
                            if key == "unknown":
                                self.detail = "Check box · model confidence is low."
                            else:
                                score = f" · {confidence:.0%} confidence" if confidence is not None else ""
                                self.detail = f"{key.title()} box{score}. {reason}"
                            self.recent.insert(0, {"time": time.strftime("%H:%M:%S"), "label": key})
                            del self.recent[8:]
                with self.lock:
                    self.jpeg = raw
                    self.jpeg_time = time.monotonic()
        except Exception as exc:
            with self.lock:
                self.camera_status = str(exc) if isinstance(exc, CameraError) else "Camera inspection stopped. Check the camera and Flask log."
                self.detail = self.camera_status
                self.running = False
        finally:
            if capture is not None:
                try:
                    capture.release()
                except Exception:
                    with self.lock:
                        self.camera_status = "Camera release failed. Restart Flask before opening it again."
            camera_service.release_session10(self.owner)
            with self.lock:
                self.running = False
                if self.camera_status in ("Camera open · real frames", "Stopping camera"):
                    self.camera_status = "Camera stopped"
                self.jpeg = None

    def snapshot(self):
        with self.lock:
            fresh = self.jpeg is not None and time.monotonic() - self.jpeg_time < 2
            info = self.model.info()
            return {
                "running": self.running,
                "camera_status": self.camera_status,
                "frame_fresh": fresh,
                "model_ready": self.model.ready,
                "model_status": info["status"],
                "label": self.label,
                "detail": self.detail,
                "counts": dict(self.counts),
                "recent": list(self.recent),
            }


CAM = BoxMonitor()
atexit.register(CAM.stop)


def json_body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise InputError("Invalid request.")
    return data


@session10_bp.errorhandler(InputError)
def invalid(error):
    return jsonify(success=False, message=str(error)), 400


@session10_bp.get("/session/10")
def page():
    return render_template("session10.html")


@session10_bp.get("/api/session/10/status")
def status():
    return jsonify(success=True, **CAM.snapshot())


@session10_bp.post("/api/session/10/start")
def start():
    data = json_body()
    CAM.start(data.get("backend", "usb"), data.get("index", 0))
    return jsonify(success=True, **CAM.snapshot())


@session10_bp.post("/api/session/10/stop")
def stop():
    CAM.stop()
    return jsonify(success=True, **CAM.snapshot())


@session10_bp.get("/api/session/10/frame")
def frame():
    with CAM.lock:
        raw = CAM.jpeg if CAM.jpeg and time.monotonic() - CAM.jpeg_time < 2 else None
    if raw is None:
        return "", 204, {"Cache-Control": "no-store"}
    return Response(raw, mimetype="image/jpeg", headers={"Cache-Control": "no-store"})
