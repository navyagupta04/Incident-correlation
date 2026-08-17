from __future__ import annotations

import json
import logging
import pickle
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from sqlalchemy import text

# Load backend/.env
env_path = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(env_path)

# Allow direct script execution: `python backend/app/ml/train.py`
BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.infrastructure.database.session import db_session_manager

LOGGER = logging.getLogger(__name__)

MODEL_DIR = BACKEND_ROOT / "models"
MODEL_OUTPUT_PATH = MODEL_DIR / "correlation_model.pkl"
SCALER_OUTPUT_PATH = MODEL_DIR / "scaler.pkl"
IMPORTANCE_OUTPUT_PATH = MODEL_DIR / "feature_importances.json"
REPORT_OUTPUT_PATH = MODEL_DIR / "training_report.txt"

FEATURE_COLUMNS: list[str] = [
    "f_time_delta_minutes",
    "f_same_site",
    "f_same_zone",
    "f_zone_adjacent",
    "f_source_match",
    "f_source_complement",
    "f_severity_delta",
    "f_alert_type_match",
    "f_alert_type_semantic_sim",
    "f_distance_meters",
    "f_time_window_score",
    "f_severity_score",
    "f_certainty_delta",
]
LABEL_COLUMN = "label"

SCALED_COLUMNS = [
    "f_time_delta_minutes",
    "f_distance_meters",
    "f_severity_delta",
    "f_certainty_delta",
]
SCALED_INDICES = [FEATURE_COLUMNS.index(name) for name in SCALED_COLUMNS]

THRESHOLDS = [0.30, 0.40, 0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80]


class _Report:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def add(self, line: str = "") -> None:
        self.lines.append(line)
        print(line)

    def text(self) -> str:
        return "\n".join(self.lines) + "\n"


def _load_training_frame() -> tuple[list[list[float]], list[int]]:
    sql = text(
        """
        SELECT
            f_time_delta_minutes,
            f_same_site,
            f_same_zone,
            f_zone_adjacent,
            f_source_match,
            f_source_complement,
            f_severity_delta,
            f_alert_type_match,
            f_alert_type_semantic_sim,
            f_distance_meters,
            f_time_window_score,
            f_severity_score,
            f_certainty_delta,
            label
        FROM icre.training_features
        ORDER BY id ASC
        """
    )

    with db_session_manager.session_scope() as session:
        rows = session.execute(sql).all()

    x: list[list[float]] = []
    y: list[int] = []
    for row in rows:
        values = [float(getattr(row, col)) for col in FEATURE_COLUMNS]
        label = int(getattr(row, LABEL_COLUMN))
        x.append(values)
        y.append(label)
    return x, y


def _apply_scaler(
    x_train: list[list[float]],
    x_test: list[list[float]],
) -> tuple[list[list[float]], list[list[float]], Any]:
    from sklearn.preprocessing import StandardScaler

    scaler = StandardScaler()
    train_cont = [[row[idx] for idx in SCALED_INDICES] for row in x_train]
    test_cont = [[row[idx] for idx in SCALED_INDICES] for row in x_test]

    train_scaled = scaler.fit_transform(train_cont)
    test_scaled = scaler.transform(test_cont)

    x_train_out = [row[:] for row in x_train]
    x_test_out = [row[:] for row in x_test]

    for i, row in enumerate(x_train_out):
        for j, idx in enumerate(SCALED_INDICES):
            row[idx] = float(train_scaled[i][j])

    for i, row in enumerate(x_test_out):
        for j, idx in enumerate(SCALED_INDICES):
            row[idx] = float(test_scaled[i][j])

    return x_train_out, x_test_out, scaler


def _metrics_at_threshold(y_true: list[int], y_proba: list[float], threshold: float) -> dict[str, float]:
    from sklearn.metrics import f1_score, precision_score, recall_score

    preds = [1 if p >= threshold else 0 for p in y_proba]
    precision = float(precision_score(y_true, preds, zero_division=0))
    recall = float(recall_score(y_true, preds, zero_division=0))
    f1 = float(f1_score(y_true, preds, zero_division=0))
    merge_pct = (sum(preds) / max(1, len(preds))) * 100.0
    return {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "merge_pct": merge_pct,
    }


