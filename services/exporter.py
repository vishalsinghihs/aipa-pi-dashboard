from pathlib import Path
from datetime import datetime
from zipfile import ZipFile, ZIP_DEFLATED
import uuid

from flask import (
    Blueprint,
    jsonify,
    request,
    send_from_directory,
    url_for
)

from services.dataset import (
    clean_name,
    get_classes,
    SAVE_LOCK
)

from services.annotation import (
    get_image_path,
    LOCK
)

from services.validation import get_review_data


export_bp = Blueprint("export", __name__)

BASE_DIR = Path(__file__).resolve().parent.parent

DATASETS_DIR = BASE_DIR / "datasets"
EXPORTS_DIR = BASE_DIR / "exports"

EXPORTS_DIR.mkdir(exist_ok=True)


# FORMAT FILE SIZE

def format_size(size):

    size = float(size)

    for unit in ["B", "KB", "MB", "GB"]:

        if size < 1024 or unit == "GB":
            return f"{size:.2f} {unit}"

        size /= 1024


# COLLECT DATASET FILES

def collect_files(dataset, images):

    dataset_path = DATASETS_DIR / dataset

    files = []

    classes_file = dataset_path / "classes.txt"

    if classes_file.is_file():
        files.append(classes_file)

    for item in images:

        path = get_image_path(
            dataset,
            item["class_name"],
            item["filename"]
        )

        files.append(path)

        annotation = path.with_suffix(".txt")

        if annotation.is_file():
            files.append(annotation)

    return files


# DATASET SUMMARY

def dataset_summary(dataset):

    dataset = clean_name(dataset)

    classes = get_classes(dataset)

    images = get_review_data(dataset)

    files = collect_files(dataset, images)

    total_images = len(images)

    annotated = sum(
        item["annotation"] == "Annotated"
        for item in images
    )

    reviewed = sum(
        item["reviewed"]
        for item in images
    )

    quality_warnings = sum(
        item["quality"] != "Sharp"
        for item in images
    )

    size_bytes = sum(
        file.stat().st_size
        for file in files
    )

    class_summary = []

    for item in classes:

        count = sum(
            image["class_name"] == item["name"]
            for image in images
        )

        class_summary.append({

            "name": item["name"],

            "image_count": count

        })

    meets_target = (
        2 <= len(classes) <= 3
        and all(
            20 <= item["image_count"] <= 30
            for item in class_summary
        )
    )

    ready = (
        total_images > 0
        and annotated == total_images
        and reviewed == total_images
        and meets_target
    )

    return {

        "dataset": dataset,

        "total_classes": len(classes),

        "total_images": total_images,

        "annotated": annotated,

        "reviewed": reviewed,

        "quality_warnings": quality_warnings,

        "total_files": len(files),

        "size_bytes": size_bytes,

        "dataset_size": format_size(size_bytes),

        "annotation_percent": round(
            annotated / total_images * 100, 2
        ) if total_images else 0,

        "review_percent": round(
            reviewed / total_images * 100, 2
        ) if total_images else 0,

        "classes": class_summary,

        "meets_target": meets_target,

        "ready": ready

    }


# GET SUMMARY API

@export_bp.route(
    "/api/export/<dataset>/summary",
    methods=["GET"]
)
def export_summary(dataset):

    try:

        with SAVE_LOCK, LOCK:

            summary = dataset_summary(dataset)

        return jsonify({

            "success": True,

            "summary": summary

        })

    except (ValueError, OSError) as error:

        return jsonify({

            "success": False,

            "message": str(error)

        }), 400


# CREATE ZIP

@export_bp.route(
    "/api/export/create",
    methods=["POST"]
)
def create_export():

    archive_path = None

    try:

        data = request.get_json(silent=True)

        if not isinstance(data, dict):
            raise ValueError("Invalid request")

        dataset = clean_name(
            data["dataset"]
        )

        mode = data.get("mode", "draft")

        if mode not in ["draft", "final"]:
            raise ValueError("Invalid export mode")

        with SAVE_LOCK, LOCK:

            summary = dataset_summary(dataset)

            if summary["total_images"] == 0:

                raise ValueError(
                    "Dataset contains no images"
                )

            if mode == "final" and not summary["ready"]:

                raise ValueError(
                    "Complete annotations, reviews and "
                    "20-30 images per class before final export"
                )

            timestamp = datetime.now().strftime(
                "%Y%m%d_%H%M%S"
            )

            unique_id = uuid.uuid4().hex[:6]

            filename = (
                f"{dataset}_{mode}_"
                f"{timestamp}_{unique_id}.zip"
            )

            archive_path = EXPORTS_DIR / filename

            dataset_path = DATASETS_DIR / dataset

            images = get_review_data(dataset)

            files = collect_files(dataset, images)

            with ZipFile(
                archive_path,
                mode="x",
                compression=ZIP_DEFLATED
            ) as archive:

                for item in summary["classes"]:

                    archive.writestr(
                        f"{dataset}/{item['name']}/",
                        ""
                    )

                for file in files:

                    relative = file.relative_to(
                        dataset_path
                    )

                    archive.write(

                        file,

                        arcname=(
                            Path(dataset) / relative
                        ).as_posix()

                    )

            with ZipFile(archive_path, "r") as archive:

                if archive.testzip() is not None:

                    raise ValueError(
                        "ZIP verification failed"
                    )

                archive_file_count = sum(

                    not item.is_dir()

                    for item in archive.infolist()

                )

            zip_size = archive_path.stat().st_size

        return jsonify({

            "success": True,

            "message": "Dataset ZIP created successfully",

            "filename": filename,

            "mode": mode,

            "zip_size": format_size(zip_size),

            "archive_file_count": archive_file_count,

            "dataset_size": summary["dataset_size"],

            "download_url": url_for(
                "export.download_archive",
                filename=filename
            )

        })

    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        OSError
    ) as error:

        if archive_path is not None:

            archive_path.unlink(missing_ok=True)

        return jsonify({

            "success": False,

            "message": str(error)

        }), 400


# DOWNLOAD ZIP

@export_bp.route(
    "/api/export/download/<filename>"
)
def download_archive(filename):

    if Path(filename).suffix.lower() != ".zip":

        return jsonify({

            "success": False,

            "message": "Invalid archive"

        }), 400

    return send_from_directory(

        str(EXPORTS_DIR),

        filename,

        as_attachment=True

    )
