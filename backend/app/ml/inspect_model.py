"""Inspect trained correlation model feature importance."""

from __future__ import annotations

import sys
from pathlib import Path

from dotenv import load_dotenv

# Allow direct script execution: `python backend/app/ml/inspect_model.py`
BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

# Load backend/.env
load_dotenv(BACKEND_ROOT / ".env")

from app.ml.features import FEATURE_NAMES
from app.ml.inference import load_model


def inspect_feature_importance() -> None:
    payload = load_model()
    model = payload["model"]

    if not hasattr(model, "feature_importances_"):
        raise RuntimeError("Loaded model does not expose feature_importances_.")

    importances = list(getattr(model, "feature_importances_"))
    feature_names = payload.get("feature_names") or list(FEATURE_NAMES)

    if len(importances) != len(feature_names):
        raise RuntimeError(
            "Feature importance length does not match feature names length."
        )

    ranking = sorted(
        zip(feature_names, importances),
        key=lambda item: item[1],
        reverse=True,
    )

    print("Feature importance:")
    for name, score in ranking:
        print(f"{name}: {float(score):.2f}")


if __name__ == "__main__":
    inspect_feature_importance()
