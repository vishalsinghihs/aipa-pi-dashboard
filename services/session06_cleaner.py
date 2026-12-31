"""Session 06: standard-library SenseFX CSV log cleaner."""
from __future__ import annotations

import csv
import io
import json
import math
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

MAX_FILES = 100
MAX_BYTES = 20 * 1024 * 1024
MAX_ROWS = 100_000
PREVIEW = 100
FORMATS = {
    "standard": "%Y-%m-%d %H:%M:%S",
    "iso": "%Y-%m-%dT%H:%M:%S",
    "day_first": "%d/%m/%Y %H:%M:%S",
    "milliseconds": "%Y-%m-%d %H:%M:%S.%f",
}
CATEGORIES = ("broken_row", "missing_value", "invalid_timestamp",
              "non_numeric", "non_finite", "out_of_range")
CLEAN_FIELDS = ["time", "sensor_name", "value", "source_file", "line_number"]
REJECT_FIELDS = ["source_file", "line_number", "raw_row", "category", "reason"]
ALIASES = {"time": "time", "timestamp": "time", "datetime": "time",
           "sensor_name": "sensor_name", "sensor": "sensor_name",
           "value": "value", "reading": "value"}


class RowError(ValueError):
    def __init__(self, category, reason):
        super().__init__(reason)
        self.category = category


def validate_settings(format_key="standard", ranges=None, expected_interval=None):
    if format_key not in FORMATS:
        raise ValueError("Choose a supported timestamp format.")
    if ranges is None:
        ranges = {}
    if not isinstance(ranges, dict) or len(ranges) > 100:
        raise ValueError("Ranges must be a JSON object with at most 100 sensors.")
    normalized = {}
    for name, bounds in ranges.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Sensor names in ranges must be non-empty.")
        if not isinstance(bounds, (list, tuple)) or len(bounds) != 2:
            raise ValueError(f"Range for {name} must be [minimum, maximum].")
        if any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in bounds):
            raise ValueError(f"Range for {name} must contain numbers.")
        lo, hi = map(float, bounds)
        if not math.isfinite(lo) or not math.isfinite(hi) or lo > hi:
            raise ValueError(f"Invalid range for {name}.")
        normalized[name.strip().casefold()] = (lo, hi)
    if expected_interval not in (None, ""):
        expected_interval = float(expected_interval)
        if not math.isfinite(expected_interval) or expected_interval <= 0:
            raise ValueError("Expected interval must be a positive number.")
    else:
        expected_interval = None
    return normalized, expected_interval


def _header_order(cells):
    names = [ALIASES.get(c.strip().casefold()) for c in cells]
    if len(names) == 3 and set(names) == {"time", "sensor_name", "value"}:
        return tuple(names.index(key) for key in ("time", "sensor_name", "value"))
    return None


def _parse_row(cells, order, fmt, ranges):
    if len(cells) != 3:
        raise RowError("broken_row", f"Expected 3 fields, received {len(cells)}")
    stamp, sensor, raw_value = (cells[i].strip() for i in order)
    if not stamp or not sensor or not raw_value:
        missing = [key for key, v in zip(("time", "sensor_name", "value"),
                                          (stamp, sensor, raw_value)) if not v]
        raise RowError("missing_value", "Missing " + ", ".join(missing))
    try:
        # ESP32 MQTT telemetry commonly appends Z to an ISO UTC timestamp.
        # Keep its clock value while using the cleaner's existing naive datetime output.
        if fmt == FORMATS["iso"] and stamp.endswith("Z"):
            stamp = stamp[:-1]
        when = datetime.strptime(stamp, fmt)
    except ValueError as exc:
        raise RowError("invalid_timestamp", "Timestamp does not match selected format or is invalid") from exc
    try:
        value = float(raw_value)
    except ValueError as exc:
        raise RowError("non_numeric", "Value is not numeric") from exc
    if not math.isfinite(value):
        raise RowError("non_finite", "NaN and infinite values are not valid readings")
    bounds = ranges.get(sensor.casefold())
    if bounds and not bounds[0] <= value <= bounds[1]:
        raise RowError("out_of_range", f"Outside configured range [{bounds[0]:g}, {bounds[1]:g}]")
    return when, sensor, value


