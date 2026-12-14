"""Read-only nine-feature physical vibration assessment; does not train a model."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.machine_learning.physical_vibration import load_physical_vibration_dataset


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--train-session", action="append", required=True)
    parser.add_argument("--evaluation-session", required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    dataset = load_physical_vibration_dataset(args.database, args.train_session, args.evaluation_session)
    report = {**dataset.report, "training_status": "BLOCKED_HARDWARE_COMPATIBILITY",
        "training_blockers": ["Motor was handheld, not securely mounted",
                              "Motor rated current, switch/driver rating and measured supply voltage are unverified"],
        "model_artifact": None, "normal_predictions": None, "anomaly_predictions": None,
        "evaluation_score_statistics": None,
        "evaluation_limit": "Normal-only held-out data cannot establish fault-detection accuracy"}
    serialized = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output:
        if args.output.exists():
            raise FileExistsError(args.output)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized, encoding="utf-8")
    print(serialized, end="")


if __name__ == "__main__":
    main()
