"""Structured-feature outcome model.

A gradient-boosted classifier trained on data/diesease_symptoms.csv.csv, which
records fever / cough / fatigue / breathing difficulty alongside age, gender,
blood pressure and cholesterol, with a Positive / Negative outcome label.

This complements retrieval rather than replacing it: RAG explains *what the
guidance says*, this model reports *what the historical dataset trends toward*
for a similar profile. It is a weak signal on a small teaching dataset, and the
UI labels it as such.

Every prediction returns per-feature contributions, so it stays explainable and
never becomes an unexplained number on screen.
"""
from __future__ import annotations

import logging
import threading

import config


logger = logging.getLogger(__name__)

BINARY_FEATURES = ["Fever", "Cough", "Fatigue", "Difficulty Breathing"]
CATEGORICAL_FEATURES = ["Gender", "Blood Pressure", "Cholesterol Level"]
NUMERIC_FEATURES = ["Age"]
TARGET = "Outcome Variable"

# Maps canonical symptoms from the extractor onto dataset columns.
SYMPTOM_TO_FEATURE = {
    "fever": "Fever",
    "chills": "Fever",
    "cough": "Cough",
    "night cough": "Cough",
    "fatigue": "Fatigue",
    "weakness": "Fatigue",
    "mild fatigue": "Fatigue",
    "difficulty breathing": "Difficulty Breathing",
    "shortness of breath": "Difficulty Breathing",
    "wheezing": "Difficulty Breathing",
    "rapid breathing": "Difficulty Breathing",
}

_lock = threading.Lock()
_cache = {"loaded": False, "bundle": None}


# --- Training -------------------------------------------------------------
def train(test_size=0.25, random_state=42, verbose=True):
    """Train, evaluate and persist the model. Returns a metrics dict."""
    import joblib
    import pandas as pd
    from sklearn.compose import ColumnTransformer
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.metrics import accuracy_score, classification_report, roc_auc_score
    from sklearn.model_selection import cross_val_score, train_test_split
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OrdinalEncoder

    frame = pd.read_csv(config.OUTCOME_DATASET_PATH)
    frame.columns = [column.strip() for column in frame.columns]

    missing = [c for c in BINARY_FEATURES + CATEGORICAL_FEATURES + NUMERIC_FEATURES + [TARGET]
               if c not in frame.columns]
    if missing:
        raise SystemExit(f"Dataset is missing columns: {', '.join(missing)}")

    frame = frame.dropna(subset=[TARGET])
    features = BINARY_FEATURES + CATEGORICAL_FEATURES + NUMERIC_FEATURES
    X = frame[features].copy()
    y = (frame[TARGET].astype(str).str.strip().str.lower() == "positive").astype(int)

    categorical = BINARY_FEATURES + CATEGORICAL_FEATURES
    pipeline = Pipeline([
        ("prep", ColumnTransformer(
            [("cat", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1), categorical)],
            remainder="passthrough",
        )),
        ("clf", HistGradientBoostingClassifier(
            max_iter=250,
            learning_rate=0.08,
            max_depth=4,
            random_state=random_state,
        )),
    ])

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=test_size, random_state=random_state, stratify=y
    )
    pipeline.fit(X_train, y_train)

    predictions = pipeline.predict(X_test)
    probabilities = pipeline.predict_proba(X_test)[:, 1]
    cv = cross_val_score(pipeline, X, y, cv=5, scoring="accuracy")

    metrics = {
        "rows": int(len(frame)),
        "positive_rate": round(float(y.mean()), 3),
        "accuracy": round(float(accuracy_score(y_test, predictions)), 3),
        "roc_auc": round(float(roc_auc_score(y_test, probabilities)), 3),
        "cv_accuracy_mean": round(float(cv.mean()), 3),
        "cv_accuracy_std": round(float(cv.std()), 3),
        "features": features,
    }

    config.MODEL_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump({"pipeline": pipeline, "features": features, "metrics": metrics},
                config.OUTCOME_MODEL_PATH)

    if verbose:
        print("")
        print("  Outcome model trained")
        print(f"  rows          {metrics['rows']}")
        print(f"  accuracy      {metrics['accuracy']}")
        print(f"  roc auc       {metrics['roc_auc']}")
        print(f"  cv accuracy   {metrics['cv_accuracy_mean']} +/- {metrics['cv_accuracy_std']}")
        print(f"  saved to      {config.OUTCOME_MODEL_PATH}")
        print("")
        print(classification_report(y_test, predictions, target_names=["Negative", "Positive"]))

    _cache["loaded"] = False  # pick up the new artefact on next predict
    return metrics


