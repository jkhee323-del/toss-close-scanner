"""Synthetic report cases only; the example thresholds are NOT release policy."""
import json

import numpy as np
import pandas as pd
import pytest

from src.handoff_report_gate import HORIZONS, review


def fixture(tmp_path):
    rows = []
    for h in HORIZONS:
        for q in ("2025Q1", "2025Q2"):
            rows.append(dict(horizon=h, quarter=q, symbol_fold=1,
                             feature_set="long", blend_method="validated",
                             status="evaluated", matured_rows=100, scored_rows=100,
                             paired_days=10, model_auc=.65, model_brier=.20,
                             constant_brier=.25, model_accuracy=.7,
                             constant_accuracy=.5, paired_excess_net=.02,
                             ranking_abstained=False))
    report = pd.DataFrame(rows)
    policy = dict(min_mean_auc=.55, min_folds_auc_above_0_5_frac=.8,
                  max_brier_vs_baseline_ratio=.99, min_cost_adj_excess=.0,
                  min_matured_coverage=.95, min_paired_days_per_fold=5,
                  expected_folds=report[["horizon", "symbol_fold", "quarter"]].to_dict("records"))
    path = tmp_path / "synthetic_policy.json"
    path.write_text(json.dumps(policy), encoding="utf-8")
    return report, path


def check(report, path):
    return review(report, feature_set="long", blend_method="validated", policy_path=path)


def test_complete_synthetic_report_can_pass_metrics_but_never_release(tmp_path):
    report, policy = fixture(tmp_path)
    result = check(report, policy)
    assert result["performance_checks_pass"]
    assert not result["release_authorized"]


@pytest.mark.parametrize("damage", ["pending", "undefined_auc", "undefined_excess",
                                  "abstention", "missing_fold", "negative_excess",
                                  "poor_brier", "invalid_count", "missing_policy",
                                  "insufficient_coverage", "zero_paired_days"])
def test_missing_or_bad_evidence_cannot_pass(tmp_path, damage):
    report, policy = fixture(tmp_path)
    if damage == "pending":
        report.loc[0, "status"] = "pending"
    elif damage == "undefined_auc":
        report.loc[0, "model_auc"] = np.nan
    elif damage == "undefined_excess":
        report.loc[0, "paired_excess_net"] = np.nan
    elif damage == "abstention":
        report.loc[0, "ranking_abstained"] = True
    elif damage == "missing_fold":
        report = report.iloc[1:]
    elif damage == "negative_excess":
        report.loc[0:1, "paired_excess_net"] = -.02
    elif damage == "poor_brier":
        report.loc[0:1, "model_brier"] = .3
    elif damage == "invalid_count":
        report.loc[0, "matured_rows"] = 101
    elif damage == "missing_policy":
        policy = None
    elif damage == "insufficient_coverage":
        report.loc[0, "scored_rows"] = 200
    else:
        report.loc[0, "paired_days"] = 0
    result = check(report, policy)
    assert not result["performance_checks_pass"]
    assert not result["release_authorized"]
    assert result["horizons"]["20"]["hold_reasons"]
    json.dumps(result, allow_nan=False)


def test_duplicate_fold_rejected(tmp_path):
    report, policy = fixture(tmp_path)
    with pytest.raises(ValueError, match="Duplicate"):
        check(pd.concat([report, report.iloc[:1]]), policy)


@pytest.mark.parametrize("field,value", [("min_mean_auc", .5), ("min_mean_auc", float("nan")),
                                          ("max_brier_vs_baseline_ratio", 1),
                                          ("min_paired_days_per_fold", 1.5),
                                          ("min_matured_coverage", True)])
def test_invalid_policy_rejected(tmp_path, field, value):
    report, path = fixture(tmp_path)
    policy = json.loads(path.read_text(encoding="utf-8"))
    policy[field] = value
    path.write_text(json.dumps(policy), encoding="utf-8")
    with pytest.raises(ValueError):
        check(report, path)