def train_model() -> dict[str, Any]:
    try:
        from sklearn.metrics import (
            accuracy_score,
            confusion_matrix,
            f1_score,
            precision_score,
            recall_score,
            roc_auc_score,
        )
        from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
    except ImportError as exc:
        raise RuntimeError("scikit-learn is required for training. Install with: pip install scikit-learn") from exc

    try:
        from xgboost import XGBClassifier
    except ImportError as exc:
        raise RuntimeError("xgboost is required for training. Install with: pip install xgboost") from exc

    x, y = _load_training_frame()
    if not x:
        raise RuntimeError("No rows found in icre.training_features.")

    x_train, x_test, y_train, y_test = train_test_split(
        x,
        y,
        test_size=0.2,
        random_state=42,
        stratify=y,
    )

    x_train_scaled, x_test_scaled, scaler = _apply_scaler(x_train, x_test)

    model = XGBClassifier(
        objective="binary:logistic",
        n_estimators=400,
        max_depth=5,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
        scale_pos_weight=1,
        random_state=42,
        eval_metric="auc",
        early_stopping_rounds=30,
    )

    cv_model = XGBClassifier(
        objective="binary:logistic",
        n_estimators=400,
        max_depth=5,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
        scale_pos_weight=1,
        random_state=42,
        eval_metric="auc",
    )

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    cv_scores = cross_val_score(cv_model, x_train_scaled, y_train, cv=cv, scoring="roc_auc")

    model.fit(
        x_train_scaled,
        y_train,
        eval_set=[(x_test_scaled, y_test)],
        verbose=False,
    )

    y_proba = model.predict_proba(x_test_scaled)[:, 1]
    y_pred = [1 if p >= 0.5 else 0 for p in y_proba]

    accuracy = float(accuracy_score(y_test, y_pred))
    precision = float(precision_score(y_test, y_pred, zero_division=0))
    recall = float(recall_score(y_test, y_pred, zero_division=0))
    f1 = float(f1_score(y_test, y_pred, zero_division=0))
    auc = float(roc_auc_score(y_test, y_proba))
    cm = confusion_matrix(y_test, y_pred, labels=[0, 1])

    threshold_rows: list[dict[str, float]] = []
    for threshold in THRESHOLDS:
        row = _metrics_at_threshold(y_test, y_proba.tolist(), threshold)
        row["threshold"] = threshold
        threshold_rows.append(row)

    importances = model.feature_importances_.tolist()
    ranked = sorted(zip(FEATURE_COLUMNS, importances), key=lambda item: item[1], reverse=True)

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    with MODEL_OUTPUT_PATH.open("wb") as fh:
        pickle.dump(model, fh)
    with SCALER_OUTPUT_PATH.open("wb") as fh:
        pickle.dump(scaler, fh)
    with IMPORTANCE_OUTPUT_PATH.open("w", encoding="utf-8") as fh:
        json.dump({name: float(score) for name, score in ranked}, fh, indent=2)

    report = _Report()
    report.add(f"Training rows loaded: {len(x)}")
    report.add(f"Train rows: {len(x_train_scaled)} | Test rows: {len(x_test_scaled)}")
    report.add("")
    report.add(f"Cross-validation AUC (5-fold): {cv_scores.mean():.4f} +- {cv_scores.std():.4f}")
    report.add("")
    report.add("Test set metrics:")
    report.add(f"  Accuracy:  {accuracy:.4f}")
    report.add(f"  Precision: {precision:.4f}")
    report.add(f"  Recall:    {recall:.4f}")
    report.add(f"  F1 Score:  {f1:.4f}")
    report.add(f"  AUC-ROC:   {auc:.4f}")
    report.add("")
    report.add("Confusion matrix:")
    report.add(f"  [[{int(cm[0, 0])}  {int(cm[0, 1])}]")
    report.add(f"   [{int(cm[1, 0])}  {int(cm[1, 1])}]]")
    report.add("")
    report.add("Threshold analysis (find optimal merge threshold):")
    report.add("threshold | precision | recall | f1    | % predicted merge")
    report.add("----------|-----------|--------|-------|------------------")
    for row in threshold_rows:
        report.add(
            f"{row['threshold']:.2f}      | "
            f"{row['precision']:.4f}    | "
            f"{row['recall']:.4f} | "
            f"{row['f1']:.4f} | "
            f"{row['merge_pct']:.2f}%"
        )
    report.add("")
    report.add("Feature importances (all 13, ranked):")
    for idx, (name, score) in enumerate(ranked, start=1):
        report.add(f"  {idx}. {name}: {float(score):.6f}")

    with REPORT_OUTPUT_PATH.open("w", encoding="utf-8") as fh:
        fh.write(report.text())

    return {
        "model_path": str(MODEL_OUTPUT_PATH),
        "scaler_path": str(SCALER_OUTPUT_PATH),
        "importance_path": str(IMPORTANCE_OUTPUT_PATH),
        "report_path": str(REPORT_OUTPUT_PATH),
        "accuracy": accuracy,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "auc": auc,
        "cv_auc_mean": float(cv_scores.mean()),
        "cv_auc_std": float(cv_scores.std()),
    }


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    try:
        result = train_model()
        print("")
        print("Saved artifacts:")
        print(f"  correlation_model.pkl -> {result['model_path']}")
        print(f"  scaler.pkl -> {result['scaler_path']}")
        print(f"  feature_importances.json -> {result['importance_path']}")
        print(f"  training_report.txt -> {result['report_path']}")
    except Exception as exc:
        LOGGER.error("Training failed: %s", exc)
        print(f"Training failed: {exc}")
        raise SystemExit(1)
