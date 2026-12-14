"""Read-only physical dataset readiness report for a SQLite database."""

import argparse
import json
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.schemas.processing import FeatureWindow
from app.services.physical_dataset import readiness, window_rejection


def report(path: Path, training: list[str] | None = None, evaluation: list[str] | None = None) -> dict:
    training, evaluation = training or [], evaluation or []
    eligible = {}
    rejected = Counter()
    total = 0
    with closing(sqlite3.connect(f"{path.resolve(strict=True).as_uri()}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"physical_session_metadata", "physical_state_annotations"}.issubset(tables):
            raise ValueError("Schema 1 database: open a backup or the original with the current backend to migrate")
        sessions = list(db.execute("SELECT session_id, machine_id FROM monitoring_sessions WHERE source='LIVE_HARDWARE'"))
        configurations, mountings, calibrations = [], [], []
        for parent in sessions:
            sid = parent["session_id"]
            row = db.execute("SELECT * FROM physical_session_metadata WHERE session_id=?", (sid,)).fetchone()
            metadata = dict(row) if row else None
            annotations = [dict(item) for item in db.execute(
                "SELECT state, effective_ts_ms, annotated_at_utc FROM physical_state_annotations WHERE session_id=?",
                (sid,))]
            eligible[sid] = 0
            for stored in db.execute("SELECT payload FROM feature_windows WHERE session_id=?", (sid,)):
                total += 1
                try:
                    window = FeatureWindow.model_validate(json.loads(stored["payload"]))
                    reason = window_rejection(window, sid, parent["machine_id"], annotations, metadata, True)
                except (ValueError, TypeError):
                    reason = "invalid_payload"
                if reason:
                    rejected[reason] += 1
                else:
                    eligible[sid] += 1
            if sid in training + evaluation:
                configurations.append(metadata["sensor_config"] if metadata else None)
                mountings.append(metadata["mounting_description"] if metadata else None)
                calibrations.append(metadata["calibration_status"] if metadata else None)
    consistent = bool(mountings and all(mountings) and len(set(mountings)) == 1 and
                      all(configurations) and len(set(configurations)) == 1)
    result = readiness(eligible, training, evaluation, consistent, bool(calibrations and all(
        value == "VERIFIED" for value in calibrations)))
    return {"source": "LIVE_HARDWARE", "total_sessions": len(eligible),
            "eligible_sessions": sum(count > 0 for count in eligible.values()),
            "total_feature_windows": total, "eligible_feature_windows": sum(eligible.values()),
            "eligible_by_session": eligible, "rejected_by_reason": dict(sorted(rejected.items())), **result}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--train-session", action="append", default=[])
    parser.add_argument("--evaluation-session", action="append", default=[])
    args = parser.parse_args()
    print(json.dumps(report(args.database, args.train_session, args.evaluation_session), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