def clean_files(files, *, format_key="standard", ranges=None,
                expected_interval=None, source="Uploaded logs (provenance unverified)",
                initial_issues=()):
    """files is an iterable of (display name, CSV bytes); originals are untouched."""
    limits, interval = validate_settings(format_key, ranges, expected_interval)
    fmt = FORMATS[format_key]
    clean, rejected, issues, reports = [], [], list(initial_issues), []
    errors = Counter({key: 0 for key in CATEGORIES})
    unchecked = Counter()
    rows_read = bytes_read = 0
    for index, (name, payload) in enumerate(files, 1):
        if index > MAX_FILES:
            raise ValueError(f"Maximum {MAX_FILES} CSV files per run.")
        bytes_read += len(payload)
        if bytes_read > MAX_BYTES:
            raise ValueError("Combined file size exceeds 20 MiB.")
        # Strip UTF-8 BOM only at the beginning of the file.
        if payload.startswith(b"\xef\xbb\xbf"):
            payload = payload[3:]
        counts = Counter(read=0, kept=0, rejected=0)
        order = (0, 1, 2)
        for line_number, raw_bytes in enumerate(payload.splitlines(), 1):
            raw = raw_bytes.decode("utf-8", errors="replace")
            try:
                try:
                    line = raw_bytes.decode("utf-8")
                except UnicodeDecodeError as exc:
                    raise RowError("broken_row", "Invalid UTF-8 encoding") from exc
                try:
                    cells = next(csv.reader([line], strict=True))
                except (csv.Error, StopIteration) as exc:
                    raise RowError("broken_row", "Malformed CSV quoting or empty row") from exc
                if line_number == 1:
                    header = _header_order(cells)
                    if header is not None:
                        order = header
                        continue
                when, sensor, value = _parse_row(cells, order, fmt, limits)
                clean.append((when, sensor, value, str(name), line_number))
                if sensor.casefold() not in limits:
                    unchecked[sensor] += 1
                counts["kept"] += 1
            except RowError as error:
                rejected.append(dict(source_file=str(name), line_number=line_number,
                                     raw_row=raw, category=error.category, reason=str(error)))
                errors[error.category] += 1
                counts["rejected"] += 1
            rows_read += 1
            counts["read"] += 1
            if rows_read > MAX_ROWS:
                raise ValueError(f"Maximum {MAX_ROWS:,} data rows per run.")
        if not counts["read"]:
            issues.append(f"{name}: empty file or header only; no data rows.")
        reports.append(dict(file=str(name), **counts))

    clean.sort(key=lambda x: x[0])
    gap_count = 0
    gaps = []
    if interval is not None:
        last = {}
        # A gap is indicative only. More than 1.5× expected interval.
        for when, sensor, *_ in clean:
            key = sensor.casefold()
            if key in last:
                seconds = (when - last[key]).total_seconds()
                if seconds > 1.5 * interval:
                    gap_count += 1
                    if len(gaps) < PREVIEW:
                        gaps.append({"sensor_name": sensor, "previous": last[key].isoformat(sep=" "),
                                     "next": when.isoformat(sep=" "), "seconds": seconds})
            last[key] = when

    clean_rows = [dict(time=t.isoformat(sep=" "), sensor_name=s, value=v,
                       source_file=f, line_number=n) for t, s, v, f, n in clean]
    if not reports and not issues:
        issues.append("No CSV files found.")
    summary = {
        "source": source, "files_processed": len(reports), "rows_read": rows_read,
        "kept": len(clean_rows), "rejected": len(rejected),
        "quality_percent": round(100 * len(clean_rows) / rows_read, 2) if rows_read else None,
        "errors": dict(errors), "file_reports": reports, "issues": issues,
        "timestamp_format": fmt, "configured_ranges": ranges or {},
        "range_not_checked": dict(unchecked), "expected_interval_seconds": interval,
        "possible_gap_count": gap_count, "gap_preview": gaps,
        "consistent_counts": rows_read == len(clean_rows) + len(rejected),
        "notes": ["One physical line per record; multiline CSV fields are unsupported.",
                  "One primary rejection category per rejected row.",
                  "Sensor range checks apply only to configured sensors.",
                  "Gaps are indicative; no missing readings are fabricated."],
    }
    return {"summary": summary, "cleaned": clean_rows, "rejected": rejected}