# --- Inference ------------------------------------------------------------
def _load():
    if _cache["loaded"]:
        return _cache["bundle"]
    with _lock:
        if _cache["loaded"]:
            return _cache["bundle"]
        _cache["loaded"] = True
        try:
            import joblib

            _cache["bundle"] = joblib.load(config.OUTCOME_MODEL_PATH)
            logger.info("Loaded outcome model from %s", config.OUTCOME_MODEL_PATH)
        except Exception as exc:
            logger.info("Outcome model unavailable (%s). Run scripts/train_outcome_model.py.", exc)
            _cache["bundle"] = None
        return _cache["bundle"]


def is_available():
    return _load() is not None


def features_from_analysis(analysis, profile=None):
    """Build the model's feature row from extracted symptoms and optional profile."""
    profile = profile or {}
    reported = {item["symptom"] for item in analysis.get("symptoms", [])}

    row = {column: "No" for column in BINARY_FEATURES}
    for symptom in reported:
        column = SYMPTOM_TO_FEATURE.get(symptom)
        if column:
            row[column] = "Yes"

    age = profile.get("age")
    try:
        row["Age"] = int(age) if age not in (None, "") else 35
    except (TypeError, ValueError):
        row["Age"] = 35

    row["Gender"] = str(profile.get("gender") or "Female").strip().title()
    row["Blood Pressure"] = str(profile.get("blood_pressure") or "Normal").strip().title()
    row["Cholesterol Level"] = str(profile.get("cholesterol") or "Normal").strip().title()
    return row


def predict(analysis, profile=None):
    """Return a probability plus the feature contributions behind it."""
    bundle = _load()
    if bundle is None:
        return None

    try:
        import pandas as pd

        row = features_from_analysis(analysis, profile)
        frame = pd.DataFrame([row])[bundle["features"]]
        probability = float(bundle["pipeline"].predict_proba(frame)[0, 1])
    except Exception as exc:
        logger.warning("Outcome prediction failed: %s", exc)
        return None

    contributions = _contributions(bundle, row, probability)
    return {
        "probability": round(probability, 3),
        "label": "likely significant" if probability >= 0.5 else "likely self-limiting",
        "inputs": row,
        "contributions": contributions,
        "metrics": bundle.get("metrics", {}),
        "caveat": (
            "Trained on a small teaching dataset of "
            f"{bundle.get('metrics', {}).get('rows', '?')} records. Indicative only - "
            "it does not account for your history, examination, or test results."
        ),
    }


def _contributions(bundle, row, baseline):
    """Leave-one-out attribution: flip each feature, measure the probability shift."""
    try:
        import pandas as pd

        neutral = dict(row)
        for column in BINARY_FEATURES:
            neutral[column] = "No"

        deltas = []
        for column in BINARY_FEATURES:
            if row[column] != "Yes":
                continue
            counterfactual = dict(row)
            counterfactual[column] = "No"
            frame = pd.DataFrame([counterfactual])[bundle["features"]]
            without = float(bundle["pipeline"].predict_proba(frame)[0, 1])
            deltas.append({
                "feature": column,
                "present": True,
                "impact": round(baseline - without, 3),
            })

        deltas.sort(key=lambda item: abs(item["impact"]), reverse=True)
        return deltas
    except Exception:
        return []
