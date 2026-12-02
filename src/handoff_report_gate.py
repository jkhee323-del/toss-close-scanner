"""Fail-closed review of existing walk-forward reports, not a model trainer.

Uses the existing daily top-ten / complete paired benchmark convention.
Never opens an independent holdout, approves deployment, or invents policy.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

HORIZONS = (20, 60, 120, 240)
KEYS = {"symbol_fold", "feature_set", "blend_method", "horizon", "quarter",
        "status", "matured_rows", "scored_rows", "paired_days",
        "model_auc", "model_brier", "constant_brier", "model_accuracy",
        "constant_accuracy", "paired_excess_net", "ranking_abstained"}
LIMITS = {
    "min_mean_auc": (.5, 1),
    "min_folds_auc_above_0_5_frac": (0, 1),
    "max_brier_vs_baseline_ratio": (0, 1),
    "min_cost_adj_excess": (0, None),
    "min_matured_coverage": (0, 1),
    "min_paired_days_per_fold": (1, None),
}


def load_policy(path):
    with Path(path).open(encoding="utf-8") as f:
        policy = json.load(f)
    if not isinstance(policy, dict) or set(policy) != set(LIMITS) | {"expected_folds"}:
        raise ValueError("Explicit complete criteria and expected fold roster required")
    for key, (lo, hi) in LIMITS.items():
        val = policy[key]
        if isinstance(val, bool) or not isinstance(val, (float, int)) or not math.isfinite(val):
            raise ValueError("Invalid criterion: " + key)
        if val < lo or (hi is not None and val > hi):
            raise ValueError("Invalid criterion range: " + key)
    if policy["min_mean_auc"] <= .5 or policy["max_brier_vs_baseline_ratio"] >= 1:
        raise ValueError("Must require better-than-chance AUC and better-than-baseline Brier")
    if policy["min_folds_auc_above_0_5_frac"] <= 0 or policy["min_matured_coverage"] <= 0:
        raise ValueError("Coverage and fold consistency cannot be zero")
    if type(policy["min_paired_days_per_fold"]) is not int:
        raise ValueError("Minimum paired days must be an integer")
    roster = policy["expected_folds"]
    if not isinstance(roster, list) or not roster:
        raise ValueError("Expected fold roster required")
    keys = set()
    for row in roster:
        if not isinstance(row, dict) or set(row) != {"horizon", "symbol_fold", "quarter"}:
            raise ValueError("Invalid fold roster entry")
        if type(row["horizon"]) is not int or row["horizon"] not in HORIZONS or type(row["symbol_fold"]) is not int or row["symbol_fold"] < 1:
            raise ValueError("Invalid fold key")
        if not isinstance(row["quarter"], str) or len(row["quarter"]) != 6 or row["quarter"][-2:] not in ("Q1", "Q2", "Q3", "Q4") or not row["quarter"][:4].isdigit():
            raise ValueError("Invalid quarter")
        key = (row["horizon"], row["symbol_fold"], row["quarter"])
        if key in keys:
            raise ValueError("Duplicate expected fold")
        keys.add(key)
    if {key[0] for key in keys} != set(HORIZONS):
        raise ValueError("All four horizons require expected folds")
    return policy


def review(report, *, feature_set, blend_method, policy_path=None):
    if not KEYS.issubset(report.columns):
        raise ValueError("Missing walk-forward report columns")
    rows = report.loc[(report.feature_set == feature_set) & (report.blend_method == blend_method)].copy()
    if rows.empty:
        raise ValueError("Requested variant absent")
    if rows.duplicated(["horizon", "symbol_fold", "quarter"]).any():
        raise ValueError("Duplicate fold rows")
    policy = load_policy(policy_path) if policy_path is not None else None
    roster_match = False
    if policy:
        actual = set(rows[["horizon", "symbol_fold", "quarter"]].itertuples(index=False, name=None))
        expected = {(r["horizon"], r["symbol_fold"], r["quarter"]) for r in policy["expected_folds"]}
        roster_match = actual == expected
    result = {"scope": "retrospective_report_review_only", "feature_set": feature_set,
              "blend_method": blend_method, "criteria_provided": policy is not None,
              "roster_matches": roster_match, "horizons": {}, "release_authorized": False}
    for horizon in HORIZONS:
        fold = rows.loc[rows.horizon == horizon]
        reasons = []
        if fold.empty:
            reasons.append("missing_horizon")
        numeric_cols = ["matured_rows", "scored_rows", "paired_days", "model_auc",
                        "model_brier", "constant_brier", "model_accuracy",
                        "constant_accuracy", "paired_excess_net"]
        numeric = fold[numeric_cols].apply(pd.to_numeric, errors="coerce")
        count = numeric[["matured_rows", "scored_rows", "paired_days"]]
        valid_counts = (np.isfinite(count).all(axis=1) & (count >= 0).all(axis=1)
                        & (count == np.floor(count)).all(axis=1)
                        & (count.matured_rows <= count.scored_rows)
                        & (count.scored_rows > 0)
                        & (count.paired_days <= count.matured_rows))
        if not valid_counts.all():
            reasons.append("invalid_coverage")
        good = fold.status.eq("evaluated") & valid_counts & count.matured_rows.gt(0)
        scores = numeric.loc[good]
        prob = scores[["model_auc", "model_brier", "constant_brier", "model_accuracy", "constant_accuracy"]]
        classification_valid = (np.isfinite(prob).all(axis=1) & prob.ge(0).all(axis=1)
                                & prob.le(1).all(axis=1) & prob.constant_brier.gt(0))
        abstained = fold.ranking_abstained.astype(str).str.lower().ne("false")
        pair_valid = (np.isfinite(scores.paired_excess_net) & scores.paired_days.gt(0)
                      & ~abstained.loc[good])
        if not good.all():
            reasons.append("unevaluated_or_unmatured_folds")
        if not classification_valid.all():
            reasons.append("undefined_classification_metric")
        if not pair_valid.all():
            reasons.append("missing_paired_benchmark_or_abstention")
        # Available-case diagnostics are clearly separate from full-fold gate.
        valid = scores.loc[classification_valid]
        paired = scores.loc[pair_valid]
        def weighted(frame, col, weight):
            return float(np.average(frame[col], weights=frame[weight])) if len(frame) else None
        model_brier = weighted(valid, "model_brier", "matured_rows")
        baseline_brier = weighted(valid, "constant_brier", "matured_rows")
        auc = weighted(valid, "model_auc", "matured_rows")
        excess = weighted(paired, "paired_excess_net", "paired_days")
        ratio = model_brier / baseline_brier if baseline_brier and model_brier is not None else None
        coverage = (float(count.matured_rows.sum() / count.scored_rows.sum())
                    if len(fold) and valid_counts.all() and count.scored_rows.sum() else None)
        consistency = float(valid.model_auc.gt(.5).sum() / len(fold)) if len(fold) else None
        if not policy:
            reasons.append("approved_criteria_missing")
        elif not roster_match:
            reasons.append("fold_roster_mismatch")
        else:
            checks = [
                (auc is not None and auc >= policy["min_mean_auc"], "auc_below_criterion"),
                (consistency is not None and consistency >= policy["min_folds_auc_above_0_5_frac"], "auc_consistency_below_criterion"),
                (ratio is not None and ratio <= policy["max_brier_vs_baseline_ratio"], "brier_below_criterion"),
                (excess is not None and excess > 0 and excess >= policy["min_cost_adj_excess"], "excess_below_criterion"),
                (coverage is not None and coverage >= policy["min_matured_coverage"], "coverage_below_criterion"),
                (len(fold) > 0 and count.paired_days.ge(policy["min_paired_days_per_fold"]).all(), "paired_days_below_criterion"),
            ]
            reasons.extend(reason for ok, reason in checks if not ok)
        result["horizons"][str(horizon)] = {
            "folds": len(fold), "evaluated_folds": int(good.sum()),
            "classification_folds": len(valid), "paired_folds": len(paired),
            "matured_coverage": coverage, "weighted_fold_auc": auc,
            "brier_ratio": ratio, "paired_day_weighted_excess": excess,
            "checks_pass": not reasons, "hold_reasons": reasons}
    result["performance_checks_pass"] = bool(policy and roster_match and all(
        row["checks_pass"] for row in result["horizons"].values()))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--feature-set", required=True)
    parser.add_argument("--blend-method", required=True)
    parser.add_argument("--policy", type=Path)
    args = parser.parse_args()
    result = review(pd.read_csv(args.report), feature_set=args.feature_set,
                    blend_method=args.blend_method, policy_path=args.policy)
    print(json.dumps(result, indent=2, allow_nan=False))
    if not result["performance_checks_pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
