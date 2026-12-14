"""Create a reproducible session-level split from a training export sidecar."""

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.physical_dataset import readiness, split_manifest


def prepare(dataset: Path, training: list[str], evaluation: list[str], output: Path) -> dict:
    sidecar = json.loads(dataset.with_suffix(dataset.suffix + ".json").read_text(encoding="utf-8"))
    if sidecar.get("mode") != "training":
        raise ValueError("Split requires an approved physical training export")
    with dataset.open(newline="", encoding="utf-8") as stream:
        counts = Counter(row["session_id"] for row in csv.DictReader(stream))
    manifest = split_manifest(dict(counts), training, evaluation)
    configurations = [json.dumps(sidecar["sessions"][key].get("sensor_config"), sort_keys=True)
                      for key in training + evaluation]
    mountings = [sidecar["sessions"][key].get("mounting_description") for key in training + evaluation]
    manifest["readiness"] = readiness(dict(counts), training, evaluation,
        bool(mountings and all(mountings) and len(set(mountings)) == 1 and len(set(configurations)) == 1),
        all(sidecar["sessions"][key].get("calibration_status") == "VERIFIED" for key in training + evaluation))
    manifest["dataset"] = str(dataset.resolve())
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--train-session", action="append", required=True)
    parser.add_argument("--evaluation-session", action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.dataset, args.train_session, args.evaluation_session, args.output), sort_keys=True))


if __name__ == "__main__":
    main()
