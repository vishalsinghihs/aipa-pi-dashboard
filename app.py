from flask import (
    Flask,
    render_template,
    jsonify,
    request,
    Response,
    send_from_directory,
    url_for
)

from services.camera import camera_service

from services.validation import review_bp

from services.exporter import export_bp
from services.workstation import workstation_bp
from services.session03 import spreadsheet_bp
from services.session06 import session06_bp
from services.session13 import session13_bp
from services.session14 import session14_bp
from services.session15 import session15_bp
from services.session10 import session10_bp
from services.session07 import session07_bp
from services.session08 import session08_bp
from services.session09 import session09_bp

from services.dataset import (
    create_dataset,
    list_datasets,
    create_class,
    get_classes,
    get_class_path,
    save_image
)

from services.annotation import (
    list_images,
    save_annotation,
    load_annotation
)

from pathlib import Path
import atexit
import os
import cv2


app = Flask(__name__)
app.config["TEMPLATES_AUTO_RELOAD"] = True
# Bound multipart uploads used by Session 06 log cleaning.
app.config["MAX_CONTENT_LENGTH"] = 21 * 1024 * 1024
from dashboard_routes import dashboard_bp
app.register_blueprint(dashboard_bp)
app.register_blueprint(review_bp)
app.register_blueprint(export_bp)
app.register_blueprint(workstation_bp)
app.register_blueprint(spreadsheet_bp)
app.register_blueprint(session06_bp)
app.register_blueprint(session13_bp)
app.register_blueprint(session14_bp)
app.register_blueprint(session15_bp)
app.register_blueprint(session10_bp)
app.register_blueprint(session07_bp)
app.register_blueprint(session08_bp)
app.register_blueprint(session09_bp)


BASE_DIR = Path(__file__).resolve().parent

(BASE_DIR / "datasets").mkdir(exist_ok=True)
(BASE_DIR / "exports").mkdir(exist_ok=True)

CAMERA_INDEX = int(os.getenv("CAMERA_INDEX", "0"))
PORT = int(os.getenv("PORT", "8101"))


def error_response(message, status=400):

    return jsonify({
        "success": False,
        "message": message
    }), status


def request_data():

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        raise ValueError("Invalid request")

    return data


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/session/1")
def session01():
    return render_template("session01.html")


# CAMERA

@app.route("/api/camera/start", methods=["POST"])
def start_camera():

    if not camera_service.start(CAMERA_INDEX):

        return error_response(
            "Unable to open camera", 503
        )

    return jsonify({
        "success": True,
        "message": "Camera started"
    })


@app.route("/api/camera/stop", methods=["POST"])
def stop_camera():

    camera_service.stop()

    return jsonify({
        "success": True,
        "message": "Camera stopped"
    })


@app.route("/api/camera/status")
def camera_status():

    return jsonify({
        "success": True,
        "running": camera_service.is_running()
    })


@app.route("/video_feed")
def video_feed():

    if not camera_service.is_running():
        return "Camera is stopped", 503

    return Response(
        camera_service.generate_frames(),
        mimetype="multipart/x-mixed-replace; boundary=frame"
    )


# DATASETS

@app.route("/api/datasets", methods=["GET"])
def datasets_list():

    return jsonify({
        "success": True,
        "datasets": list_datasets()
    })


@app.route("/api/datasets", methods=["POST"])
def add_dataset():

    try:

        data = request_data()

        name = create_dataset(
            data.get("name", "")
        )

        return jsonify({
            "success": True,
            "name": name,
            "message": f"Dataset '{name}' created"
        }), 201

    except FileExistsError:

        return error_response(
            "Dataset already exists", 409
        )

    except (ValueError, TypeError, AttributeError) as error:

        return error_response(str(error))

    except OSError:

        return error_response(
            "Unable to create dataset", 500
        )


# CLASSES

@app.route("/api/datasets/<dataset_name>/classes")
def classes_list(dataset_name):

    try:

        return jsonify({
            "success": True,
            "classes": get_classes(dataset_name)
        })

    except ValueError as error:

        return error_response(str(error))


