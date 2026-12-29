from pathlib import Path
import hashlib
import math
import re
import uuid
import cv2

from flask import Blueprint, jsonify, request, url_for

from services.dataset import (
    get_classes,
    get_class_path,
    SAVE_LOCK
)

from services.annotation import (
    get_image_path,
    get_class_id,
    list_images,
    LOCK
)


review_bp = Blueprint("review", __name__)

BASE_DIR = Path(__file__).resolve().parent.parent

REVIEW_DIR = BASE_DIR / ".review_state"
TRASH_DIR = BASE_DIR / "review_trash"

REVIEW_DIR.mkdir(exist_ok=True)
TRASH_DIR.mkdir(exist_ok=True)

BLUR_THRESHOLD = 100.0


# CHECK BLUR

def check_blur(image_path):

    image = cv2.imread(str(image_path))

    if image is None:

        return {
            "quality": "Unreadable",
            "blur_score": None
        }

    gray = cv2.cvtColor(
        image,
        cv2.COLOR_BGR2GRAY
    )

    score = float(
        cv2.Laplacian(gray, cv2.CV_64F).var()
    )

    quality = (
        "Potentially Blurred"
        if score < BLUR_THRESHOLD
        else "Sharp"
    )

    return {
        "quality": quality,
        "blur_score": round(score, 2)
    }


# READ YOLO ANNOTATION

def read_label(label_path):

    values = label_path.read_text(
        encoding="utf-8"
    ).strip().split()

    if len(values) != 5:
        raise ValueError("Invalid annotation format")

    class_id = int(values[0])

    cx, cy, w, h = map(float, values[1:])

    if not all(
        math.isfinite(v)
        for v in [cx, cy, w, h]
    ):
        raise ValueError("Invalid coordinates")

    if (
        class_id < 0
        or w <= 0
        or h <= 0
        or cx - w / 2 < -0.000002
        or cy - h / 2 < -0.000002
        or cx + w / 2 > 1.000002
        or cy + h / 2 > 1.000002
    ):
        raise ValueError("Invalid bounding box")

    return class_id, cx, cy, w, h


# CHECK ANNOTATION

def check_annotation(image_path):

    label_path = image_path.with_suffix(".txt")

    if not label_path.exists():
        return "Missing Annotation"

    try:

        class_id, cx, cy, w, h = read_label(
            label_path
        )

        classes_file = (
            image_path.parent.parent / "classes.txt"
        )

        if not classes_file.exists():
            return "Invalid Annotation"

        classes = classes_file.read_text(
            encoding="utf-8"
        ).splitlines()

        if class_id >= len(classes):
            return "Invalid Annotation"

        if classes[class_id] != image_path.parent.name:
            return "Incorrect Class Label"

        return "Annotated"

    except (ValueError, OSError):
        return "Invalid Annotation"


# REVIEW STATE

def review_state_path(image_path):

    relative = image_path.relative_to(BASE_DIR)

    key = hashlib.sha256(
        str(relative).encode("utf-8")
    ).hexdigest()

    return REVIEW_DIR / f"{key}.txt"


def image_fingerprint(image_path):

    digest = hashlib.sha256()

    digest.update(image_path.read_bytes())

    label_path = image_path.with_suffix(".txt")

    if label_path.exists():
        digest.update(label_path.read_bytes())

    return digest.hexdigest()


def is_reviewed(image_path):

    state = review_state_path(image_path)

    if not state.exists():
        return False

    return (
        state.read_text(encoding="utf-8")
        == image_fingerprint(image_path)
    )


# MARK REVIEWED

def mark_reviewed(image_path):

    if check_annotation(image_path) != "Annotated":

        raise ValueError(
            "Complete or correct the annotation first"
        )

    if check_blur(image_path)["quality"] == "Unreadable":

        raise ValueError(
            "Unreadable images cannot be approved"
        )

    review_state_path(image_path).write_text(
        image_fingerprint(image_path),
        encoding="utf-8"
    )


# CORRECT CLASS

