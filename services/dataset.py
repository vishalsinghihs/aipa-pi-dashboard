from pathlib import Path
import re
import cv2
import threading

BASE_DIR = Path(__file__).resolve().parent.parent
DATASETS_DIR = BASE_DIR / "datasets"

DATASETS_DIR.mkdir(exist_ok=True)

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png"}
SAVE_LOCK = threading.Lock()


def clean_name(name):
    name = name.strip().lower()
    name = re.sub(r"\s+", "_", name)

    if not re.fullmatch(r"[a-z0-9_]{1,64}", name):
        raise ValueError(
            "Use only letters, numbers and underscores"
        )

    return name


def create_dataset(name):
    name = clean_name(name)
    path = DATASETS_DIR / name
    path.mkdir(exist_ok=False)
    return name


def list_datasets():
    return sorted(
        folder.name
        for folder in DATASETS_DIR.iterdir()
        if folder.is_dir()
    )


def create_class(dataset_name, class_name):
    dataset_name = clean_name(dataset_name)
    class_name = clean_name(class_name)

    dataset_path = DATASETS_DIR / dataset_name

    if not dataset_path.is_dir():
        raise ValueError("Dataset does not exist")

    class_path = dataset_path / class_name
    class_path.mkdir(exist_ok=False)

    return class_name


def get_classes(dataset_name):
    dataset_name = clean_name(dataset_name)
    dataset_path = DATASETS_DIR / dataset_name

    if not dataset_path.is_dir():
        raise ValueError("Dataset does not exist")

    classes = []

    for folder in sorted(dataset_path.iterdir()):
        if folder.is_dir():

            images = [
                file for file in folder.iterdir()
                if file.is_file()
                and file.suffix.lower() in IMAGE_EXTENSIONS
            ]

            classes.append({
                "name": folder.name,
                "image_count": len(images)
            })

    return classes


def get_class_path(dataset_name, class_name):
    dataset_name = clean_name(dataset_name)
    class_name = clean_name(class_name)

    path = DATASETS_DIR / dataset_name / class_name

    if not path.is_dir():
        raise ValueError("Class does not exist")

    return path


def save_image(dataset_name, class_name, frame):

    dataset_name = clean_name(dataset_name)
    class_name = clean_name(class_name)

    class_path = get_class_path(
        dataset_name,
        class_name
    )

    if frame is None or frame.size == 0:
        raise ValueError("No valid camera frame")

    with SAVE_LOCK:

        pattern = re.compile(
            rf"{re.escape(class_name)}_(\d+)\.jpg",
            re.IGNORECASE
        )

        numbers = []

        for file in class_path.iterdir():
            match = pattern.fullmatch(file.name)

            if match:
                numbers.append(int(match.group(1)))

        next_number = max(numbers, default=0) + 1

        filename = f"{class_name}_{next_number:03d}.jpg"

        image_path = class_path / filename

        success = cv2.imwrite(
            str(image_path),
            frame,
            [cv2.IMWRITE_JPEG_QUALITY, 95]
        )

        if not success:
            raise OSError("Unable to save image")

    return {
        "filename": filename,
        "dataset": dataset_name,
        "class_name": class_name,
        "width": int(frame.shape[1]),
        "height": int(frame.shape[0]),
        "size_bytes": image_path.stat().st_size
    }

