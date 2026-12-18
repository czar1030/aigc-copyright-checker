"""Re-run recognition on the already downloaded second-round 60-image set."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import inspect_image

OUT = ROOT / "data" / "validation_web_60_new"
report_path = OUT / "report.json"
report = json.loads(report_path.read_text(encoding="utf-8"))
for row in report["rows"]:
    path = OUT / row["file"]
    if row["group"] == "隐式元数据标识":
        path = OUT / "metadata_written" / row["file"]
    result = inspect_image(path.read_bytes(), path.name)
    row["predicted_visible"] = result["level"] == "confirmed"
    row["predicted_implicit"] = bool(result["metadata_hits"])
    row["status"] = result["status"]
    row["marker_hits"] = result["marker_hits"]
    row["metadata_hits"] = result["metadata_hits"]

report["visible_marker_correct"] = sum(row["expected_visible"] == row["predicted_visible"] for row in report["rows"])
report["visible_marker_accuracy"] = round(report["visible_marker_correct"] / report["total"], 3)
report["implicit_metadata_correct"] = sum(row["expected_implicit"] == row["predicted_implicit"] for row in report["rows"])
report["implicit_metadata_accuracy"] = round(report["implicit_metadata_correct"] / report["total"], 3)
report["passed"] = (
    report["visible_marker_correct"] >= 54
    and report["implicit_metadata_correct"] == 60
    and report["metadata_readback"] == 20
    and report["csv_exported"]
)
report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({key: report[key] for key in ("visible_marker_correct", "visible_marker_accuracy", "implicit_metadata_correct", "metadata_readback", "registered", "csv_exported", "passed")}, ensure_ascii=False))
if not report["passed"]:
    raise SystemExit(1)
