"""Repeated cross-validation baseline for the model currently served by the app.

Usage (from the repo root):  python ml/evaluate_cv.py [out_json]

What it does
- Loads the UCI dataset exactly as ml/train.py does (same 8 engineered features).
- Splits off a fixed, stratified 15% HELD-OUT TEST set and does not score it. Its
  row indices are recorded in the output so it can be used once, at the end of the
  project. All cross-validation here runs on the remaining 85%.
- Runs stratified 5-fold cross-validation repeated over 5 seeds (25 fits) for:
    (a) "rf_only":   the Random Forest with the hyper-parameters used in train.py
    (b) "served_blend": the score the app actually serves, i.e. the same Random Forest
        blended with the sensitivity heuristic via predict._blend (0.65 RF + 0.35 heuristic)
  A fresh model is fitted in every fold; the pickled model.pkl is never evaluated,
  because it was trained on rows that would appear in the test folds.
- Reports mean and standard deviation over the 25 folds, plus the spread of the
  per-seed means.
"""
import hashlib
import json
import os
import sys

import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score, average_precision_score, brier_score_loss, f1_score,
    precision_score, recall_score, roc_auc_score,
)
from sklearn.model_selection import StratifiedKFold, train_test_split

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import train as train_module  # noqa: E402  (loads the same features as training)
import predict as predict_module  # noqa: E402  (the serving blend)

SPLIT_SEED = 42
HELD_OUT_FRACTION = 0.15
CV_SEEDS = [0, 1, 2, 3, 4]
N_FOLDS = 5
FLAG_FRACTIONS = [0.10, 0.20, 0.30]
FEATURES = train_module.FEATURE_COLS

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "results", "cv_baseline.json")


def make_rf():
    # Hyper-parameters copied from train.py (the model that is served).
    return RandomForestClassifier(
        n_estimators=120, max_depth=6, min_samples_split=4,
        random_state=42, class_weight="balanced",
    )


def blend_scores(X: pd.DataFrame, rf_probs: np.ndarray) -> np.ndarray:
    """The score served by the app: predict._blend applied row by row."""
    out = np.empty(len(X))
    for i, (row, p) in enumerate(zip(X.itertuples(index=False), rf_probs)):
        feats = predict_module.StudentFeatures(
            attendance=float(row.attendance), previous_gpa=float(row.previous_gpa),
            current_gpa=float(row.current_gpa), assignment_rate=float(row.assignment_rate),
            internal_marks=float(row.internal_marks), backlogs=int(row.backlogs),
            engagement=float(row.engagement),
        )
        out[i] = predict_module._blend(feats, float(row.gpa_trend), float(p))
    return out


def ece(y, p, bins=10):
    edges = np.linspace(0, 1, bins + 1)
    total = 0.0
    for i in range(bins):
        hi = p <= edges[i + 1] if i == bins - 1 else p < edges[i + 1]
        m = (p >= edges[i]) & hi
        if m.sum():
            total += m.sum() / len(y) * abs(y[m].mean() - p[m].mean())
    return float(total)


def metrics(y, p):
    pred = (p >= 0.5).astype(int)
    m = {
        "roc_auc": roc_auc_score(y, p),
        "pr_auc": average_precision_score(y, p),
        "accuracy": accuracy_score(y, pred),
        "precision": precision_score(y, pred, zero_division=0),
        "recall": recall_score(y, pred, zero_division=0),
        "f1": f1_score(y, pred, zero_division=0),
        "brier": brier_score_loss(y, p),
        "ece": ece(y, p),
    }
    order = np.argsort(-p, kind="stable")
    for frac in FLAG_FRACTIONS:
        k = int(round(frac * len(y)))
        caught = int(y[order[:k]].sum())
        tag = int(frac * 100)
        m[f"recall_top{tag}"] = caught / y.sum()
        m[f"precision_top{tag}"] = caught / k
    return {k: float(v) for k, v in m.items()}


