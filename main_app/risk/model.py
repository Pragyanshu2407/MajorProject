"""Train/save/load/predict for the at-risk classifier.

There is no genuine dropout label anywhere in this database (see
main_app/risk/config.py and the README section this module is documented
under), so the classifier is trained to reproduce the transparent heuristic
in scoring.py, not a real outcome. Its job here is threefold: (1) validate,
via cross-validated recall on the High-risk class, that the chosen features
actually separate the categories in a learnable way; (2) supply a calibrated
confidence number scoring.py alone can't give; (3) be the drop-in extension
point if real outcome labels ever become available -- only build_labels()
below would need to change.
"""
import json
import re
from datetime import datetime, timezone as dt_timezone

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.metrics import classification_report, confusion_matrix

from . import config
from .scoring import explain_factors, heuristic_risk_score, risk_category

FEATURE_NAMES = (
    "attendance_pct",
    "attendance_trend",
    "consecutive_absences",
    "academic_avg_pct",
    "failed_subjects_current",
    "total_backlogs",
    "num_subjects_enrolled",
)

LABELS = [config.RISK_LEVEL_LOW, config.RISK_LEVEL_MEDIUM, config.RISK_LEVEL_HIGH]


def compute_imputation(feature_dicts: list) -> dict:
    """Median per feature across the training population, used to fill in
    missing values consistently at both train and predict time."""
    imputation = {}
    for name in FEATURE_NAMES:
        values = [f[name] for f in feature_dicts if f.get(name) is not None]
        imputation[name] = float(np.median(values)) if values else 0.0
    return imputation


def vectorize(features: dict, imputation: dict) -> list:
    return [
        float(features[name]) if features.get(name) is not None else imputation[name]
        for name in FEATURE_NAMES
    ]


def build_labels(feature_dicts: list) -> list:
    return [risk_category(heuristic_risk_score(f)) for f in feature_dicts]


def _make_candidates():
    return {
        "logistic_regression": LogisticRegression(max_iter=1000, class_weight="balanced"),
        "random_forest": RandomForestClassifier(
            n_estimators=200, class_weight="balanced", random_state=42
        ),
    }


def train(feature_dicts: list, min_samples: int = None) -> dict:
    """Cross-validate Logistic Regression vs Random Forest on heuristic
    labels, pick the winner by mean High-risk recall, refit on all data.

    Returns a dict with n_samples, feature_names, imputation,
    label_distribution, warnings, chosen_model, cv_metrics, and the fitted
    estimator under "estimator".
    """
    min_samples = min_samples or config.MIN_TRAINING_SAMPLES
    n = len(feature_dicts)
    imputation = compute_imputation(feature_dicts)
    X = np.array([vectorize(f, imputation) for f in feature_dicts])
    y = np.array(build_labels(feature_dicts))

    result = {
        "n_samples": n,
        "feature_names": list(FEATURE_NAMES),
        "imputation": imputation,
        "label_distribution": {label: int((y == label).sum()) for label in LABELS},
        "warnings": [],
    }

    if n < min_samples:
        result["warnings"].append(
            f"Only {n} students have usable data (below the {min_samples}-sample "
            "guideline for a trustworthy split). Metrics below are illustrative "
            "of the pipeline, not a validated evaluation."
        )

    class_counts = {label: int((y == label).sum()) for label in LABELS}
    nonzero_counts = [c for c in class_counts.values() if c > 0]

    if len(nonzero_counts) < 2:
        # Every student currently falls into a single risk category under
        # the heuristic thresholds (common with small/uniform demo data) --
        # a classifier has nothing to learn to distinguish. sklearn's
        # LogisticRegression outright refuses to fit a single-class target,
        # so don't try; fall back to heuristic-only predictions instead.
        result["warnings"].append(
            "Every student currently falls into a single risk category under "
            "the heuristic thresholds, so there is nothing for a classifier to "
            "learn yet. Skipping model training -- predictions will use the "
            "heuristic score directly until the data is more varied."
        )
        result.update({"chosen_model": None, "cv_metrics": {}, "estimator": None})
        return result

    min_class_count = min(nonzero_counts)

    cv_metrics = {}
    if min_class_count >= 2:
        n_splits = min(5, min_class_count)
        skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)
        for name, estimator in _make_candidates().items():
            preds = cross_val_predict(estimator, X, y, cv=skf)
            report = classification_report(
                y, preds, labels=LABELS, output_dict=True, zero_division=0
            )
            cm = confusion_matrix(y, preds, labels=LABELS)
            cv_metrics[name] = {
                "accuracy": report["accuracy"],
                "precision_macro": report["macro avg"]["precision"],
                "recall_macro": report["macro avg"]["recall"],
                "f1_macro": report["macro avg"]["f1-score"],
                "high_risk_recall": report[config.RISK_LEVEL_HIGH]["recall"],
                "confusion_matrix": cm.tolist(),
                "confusion_matrix_labels": LABELS,
                "per_class": {
                    label: {
                        "precision": report[label]["precision"],
                        "recall": report[label]["recall"],
                        "f1": report[label]["f1-score"],
                        "support": report[label]["support"],
                    }
                    for label in LABELS
                },
            }
        best_name = max(
            cv_metrics,
            key=lambda name: (cv_metrics[name]["high_risk_recall"], cv_metrics[name]["accuracy"]),
        )
    else:
        result["warnings"].append(
            "Fewer than 2 examples in at least one risk class -- cross-validated "
            "comparison isn't possible. Defaulting to Logistic Regression "
            "without a comparative evaluation."
        )
        best_name = "logistic_regression"

    best_estimator = _make_candidates()[best_name]
    best_estimator.fit(X, y)  # refit on all data for deployment

    result.update({
        "chosen_model": best_name,
        "cv_metrics": cv_metrics,
        "estimator": best_estimator,
    })
    return result


