import cv2
import threading
import time


class CameraService:

    def __init__(self):
        self.camera = None
        self.lock = threading.Lock()
        self._session10_owner = None

    # Session 10 exclusive camera lease
    def reserve_session10(self, owner):
        with self.lock:
            if self._session10_owner is not None or (self.camera is not None and self.camera.isOpened()):
                return False
            self._session10_owner = owner
            return True

    def release_session10(self, owner):
        with self.lock:
            if self._session10_owner is owner:
                self._session10_owner = None

    def start(self, camera_index=0):
        with self.lock:
            if self._session10_owner is not None:
                return False
            if self.camera is not None:
                if self.camera.isOpened():
                    return True
                self.camera.release()

            self.camera = cv2.VideoCapture(camera_index)

            if not self.camera.isOpened():
                self.camera.release()
                self.camera = None
                return False

            self.camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            self.camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

            return True

    def stop(self):
        with self.lock:
            if self.camera is not None:
                self.camera.release()
                self.camera = None

    def is_running(self):
        with self.lock:
            return (
                self.camera is not None
                and self.camera.isOpened()
            )

    def get_frame(self):
        with self.lock:
            if self.camera is None:
                return None

            success, frame = self.camera.read()

            if not success:
                return None

            return frame

    def generate_frames(self):
        while self.is_running():

            frame = self.get_frame()

            if frame is None:
                time.sleep(0.05)
                continue

            success, buffer = cv2.imencode(".jpg", frame)

            if not success:
                continue

            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n"
                + buffer.tobytes()
                + b"\r\n"
            )

            time.sleep(0.03)


camera_service = CameraService()
