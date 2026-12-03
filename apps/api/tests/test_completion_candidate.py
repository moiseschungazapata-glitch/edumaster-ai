import csv
import hashlib
import io
import json

import pytest

from app.dataset_features import FIELDS, PIPELINE_VERSION
from app.ml.completion_data import encode, load_candidate


def candidate(tmp_path):
    groups = (("train", "2025-01-15T00:00:00+00:00", 60),
              ("validation", "2025-04-15T00:00:00+00:00", 20),
              ("test", "2025-07-15T00:00:00+00:00", 20))
    rows = []
    for split, date, count in groups:
        for index in range(count):
            rows.append({"student_key": f"{len(rows) + 1:032x}", "course_key": "a" * 32,
                         "snapshot_at": date, "split": split, "active_days_14d": index % 10,
                         "sessions_14d": 1, "completion_ratio": "", "assessment_mean": "",
                         "assessment_trend": "", "late_submissions_30d": 0,
                         "content_engagement": index % 8, "days_since_last_activity": "",
                         "course_level": "beginner", "target_completion_30d": index % 2})
    # Supply at least one observed value per column for train-only imputation.
    rows[0].update(completion_ratio=0.2, assessment_mean=0.4,
                   assessment_trend=0.1, days_since_last_activity=2)
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    payload = output.getvalue().encode()
    digest = hashlib.sha256(payload).hexdigest()
    (tmp_path / "enrollment_features.csv").write_bytes(payload)
    (tmp_path / "manifest.json").write_text(json.dumps({"schema": PIPELINE_VERSION,
        "status": "candidate_not_approved", "source": "institution-database",
        "institution_id": "00000000-0000-0000-0000-000000000001",
        "history_start": "2025-01-01T00:00:00+00:00", "as_of": "2025-09-01T00:00:00+00:00",
        "checksum_sha256": digest, "version": digest,
        "columns": FIELDS, "approval_reference": "DATA-1",
        "quality": {"feature_rows": 100, "critical_completeness": 1.0,
                    "split_counts": {"train": 60, "validation": 20, "test": 20}}}), encoding="utf-8")
    return rows


def test_candidate_contract_and_train_only_preprocessing(tmp_path):
    candidate(tmp_path)
    groups, manifest = load_candidate(tmp_path)
    arrays, preprocessing = encode(groups)
    assert manifest["status"] == "candidate_not_approved"
    assert len(arrays["test"]) == 20
    assert preprocessing["medians"]["completion_ratio"] == 0.2
    assert arrays["validation"][0][preprocessing["columns"].index("completion_ratio_missing")] == 1.0
    file = tmp_path / "enrollment_features.csv"
    file.write_bytes(file.read_bytes().replace(b"beginner", b"advanced", 1))
    with pytest.raises(ValueError, match="checksum"):
        load_candidate(tmp_path)


def test_candidate_rejects_overlap_and_small_test(tmp_path):
    rows = candidate(tmp_path)
    rows[60]["snapshot_at"] = "2025-02-01T00:00:00+00:00"
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    payload = output.getvalue().encode()
    (tmp_path / "enrollment_features.csv").write_bytes(payload)
    metadata = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    metadata["version"] = metadata["checksum_sha256"] = hashlib.sha256(payload).hexdigest()
    (tmp_path / "manifest.json").write_text(json.dumps(metadata), encoding="utf-8")
    with pytest.raises(ValueError, match="leaks future outcomes"):
        load_candidate(tmp_path)
