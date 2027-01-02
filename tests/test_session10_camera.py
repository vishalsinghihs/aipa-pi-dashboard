"""Session 10 tests for the simple camera box-inspection page."""
import unittest
import time
from pathlib import Path
from unittest.mock import patch

import numpy as np
from flask import Flask

from services import session10 as api
from services.camera import CameraService
from services.session10_iti_model import BoxClassifier


class PresenceTests(unittest.TestCase):
    def setUp(self):
        self.clear = np.full((90, 120, 3), 230, dtype=np.int16)

    def test_clear_reference_arms_and_one_arrival_counts_once(self):
        detector = api.BoxPresence([self.clear.copy() for _ in range(4)])
        arrival = api.Arrival()
        occupied, clear = detector.read(self.clear)
        self.assertFalse(occupied)
        self.assertTrue(clear)
        self.assertFalse(arrival.observe(occupied, clear))
        self.assertFalse(arrival.observe(occupied, clear))
        self.assertFalse(arrival.observe(occupied, clear))

        box = self.clear.copy()
        box[30:70, 30:86] = (120, 60, 30)
        occupied, clear = detector.read(box)
        self.assertTrue(occupied)
        self.assertFalse(clear)
        self.assertFalse(arrival.observe(occupied, clear))
        self.assertTrue(arrival.observe(occupied, clear))
        self.assertFalse(arrival.observe(occupied, clear))

    def test_startup_reference_rejects_box_in_view(self):
        box = self.clear.copy()
        box[30:70, 30:86] = (120, 60, 30)
        self.assertTrue(api.BoxPresence.visible(box))


class CameraLeaseTests(unittest.TestCase):
    def test_session10_lease_excludes_shared_camera_until_release(self):
        camera = CameraService()
        owner = object()
        self.assertTrue(camera.reserve_session10(owner))
        self.assertFalse(camera.start(0))
        camera.release_session10(owner)
        self.assertIsNone(camera._session10_owner)


class MonitorTests(unittest.TestCase):
    class ScriptedCapture:
        def __init__(self, frames):
            self.frames = list(frames)
            self.clear = self.frames[0]

        def read(self):
            if self.frames:
                return True, self.frames.pop(0)
            time.sleep(.01)
            return True, self.clear.copy()

        def release(self):
            pass

    class FakeModel:
        ready = True

        def __init__(self):
            self.labels = iter(("PERFECT", "DAMAGED"))

        def load(self, approved=False):
            pass

        def info(self):
            return {"status": "test model"}

        def classify(self, frame, options):
            return next(self.labels), "test score", .9

    def test_camera_counts_each_passing_box_once(self):
        clear = np.full((480, 640, 3), 230, dtype=np.uint8)
        box = clear.copy()
        box[160:380, 150:450] = (30, 60, 120)
        capture = self.ScriptedCapture([clear.copy() for _ in range(7)] + [box.copy() for _ in range(2)]
                                       + [clear.copy() for _ in range(4)] + [box.copy() for _ in range(2)])
        monitor = api.BoxMonitor()
        monitor.model = self.FakeModel()
        with patch.object(api.camera_service, "reserve_session10", return_value=True), \
                patch.object(api.camera_service, "release_session10"), \
                patch("services.session10.open_capture", return_value=capture):
            monitor.start()
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline and monitor.snapshot()["counts"] != {"perfect": 1, "damaged": 1}:
                time.sleep(.02)
            monitor.stop()
        self.assertEqual(monitor.snapshot()["counts"], {"perfect": 1, "damaged": 1})


class ModelTests(unittest.TestCase):
    class FakeInterpreter:
        def __init__(self, **kwargs):
            self.value = None

        def allocate_tensors(self):
            pass

        def get_input_details(self):
            return [dict(shape=np.array([1, 36, 48, 3]), dtype=np.float32, index=0)]

        def get_output_details(self):
            return [dict(shape=np.array([1, 2]), dtype=np.float32, index=1)]

        def set_tensor(self, index, value):
            self.value = value

        def invoke(self):
            pass

        def get_tensor(self, index):
            return np.array([[.1, .9]], dtype=np.float32)

    def test_included_model_contract_and_perfect_label(self):
        model = BoxClassifier()
        model.load(approved=True, interpreter_type=self.FakeInterpreter)
        label, reason, confidence = model.classify(np.full((480, 640, 3), 120, np.uint8), {})
        self.assertEqual(label, "PERFECT")
        self.assertGreater(confidence, .8)
        self.assertIn("Perfect score", reason)


class RouteTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]
        self.app = Flask(__name__, template_folder=str(root / "templates"), static_folder=str(root / "static"))
        self.app.register_blueprint(api.session10_bp)
        self.client = self.app.test_client()

    def test_page_and_status(self):
        page = self.client.get("/session/10")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Box inspection", page.data)
        self.assertIn(b"Start inspection", page.data)
        status = self.client.get("/api/session/10/status")
        self.assertEqual(status.status_code, 200)
        self.assertEqual(status.json["counts"], {"perfect": 0, "damaged": 0})

    def test_start_passes_camera_choice_and_stop_works(self):
        with patch.object(api.CAM, "start") as start:
            response = self.client.post("/api/session/10/start", json={"backend": "usb", "index": 1})
            self.assertEqual(response.status_code, 200)
            start.assert_called_once_with("usb", 1)
        with patch.object(api.CAM, "stop") as stop:
            response = self.client.post("/api/session/10/stop", json={})
            self.assertEqual(response.status_code, 200)
            stop.assert_called_once_with()

    def test_frame_is_empty_until_camera_provides_real_image(self):
        response = self.client.get("/api/session/10/frame")
        self.assertEqual(response.status_code, 204)


if __name__ == "__main__":
    unittest.main()
