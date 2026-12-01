"""Validate phase-4 candidate rows before any model sees institutional features."""
import csv
import hashlib
import json
import math
import re
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.dataset_features import FIELDS, PIPELINE_VERSION

NUMERIC = ("active_days_14d", "sessions_14d", "completion_ratio", "assessment_mean",
           "assessment_trend", "late_submissions_30d", "content_engagement", "days_since_last_activity")
LEVELS = ("beginner", "intermediate", "advanced")
MISSING = {"completion_ratio", "assessment_mean", "assessment_trend", "days_since_last_activity"}


def _date(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("Snapshot must include a UTC offset")
    return parsed.astimezone(timezone.utc)


def load_candidate(directory: Path, min_train=50, min_holdout=20):
    directory = Path(directory)
    csv_file = directory / "enrollment_features.csv"
    payload = csv_file.read_bytes()
    metadata = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    digest = hashlib.sha256(payload).hexdigest()
    if (metadata.get("schema") != PIPELINE_VERSION or
            metadata.get("status") != "candidate_not_approved" or
            metadata.get("checksum_sha256") != digest or metadata.get("version") != digest or
            metadata.get("columns") != FIELDS or metadata.get("source") != "institution-database" or
            not metadata.get("approval_reference")):
        raise ValueError("Candidate manifest, status or checksum is invalid")
    try:
        uuid.UUID(metadata["institution_id"])
        as_of = _date(metadata["as_of"])
        history_start = _date(metadata["history_start"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Candidate source boundaries are invalid") from exc
    with csv_file.open(encoding="utf-8", newline="") as source:
        reader = csv.DictReader(source)
        if reader.fieldnames != FIELDS:
            raise ValueError("Feature columns do not match manifest schema")
        records = list(reader)
    partitions = {name: [] for name in ("train", "validation", "test")}
    seen = set()
    for row in records:
        if None in row or any(row[name] is None for name in FIELDS):
            raise ValueError("Malformed CSV row")
        if not all(re.fullmatch(r"[0-9a-f]{32}", row[key]) for key in ("student_key", "course_key")):
            raise ValueError("Expected pseudonymous keys, not raw identifiers")
        snapshot = _date(row["snapshot_at"])
        key = (row["student_key"], row["course_key"], snapshot)
        if key in seen:
            raise ValueError("Duplicate student-course snapshot")
        seen.add(key)
        if row["split"] not in partitions or row["course_level"] not in LEVELS or row["target_completion_30d"] not in ("0", "1"):
            raise ValueError("Invalid split, course level or completion label")
        values = {}
        for name in NUMERIC:
            value = row[name]
            if value == "" and name in MISSING:
                values[name] = None
                continue
            numeric = float(value)
            if not math.isfinite(numeric):
                raise ValueError("Non-finite feature")
            if name in ("completion_ratio", "assessment_mean") and not 0 <= numeric <= 1:
                raise ValueError("Feature outside [0, 1]")
            if name == "assessment_trend" and not -1 <= numeric <= 1:
                raise ValueError("Assessment trend outside [-1, 1]")
            if name == "active_days_14d" and not 0 <= numeric <= 14:
                raise ValueError("Active days outside [0, 14]")
            if name not in ("completion_ratio", "assessment_mean", "assessment_trend") and numeric < 0:
                raise ValueError("Negative feature")
            values[name] = numeric
        partitions[row["split"]].append({"student_key": row["student_key"], "course_key": row["course_key"],
                                         "snapshot": snapshot, "level": row["course_level"],
                                         "features": values, "label": int(row["target_completion_30d"])})
    train, validation, test = (partitions[name] for name in ("train", "validation", "test"))
    if len(train) < min_train or len(validation) < min_holdout or len(test) < min_holdout:
        raise ValueError("Insufficient mature records for the temporal split")
    for name, group in partitions.items():
        if set(item["label"] for item in group) != {0, 1}:
            raise ValueError(f"Both completion classes are required in {name}")
    if (max(r["snapshot"] + timedelta(days=30) for r in train) >= min(r["snapshot"] for r in validation) or
            max(r["snapshot"] + timedelta(days=30) for r in validation) >= min(r["snapshot"] for r in test)):
        raise ValueError("Temporal split leaks future outcomes")
    if min(row["snapshot"] for group in partitions.values() for row in group) < history_start or any(
            row["snapshot"] + timedelta(days=30) > as_of for group in partitions.values() for row in group):
        raise ValueError("Outcome windows are not mature or precede verified history")
    if metadata["quality"]["feature_rows"] != len(records) or any(
            metadata["quality"]["split_counts"][name] != len(partitions[name]) for name in partitions):
        raise ValueError("Manifest quality counts do not match the data")
    if metadata["quality"]["critical_completeness"] < .98:
        raise ValueError("Critical completeness below 98%")
    return partitions, metadata


def encode(partitions):
    """Imputation and scaling fit on training only; return plain JSON metadata."""
    train = partitions["train"]
    medians, means, scales = {}, {}, {}
    dropped = []
    for name in NUMERIC:
        observed = sorted(row["features"][name] for row in train if row["features"][name] is not None)
        if not observed:
            if name not in MISSING:
                raise ValueError(f"Feature {name} has no training observations")
            dropped.append(name)
            continue
        medians[name] = observed[len(observed) // 2]
        populated = [row["features"][name] if row["features"][name] is not None else medians[name]
                     for row in train]
        means[name] = sum(populated) / len(populated)
        scales[name] = max((sum((item - means[name]) ** 2 for item in populated) / len(populated)) ** .5, 1e-6)
    usable = tuple(name for name in NUMERIC if name not in dropped)
    columns = [*usable, *(name + "_missing" for name in usable), *("level_" + level for level in LEVELS)]
    def transform(group):
        return [[*((((row["features"][name] if row["features"][name] is not None else medians[name]) - means[name]) /
                     scales[name]) for name in usable),
                 *(float(row["features"][name] is None) for name in usable),
                 *(float(row["level"] == level) for level in LEVELS)] for row in group]
    arrays = {name: transform(group) for name, group in partitions.items()}
    return arrays, {"schema": PIPELINE_VERSION, "columns": columns, "dropped_all_missing": dropped,
                    "medians": medians,
                    "means": means, "scales": scales, "levels": LEVELS}


def distributions(partitions):
    return {name: {"n": len(group), "completion": dict(Counter(row["label"] for row in group)),
                   "course_levels": dict(Counter(row["level"] for row in group))}
            for name, group in partitions.items()}
