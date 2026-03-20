"""Evaluation helpers for binary alert-pair correlation models."""

from __future__ import annotations

from typing import Any


def evaluate_binary_classifier(
    y_true: list[int],
    y_score: list[float],
    *,
    threshold: float = 0.5,
) -> dict[str, Any]:
    """Compute ROC-AUC, PR-AUC, precision, recall, and confusion matrix."""

    try:
        from sklearn.metrics import (
            average_precision_score,
            confusion_matrix,
            precision_score,
            recall_score,
            roc_auc_score,
        )
    except ImportError as exc:
        raise RuntimeError(
            "scikit-learn is required for evaluation. Install with: pip install scikit-learn"
        ) from exc

    y_pred = [1 if score >= threshold else 0 for score in y_score]

    roc_auc = float(roc_auc_score(y_true, y_score))
    pr_auc = float(average_precision_score(y_true, y_score))
    precision = float(precision_score(y_true, y_pred, zero_division=0))
    recall = float(recall_score(y_true, y_pred, zero_division=0))
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()

    return {
        "roc_auc": roc_auc,
        "pr_auc": pr_auc,
        "precision": precision,
        "recall": recall,
        "threshold": threshold,
        "confusion_matrix": {
            "tn": int(tn),
            "fp": int(fp),
            "fn": int(fn),
            "tp": int(tp),
        },
    }