@app.route(
    "/api/datasets/<dataset_name>/classes",
    methods=["POST"]
)
def add_class(dataset_name):

    try:

        data = request_data()

        name = create_class(
            dataset_name,
            data.get("name", "")
        )

        return jsonify({
            "success": True,
            "name": name,
            "message": f"Class '{name}' added"
        }), 201

    except FileExistsError:

        return error_response(
            "Class already exists", 409
        )

    except (ValueError, TypeError, AttributeError) as error:

        return error_response(str(error))

    except OSError:

        return error_response(
            "Unable to create class", 500
        )


# CAPTURE IMAGE

@app.route("/api/capture", methods=["POST"])
def capture_image():

    try:

        data = request_data()

        dataset_name = data.get("dataset", "")
        class_name = data.get("class_name", "")

        if not dataset_name or not class_name:

            return error_response(
                "Select dataset and class"
            )

        get_class_path(
            dataset_name,
            class_name
        )

        if not camera_service.is_running():

            return error_response(
                "Start the camera first", 409
            )

        frame = camera_service.get_frame()

        if frame is None:

            return error_response(
                "Unable to capture live frame", 503
            )

        image = save_image(
            dataset_name,
            class_name,
            frame
        )

        image["image_url"] = url_for(
            "dataset_image",
            dataset_name=image["dataset"],
            class_name=image["class_name"],
            filename=image["filename"]
        )

        return jsonify({
            "success": True,
            "message": f"Image saved: {image['filename']}",
            "image": image
        }), 201

    except (ValueError, TypeError, AttributeError) as error:

        return error_response(str(error))

    except (OSError, cv2.error):

        return error_response(
            "Unable to save image", 500
        )


# DISPLAY IMAGE

@app.route(
    "/dataset-image/<dataset_name>/<class_name>/<filename>"
)
def dataset_image(dataset_name, class_name, filename):

    try:

        path = get_class_path(
            dataset_name,
            class_name
        )

        if Path(filename).suffix.lower() not in {
            ".jpg", ".jpeg", ".png"
        }:

            return error_response(
                "Invalid image", 404
            )

        return send_from_directory(
            str(path),
            filename
        )

    except ValueError as error:

        return error_response(str(error), 404)


# IMAGE GALLERY

@app.route("/api/datasets/<dataset_name>/images")
def dataset_images(dataset_name):

    try:

        images = list_images(dataset_name)

        for image in images:

            image["image_url"] = url_for(
                "dataset_image",
                dataset_name=dataset_name,
                class_name=image["class_name"],
                filename=image["filename"]
            )

        return jsonify({
            "success": True,
            "images": images
        })

    except ValueError as error:

        return error_response(str(error))

    except OSError:

        return error_response(
            "Unable to read images", 500
        )


# LOAD ANNOTATION

@app.route(
    "/api/annotation/<dataset>/<class_name>/<filename>",
    methods=["GET"]
)
def get_annotation(dataset, class_name, filename):

    try:

        box = load_annotation(
            dataset,
            class_name,
            filename
        )

        return jsonify({
            "success": True,
            "box": box
        })

    except ValueError as error:

        return error_response(str(error))

    except OSError:

        return error_response(
            "Unable to read annotation", 500
        )


# SAVE ANNOTATION

@app.route("/api/annotation", methods=["POST"])
def add_annotation():

    try:

        data = request_data()

        result = save_annotation(
            data["dataset"],
            data["class_name"],
            data["filename"],
            data["box"]
        )

        return jsonify({
            "success": True,
            "message": "Annotation saved successfully",
            "annotation": result
        })

    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError
    ) as error:

        return error_response(str(error))

    except OSError:

        return error_response(
            "Unable to save annotation", 500
        )


atexit.register(camera_service.stop)


if __name__ == "__main__":

    print("=" * 50)
    print("AIPA - Session 01")
    print("Dataset Creation Studio")
    print(f"URL: http://127.0.0.1:{PORT}")
    print("=" * 50)

    app.run(
        host="127.0.0.1",
        port=PORT,
        debug=False,
        threaded=True
    )