def summarise(rows, per_seed):
    keys = rows[0].keys()
    res = {}
    for k in keys:
        vals = np.array([r[k] for r in rows])
        seed_means = np.array([np.mean([r[k] for r in grp]) for grp in per_seed.values()])
        res[k] = {
            "mean": float(vals.mean()),
            "sd_over_folds": float(vals.std(ddof=1)),
            "sd_of_seed_means": float(seed_means.std(ddof=1)),
            "min": float(vals.min()),
            "max": float(vals.max()),
        }
    return res


def main():
    df, source = train_module.load_and_preprocess_data()
    X_all = df[FEATURES].reset_index(drop=True)
    y_all = df["dropout"].astype(int).values

    # Fixed held-out test split. NOT scored here.
    idx = np.arange(len(df))
    dev_idx, test_idx = train_test_split(
        idx, test_size=HELD_OUT_FRACTION, random_state=SPLIT_SEED, stratify=y_all)
    X, y = X_all.iloc[dev_idx].reset_index(drop=True), y_all[dev_idx]

    rows = {"rf_only": [], "served_blend": []}
    per_seed = {name: {s: [] for s in CV_SEEDS} for name in rows}

    for seed in CV_SEEDS:
        skf = StratifiedKFold(N_FOLDS, shuffle=True, random_state=seed)
        for fold, (tr, te) in enumerate(skf.split(X, y)):
            rf = make_rf()
            rf.fit(X.iloc[tr], y[tr])
            p_rf = rf.predict_proba(X.iloc[te])[:, 1]
            p_blend = blend_scores(X.iloc[te], p_rf)
            for name, p in (("rf_only", p_rf), ("served_blend", p_blend)):
                m = metrics(y[te], p)
                rows[name].append(m)
                per_seed[name][seed].append(m)
        print(f"seed {seed} done", flush=True)

    result = {
        "description": "Repeated stratified CV on the 85% development split; the 15% held-out test set is untouched.",
        "dataset_source": source,
        "n_total": int(len(df)),
        "n_development": int(len(dev_idx)),
        "n_held_out": int(len(test_idx)),
        "dropout_rate_development": float(y.mean()),
        "dropout_rate_held_out": float(y_all[test_idx].mean()),
        "split_seed": SPLIT_SEED,
        "held_out_fraction": HELD_OUT_FRACTION,
        "held_out_indices": [int(i) for i in sorted(test_idx)],
        "held_out_indices_sha256": hashlib.sha256(
            ",".join(map(str, sorted(map(int, test_idx)))).encode()).hexdigest(),
        "cv": {"folds": N_FOLDS, "seeds": CV_SEEDS, "fits_per_model": N_FOLDS * len(CV_SEEDS)},
        "features": FEATURES,
        "sklearn_version": sklearn.__version__,
        "models": {
            "rf_only": {
                "note": "Random Forest alone, hyper-parameters as in train.py.",
                "metrics": summarise(rows["rf_only"], per_seed["rf_only"]),
            },
            "served_blend": {
                "note": "0.65 x Random Forest + 0.35 x sensitivity heuristic, as served by ml/predict.py.",
                "metrics": summarise(rows["served_blend"], per_seed["served_blend"]),
            },
        },
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        json.dump(result, f, indent=2)

    print(f"\nSaved {OUT}\n")
    hdr = f"{'metric':<16}{'RF only':>22}{'Served blend':>22}"
    print(hdr)
    for k in result["models"]["rf_only"]["metrics"]:
        a = result["models"]["rf_only"]["metrics"][k]
        b = result["models"]["served_blend"]["metrics"][k]
        print(f"{k:<16}{a['mean']:>12.4f} ± {a['sd_over_folds']:.4f}{b['mean']:>12.4f} ± {b['sd_over_folds']:.4f}")


if __name__ == "__main__":
    main()
