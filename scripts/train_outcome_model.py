"""Train the structured-feature outcome model.

    python scripts/train_outcome_model.py
    python scripts/train_outcome_model.py --test-size 0.3

Writes instance/models/outcome_model.joblib, which the app loads automatically if present.
The app runs fine without it - the outcome panel is simply hidden.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.ml.outcome_model import train  # noqa: E402


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train the MedExplain-RAG outcome model.")
    parser.add_argument("--test-size", type=float, default=0.25, help="hold-out fraction")
    parser.add_argument("--seed", type=int, default=42, help="random seed")
    args = parser.parse_args()

    train(test_size=args.test_size, random_state=args.seed)
