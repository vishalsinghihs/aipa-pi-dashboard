import os
import shutil
import time
import threading

from pathlib import Path

import cv2

from flask import jsonify

from services.camera import camera_service


BASE_DIR = Path(__file__).resolve().parent.parent

MODEL_PATH = Path(
    os.getenv(
        "AIPA_MODEL_PATH",
        str(BASE_DIR / "models" / "yolo11n.pt")
    )
).expanduser().resolve()

_model = None
_model_lock = threading.Lock()


# ==========================================
# IDE VERIFICATION
# ==========================================

def detect_ides():

    local_app_data = os.getenv("LOCALAPPDATA", "")

    candidates = {
        "Visual Studio Code": [
            shutil.which("code"),
            str(
                Path(local_app_data)
                / "Programs"
                / "Microsoft VS Code"
                / "Code.exe"
            ),
            "/usr/bin/code"
        ],
        "Thonny": [
            shutil.which("thonny"),
            "/usr/bin/thonny"
        ],
        "PyCharm": [
            shutil.which("pycharm"),
            shutil.which("pycharm64.exe")
        ],
        "Jupyter": [
            shutil.which("jupyter")
        ]
    }

    results = []

    for name, paths in candidates.items():

        found = next(
            (
                str(path)
                for path in paths
                if path and Path(path).is_file()
            ),
            None
        )

        results.append({
            "name": name,
            "path": found or "-",
            "status": (
                "Detected"
                if found
                else "Not detected"
            )
        })

    return results


# ==========================================
# USB SERIAL PORT DETECTION
# ==========================================

def detect_serial_ports():

    try:

        from serial.tools import list_ports

    except ImportError:

        raise RuntimeError(
            "PySerial is not installed. "
            "Install it using pip install pyserial."
        )

    ports = []

    for port in list_ports.comports():

        ports.append({

            "device": port.device,

            "description": port.description or "-",

            "manufacturer": port.manufacturer or "-",

            "hardware_id": port.hwid or "-"

        })

    return ports


# ==========================================
# LOCAL AI MODEL
# ==========================================

def load_local_model():

    global _model

    if (
        not MODEL_PATH.is_file()
        or MODEL_PATH.suffix.lower() != ".pt"
    ):

        raise FileNotFoundError(
            "Approved local model file not found. "
            "Configure AIPA_MODEL_PATH."
        )

    if _model is None:

        from ultralytics import YOLO

        _model = YOLO(str(MODEL_PATH))

    return _model


# ==========================================
# REGISTER ADDITIONAL SESSION 02 ROUTES
# ==========================================

def register_extra_routes(bp):

    @bp.route("/api/session/2/ide")
    def ide_information():

        return jsonify({
            "success": True,
            "ides": detect_ides()
        })


    @bp.route("/api/session/2/camera-test")
    def camera_test():

        if not camera_service.is_running():

            return jsonify({

                "success": False,

                "message": "Start the camera first"

            }), 409

        frame = camera_service.get_frame()

        if frame is None:

            return jsonify({

                "success": False,

                "message": "Unable to read camera frame"

            }), 503

        height, width = frame.shape[:2]

        return jsonify({

            "success": True,

            "status": "Live frame received",

            "width": width,

            "height": height,

            "opencv_version": cv2.__version__

        })


    @bp.route("/api/session/2/serial")
    def serial_information():

        try:

            return jsonify({

                "success": True,

                "ports": detect_serial_ports()

            })

        except RuntimeError as error:

            return jsonify({

                "success": False,

                "message": str(error)

            }), 400


    @bp.route("/api/session/2/model-status")
    def model_status():

        return jsonify({

            "success": True,

            "available": (
                MODEL_PATH.is_file()
                and MODEL_PATH.suffix.lower() == ".pt"
            ),

            "filename": MODEL_PATH.name,

            "size_mib": (

                round(
                    MODEL_PATH.stat().st_size / (1024 ** 2),
                    2
                )

                if MODEL_PATH.is_file()

                else None

            )

        })


    @bp.route(
        "/api/session/2/model-test",
        methods=["POST"]
    )
    def model_test():

        if not camera_service.is_running():

            return jsonify({

                "success": False,

                "message": "Start the camera first"

            }), 409

        frame = camera_service.get_frame()

        if frame is None:

            return jsonify({

                "success": False,

                "message": "Camera frame unavailable"

            }), 503

        try:

            with _model_lock:

                model = load_local_model()

                start = time.perf_counter()

                result = model.predict(

                    source=frame,

                    imgsz=640,

                    device="cpu",

                    verbose=False

                )[0]

                elapsed = round(

                    (time.perf_counter() - start) * 1000,

                    2

                )

                detections = []

                if result.boxes is not None:

                    for box in result.boxes:

                        class_id = int(box.cls.item())

                        confidence = float(box.conf.item())

                        detections.append({

                            "label": str(
                                result.names[class_id]
                            ),

                            "confidence": round(
                                confidence * 100,
                                2
                            )

                        })

                elif result.probs is not None:

                    class_id = int(result.probs.top1)

                    detections.append({

                        "label": str(
                            result.names[class_id]
                        ),

                        "confidence": round(
                            float(
                                result.probs.top1conf.item()
                            ) * 100,
                            2
                        )

                    })

                import base64

                annotated_frame = result.plot()

                success, buffer = cv2.imencode(
                    ".jpg",
                    annotated_frame
                )

                if not success:

                    raise RuntimeError(
                        "Unable to encode model output"
                    )

                encoded_image = base64.b64encode(
                    buffer.tobytes()
                ).decode("ascii")

                return jsonify({

                    "success": True,

                    "model": MODEL_PATH.name,

                    "inference_ms": elapsed,

                    "detections": detections,

                    "image": encoded_image,

                    "message": "Model inference completed"

                })

        except Exception as error:

            return jsonify({

                "success": False,

                "message": str(error)

            }), 500
