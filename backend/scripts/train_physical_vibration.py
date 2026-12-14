"""Train the offline experimental physical-vibration model from saved sessions."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.machine_learning.physical_vibration import load_physical_vibration_dataset
from app.machine_learning.physical_vibration_trainer import train_experimental_model


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--train-session", action="append", required=True)
    parser.add_argument("--evaluation-session", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    dataset = load_physical_vibration_dataset(args.database, args.train_session, args.evaluation_session)
    metadata = train_experimental_model(dataset, args.output_dir)
    print(json.dumps({"label": metadata["label"], "training_windows": metadata["training"]["training_windows"],
                      "evaluation_windows": metadata["training"]["evaluation_windows"],
                      "evaluation": metadata["evaluation"]}, indent=2))


if __name__ == "__main__":
    main()