def read_folder(folder):
    """Recursively walk a trusted local folder, collecting per-file I/O failures."""
    folder = Path(folder)
    files, issues = [], []
    if not folder.exists():
        return files, [f"FileNotFoundError: log folder not found: {folder.name}"]
    if not folder.is_dir():
        return files, ["NotADirectoryError: selected path is not a folder."]
    size = 0
    try:
        for path in sorted(folder.rglob("*.csv")):
            if not path.is_file() or path.is_symlink():
                continue
            if len(files) >= MAX_FILES:
                raise ValueError(f"Maximum {MAX_FILES} CSV files per run.")
            try:
                remaining = MAX_BYTES - size
                with path.open("rb") as handle:
                    data = handle.read(remaining + 1)
                size += len(data)
                if size > MAX_BYTES:
                    raise ValueError("Combined file size exceeds 20 MiB.")
                files.append((path.relative_to(folder).as_posix(), data))
            except OSError as error:
                issues.append(f"{path.name}: {type(error).__name__}: unable to read file")
    except OSError as error:
        issues.append(f"Unable to scan folder: {type(error).__name__}")
    return files, issues


def clean_folder(folder, **settings):
    files, issues = read_folder(folder)
    return clean_files(files, initial_issues=issues, **settings)


def _safe_cell(value):
    # Preserve numerical values; neutralize spreadsheet formula prefixes in text.
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def csv_bytes(rows, fields):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=fields)
    writer.writeheader()
    writer.writerows({k: _safe_cell(row.get(k, "")) for k in fields} for row in rows)
    return out.getvalue().encode("utf-8")


def write_outputs(result, folder, test_results=None):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    artifacts = {
        "cleaned_logs.csv": csv_bytes(result["cleaned"], CLEAN_FIELDS),
        "rejected_logs.csv": csv_bytes(result["rejected"], REJECT_FIELDS),
        "summary.json": json.dumps(result["summary"], indent=2, ensure_ascii=False, allow_nan=False).encode("utf-8"),
    }
    if test_results is not None:
        artifacts["exception_tests.json"] = json.dumps(test_results, indent=2).encode()
    for name, data in artifacts.items():
        (folder / name).write_bytes(data)
    with ZipFile(folder / "evidence.zip", "w", ZIP_DEFLATED) as z:
        for name, data in artifacts.items():
            z.writestr(name, data)


def run_exception_tests():
    """Execute the three prescribed cases against the actual cleaner."""
    from tempfile import TemporaryDirectory
    tests = []
    with TemporaryDirectory() as root:
        root = Path(root)
        empty = root / "empty"
        empty.mkdir()
        (empty / "empty.csv").write_bytes(b"")
        broken = root / "broken"
        broken.mkdir()
        (broken / "broken.csv").write_bytes(b"time,sensor_name,value\nnot-a-row\n2026-02-30 10:00:00,Temperature,12\n2026-12-30 10:00:00,Temperature,abc\n")
        for name, folder, expected in [
            ("Empty file", empty, (0, 0, 0)),
            ("Missing folder", root / "missing", (0, 0, 0)),
            ("Every row broken", broken, (3, 0, 3)),
        ]:
            try:
                result = clean_folder(folder, source="Synthetic exception test")
                s = result["summary"]
                actual = (s["rows_read"], s["kept"], s["rejected"])
                passed = actual == expected and s["consistent_counts"]
                if name == "Missing folder":
                    passed = passed and any("FileNotFoundError" in x for x in s["issues"])
                if name == "Empty file":
                    passed = passed and any("empty file" in x for x in s["issues"])
                tests.append({"name": name, "passed": passed, "expected": list(expected),
                              "actual": list(actual), "issues": s["issues"], "errors": s["errors"]})
            except Exception as error:
                tests.append({"name": name, "passed": False, "error": str(error)})
    return tests


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Clean a folder of daily SenseFX logs.")
    parser.add_argument("input_folder")
    parser.add_argument("output_folder")
    parser.add_argument("--format", choices=FORMATS, default="standard")
    parser.add_argument("--ranges", help="JSON file: sensor names mapped to [min,max]")
    parser.add_argument("--interval", type=float, default=None)
    args = parser.parse_args()
    if Path(args.input_folder).resolve() == Path(args.output_folder).resolve() or Path(args.output_folder).resolve().is_relative_to(Path(args.input_folder).resolve()):
        parser.error("Output must be outside the input folder to avoid reprocessing exports.")
    try:
        ranges = json.loads(Path(args.ranges).read_text(encoding="utf-8")) if args.ranges else {}
        result = clean_folder(args.input_folder, format_key=args.format, ranges=ranges,
                              expected_interval=args.interval, source="Local logs (provenance unverified)")
        write_outputs(result, args.output_folder, run_exception_tests())
        print(json.dumps(result["summary"], indent=2))
    except (OSError, ValueError) as error:
        parser.exit(1, f"Cleaner error: {error}\n")