def _existing_version_numbers() -> list:
    if not config.MODEL_DIR.exists():
        return []
    pattern = re.compile(rf"^{re.escape(config.MODEL_FILE_PREFIX)}_v(\d+)\.joblib$")
    numbers = []
    for path in config.MODEL_DIR.glob(f"{config.MODEL_FILE_PREFIX}_v*.joblib"):
        m = pattern.match(path.name)
        if m:
            numbers.append(int(m.group(1)))
    return sorted(numbers)


def next_version() -> str:
    existing = _existing_version_numbers()
    return f"v{(existing[-1] + 1) if existing else 1}"


def save(train_result: dict):
    """Persist the fitted estimator + metrics under a new version. Returns
    the version string (e.g. "v1"), or None if train() skipped fitting a
    model (e.g. only one risk category present -- see train())."""
    if train_result.get("estimator") is None:
        return None

    config.MODEL_DIR.mkdir(parents=True, exist_ok=True)
    version = next_version()
    trained_at = datetime.now(dt_timezone.utc).isoformat()

    bundle = {
        "model": train_result["estimator"],
        "model_name": train_result["chosen_model"],
        "feature_names": train_result["feature_names"],
        "imputation": train_result["imputation"],
        "version": version,
        "trained_at": trained_at,
    }
    joblib.dump(bundle, config.MODEL_DIR / f"{config.MODEL_FILE_PREFIX}_{version}.joblib")

    metrics = {k: v for k, v in train_result.items() if k != "estimator"}
    metrics["version"] = version
    metrics["trained_at"] = trained_at
    metrics_path = config.MODEL_DIR / f"{config.MODEL_FILE_PREFIX}_{version}_metrics.json"
    with open(metrics_path, "w") as fh:
        json.dump(metrics, fh, indent=2)

    return version


def load_latest():
    """Return the latest saved model bundle, or None if none has been
    trained yet."""
    existing = _existing_version_numbers()
    if not existing:
        return None
    version = f"v{existing[-1]}"
    path = config.MODEL_DIR / f"{config.MODEL_FILE_PREFIX}_{version}.joblib"
    if not path.exists():
        return None
    return joblib.load(path)


def predict_one(features: dict, bundle: dict = None):
    """Return (risk_score, risk_level, confidence, factors) for one student.

    risk_score is always the transparent heuristic from scoring.py, so the
    number shown to faculty never depends on which model happens to be
    loaded. When a trained classifier is available, its predicted class
    drives risk_level and its predict_proba drives confidence; with no
    trained model yet, both fall back to thresholding the heuristic score.
    """
    score = heuristic_risk_score(features)
    factors = explain_factors(features)

    if bundle is None:
        return score, risk_category(score), None, factors

    vector = [vectorize(features, bundle["imputation"])]
    model = bundle["model"]
    level = model.predict(vector)[0]
    confidence = None
    if hasattr(model, "predict_proba"):
        proba = model.predict_proba(vector)[0]
        confidence = round(float(max(proba)), 3)
    return score, level, confidence, factors