def correct_class(
    dataset,
    old_class,
    filename,
    new_class
):

    source = get_image_path(
        dataset,
        old_class,
        filename
    )

    target_folder = get_class_path(
        dataset,
        new_class
    )

    new_class = target_folder.name

    if source.parent == target_folder:

        raise ValueError(
            "Image already belongs to this class"
        )

    with SAVE_LOCK, LOCK:

        numbers = []

        pattern = re.compile(
            rf"{re.escape(new_class)}_(\d+)\.(jpg|txt)",
            re.IGNORECASE
        )

        for file in target_folder.iterdir():

            match = pattern.fullmatch(file.name)

            if match:
                numbers.append(int(match.group(1)))

        number = max(numbers, default=0) + 1

        new_filename = (
            f"{new_class}_{number:03d}.jpg"
        )

        target = target_folder / new_filename

        old_label = source.with_suffix(".txt")
        new_label = target.with_suffix(".txt")

        annotation = None

        if old_label.exists():

            _, cx, cy, w, h = read_label(old_label)

            class_id = get_class_id(
                dataset,
                new_class
            )

            annotation = (
                f"{class_id} "
                f"{cx:.6f} "
                f"{cy:.6f} "
                f"{w:.6f} "
                f"{h:.6f}\n"
            )

        source.rename(target)

        try:

            if annotation is not None:

                new_label.write_text(
                    annotation,
                    encoding="utf-8"
                )

                old_label.unlink()

        except Exception:

            if new_label.exists():
                new_label.unlink()

            target.rename(source)

            raise

    return new_filename


# REMOVE UNWANTED IMAGE

def remove_image(image_path):

    folder = (
        TRASH_DIR
        / uuid.uuid4().hex
        / image_path.parent.parent.name
        / image_path.parent.name
    )

    folder.mkdir(
        parents=True,
        exist_ok=False
    )

    label_path = image_path.with_suffix(".txt")

    target = folder / image_path.name

    image_path.rename(target)

    try:

        if label_path.exists():

            label_path.rename(
                folder / label_path.name
            )

    except Exception:

        target.rename(image_path)

        raise

    return image_path.name


# QUALITY REVIEW DATA

def get_review_data(dataset):

    images = []

    for item in list_images(dataset):

        class_name = item["class_name"]
        filename = item["filename"]

        path = get_image_path(
            dataset,
            class_name,
            filename
        )

        quality = check_blur(path)

        annotation = check_annotation(path)

        reviewed = (
            is_reviewed(path)
            and annotation == "Annotated"
            and quality["quality"] != "Unreadable"
        )

        images.append({

            "filename": filename,

            "class_name": class_name,

            "quality": quality["quality"],

            "blur_score": quality["blur_score"],

            "annotation": annotation,

            "reviewed": reviewed,

            "image_url": url_for(
                "dataset_image",
                dataset_name=dataset,
                class_name=class_name,
                filename=filename
            )
        })

    return images


# GET REVIEW DATA API

@review_bp.route(
    "/api/review/<dataset>",
    methods=["GET"]
)
def review_data(dataset):

    try:

        images = get_review_data(dataset)

        classes = [
            item["name"]
            for item in get_classes(dataset)
        ]

        return jsonify({

            "success": True,

            "images": images,

            "classes": classes,

            "blur_threshold": BLUR_THRESHOLD
        })

    except (ValueError, OSError, cv2.error) as error:

        return jsonify({
            "success": False,
            "message": str(error)
        }), 400


# REVIEW ACTION API

@review_bp.route(
    "/api/review/action",
    methods=["POST"]
)
def review_action():

    try:

        data = request.get_json(silent=True)

        if not isinstance(data, dict):
            raise ValueError("Invalid request")

        dataset = data["dataset"]
        class_name = data["class_name"]
        filename = data["filename"]
        action = data["action"]

        path = get_image_path(
            dataset,
            class_name,
            filename
        )

        if action == "review":

            with LOCK:
                mark_reviewed(path)

            message = "Image marked as reviewed"

        elif action == "correct":

            new_filename = correct_class(
                dataset,
                class_name,
                filename,
                data["new_class"]
            )

            message = (
                f"Class corrected: {new_filename}"
            )

        elif action == "delete":

            with SAVE_LOCK, LOCK:
                remove_image(path)

            message = (
                f"{filename} removed from dataset"
            )

        else:

            raise ValueError("Unknown action")

        return jsonify({
            "success": True,
            "message": message
        })

    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        OSError,
        cv2.error
    ) as error:

        return jsonify({
            "success": False,
            "message": str(error)
        }), 400
