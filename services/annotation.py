from pathlib import Path
import math
import threading

from services.dataset import (
    get_class_path,
    get_classes
)

LOCK = threading.Lock()


def get_image_path(dataset, class_name, filename):

    if Path(filename).name != filename:
        raise ValueError("Invalid filename")

    if Path(filename).suffix.lower() != ".jpg":
        raise ValueError("Invalid image format")

    folder = get_class_path(dataset, class_name)
    path = folder / filename

    if not path.is_file():
        raise ValueError("Image not found")

    return path


def list_images(dataset):

    images = []

    for item in get_classes(dataset):

        class_name = item["name"]

        folder = get_class_path(
            dataset,
            class_name
        )

        for path in sorted(folder.glob("*.jpg")):

            label_path = path.with_suffix(".txt")

            images.append({
                "filename": path.name,
                "class_name": class_name,
                "annotated": label_path.is_file()
            })

    return images


def get_class_id(dataset, class_name):

    folder = get_class_path(dataset, class_name)

    classes_file = folder.parent / "classes.txt"

    classes = []

    if classes_file.exists():

        classes = [
            line.strip()
            for line in classes_file.read_text(
                encoding="utf-8"
            ).splitlines()
            if line.strip()
        ]

    for item in get_classes(dataset):

        name = item["name"]

        if name not in classes:
            classes.append(name)

    classes_file.write_text(
        "\n".join(classes) + "\n",
        encoding="utf-8"
    )

    return classes.index(folder.name)


def save_annotation(
    dataset,
    class_name,
    filename,
    box
):

    path = get_image_path(
        dataset,
        class_name,
        filename
    )

    if not isinstance(box, dict):
        raise ValueError("Draw a bounding box first")

    x = float(box["x"])
    y = float(box["y"])
    w = float(box["w"])
    h = float(box["h"])

    if not all(
        math.isfinite(v) for v in [x, y, w, h]
    ):
        raise ValueError("Invalid bounding box")

    if (
        x < 0 or y < 0
        or w <= 0 or h <= 0
        or x + w > 1.000001
        or y + h > 1.000001
    ):
        raise ValueError("Invalid bounding box")

    with LOCK:

        class_id = get_class_id(
            dataset,
            class_name
        )

        center_x = x + w / 2
        center_y = y + h / 2

        label = (
            f"{class_id} "
            f"{center_x:.6f} "
            f"{center_y:.6f} "
            f"{w:.6f} "
            f"{h:.6f}"
        )

        label_path = path.with_suffix(".txt")

        temp_path = label_path.with_suffix(".tmp")

        temp_path.write_text(
            label + "\n",
            encoding="utf-8"
        )

        temp_path.replace(label_path)

    return {
        "label_file": label_path.name,
        "label": label,
        "class_id": class_id
    }


def load_annotation(dataset, class_name, filename):

    path = get_image_path(
        dataset,
        class_name,
        filename
    )

    label_path = path.with_suffix(".txt")

    if not label_path.exists():
        return None

    values = label_path.read_text(
        encoding="utf-8"
    ).strip().split()

    if len(values) != 5:
        raise ValueError("Invalid saved annotation")

    class_id, cx, cy, w, h = map(float, values)

    if not all(
        math.isfinite(v) for v in [cx, cy, w, h]
    ):
        raise ValueError("Invalid saved annotation")

    return {
        "x": max(0, cx - w / 2),
        "y": max(0, cy - h / 2),
        "w": w,
        "h": h
    }