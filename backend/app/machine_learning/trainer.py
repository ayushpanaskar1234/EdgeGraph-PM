"""Run with `python -m app.machine_learning.trainer` from backend."""

from datetime import datetime, timezone

import numpy as np
import sklearn
from sklearn.ensemble import IsolationForest

from app.core.config import Settings
from app.machine_learning.model_store import save_model
from app.machine_learning.training_data import Dataset, generate_dataset
from app.schemas.machine_learning import FeatureReference, ModelMetadata, ScenarioEvaluation
from app.schemas.processing import FEATURE_SCHEMA_VERSION, ML_FEATURE_COLUMNS
from app.schemas.sensor import Scenario


def _evaluate(model: IsolationForest, dataset: Dataset) -> ScenarioEvaluation:
    predictions = model.predict(dataset.vectors)
    scores = model.decision_function(dataset.vectors)
    return ScenarioEvaluation(scenario=dataset.scenario.value, evaluated=len(scores),
        normal_predictions=int(np.count_nonzero(predictions == 1)),
        anomaly_predictions=int(np.count_nonzero(predictions == -1)),
        median_score=float(np.median(scores)), min_score=float(np.min(scores)), max_score=float(np.max(scores)))


def train(config: Settings | None = None) -> ModelMetadata:
    config = config or Settings()
    seed = config.ml_training_seed
    training = generate_dataset(config.ml_training_windows, seed, Scenario.NORMAL, config)
    if len(training.vectors) < 300:
        raise RuntimeError(f"Only {len(training.vectors)} usable normal windows; need at least 300")
    model = IsolationForest(n_estimators=config.ml_estimators, contamination=config.ml_contamination,
        random_state=seed, max_samples="auto", n_jobs=1)
    model.fit(training.vectors)
    references = {name: FeatureReference(median=float(np.median(column)), q05=float(np.quantile(column, .05)),
        q25=float(np.quantile(column, .25)), q75=float(np.quantile(column, .75)),
        q95=float(np.quantile(column, .95))) for name, column in zip(ML_FEATURE_COLUMNS, training.vectors.T)}
    count = config.ml_evaluation_windows_per_scenario
    evaluation = [
        generate_dataset(count, seed + 1001, Scenario.NORMAL, config),
        generate_dataset(count, seed + 2002, Scenario.ABNORMAL_VIBRATION, config),
        generate_dataset(count, seed + 3003, Scenario.ELEVATED_TEMPERATURE, config, elevated_warmup_seconds=50),
    ]
    if any(len(data.vectors) < 50 for data in evaluation):
        raise RuntimeError("Held-out evaluation has fewer than 50 valid windows in a scenario")
    metadata = ModelMetadata(model_id="edgegraph-iforest-synthetic", model_version="1.0.0",
        trained_at=datetime.now(timezone.utc), feature_schema_version=FEATURE_SCHEMA_VERSION,
        feature_names=list(ML_FEATURE_COLUMNS), feature_count=10, training_window_count=len(training.vectors),
        attempted_window_count=training.attempted, rejected_window_count=training.rejected,
        training_session_count=training.attempted, training_seed=seed,
        hyperparameters={"n_estimators": config.ml_estimators, "contamination": config.ml_contamination,
                         "random_state": seed, "max_samples": "auto"},
        library_versions={"scikit_learn": sklearn.__version__, "numpy": np.__version__},
        sampling_assumptions="Independent 2 s synthetic sessions near 80 Hz; interior timestamps jitter ±2 ms; accepted windows only",
        reference=references, evaluation=[_evaluate(model, data) for data in evaluation], artifact_sha256="")
    return save_model(model, metadata, config.model_directory)


def main() -> None:
    metadata = train()
    print(f"Saved {metadata.model_id} {metadata.model_version}; synthetic normal training: "
          f"{metadata.training_window_count}/{metadata.attempted_window_count} accepted across "
          f"{metadata.training_session_count} sessions; rejected {metadata.rejected_window_count}")
    for result in metadata.evaluation:
        print(f"Held-out {result.scenario}: {result.evaluated} windows, "
              f"NORMAL {result.normal_predictions}, ANOMALY {result.anomaly_predictions}, "
              f"median decision score {result.median_score:.5f}")


if __name__ == "__main__":
    main()
