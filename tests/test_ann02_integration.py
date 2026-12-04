"""
tests/test_ann02_integration.py
--------------------------------
Kiểm thử cho Phase F.5 — ANN_02 Validation, Alignment, Provenance & Gold Standard Safeguards.
"""

from __future__ import annotations

from pathlib import Path

from scripts.eval_reviews_nlp import (
    STATUS_PRELIMINARY,
    STATUS_PROVENANCE_UNVERIFIED,
    compare_ann01_ann02_controlled,
    evaluate_ground_truth,
    inspect_annotation_file,
)

ROOT = Path(__file__).resolve().parents[1]
ANN01_PATH = ROOT / "data" / "review_annotation_ann01.csv"
ANN02_PATH = ROOT / "data" / "review_annotation_ann02.csv"


def test_ann02_validation_and_alignment() -> None:
    df2, rep2 = inspect_annotation_file(ANN02_PATH)
    assert rep2["n_total"] == 165
    assert rep2["n_valid_done"] == 165
    assert rep2["n_invalid_format"] == 0
    assert rep2["annotator_ids"] == ["ANN_02"]
    assert len(df2) == 165

    res = compare_ann01_ann02_controlled(ANN01_PATH, ANN02_PATH, provenance_verified=False)
    assert res["n_aligned"] == 165
    assert res["exact_id_match"] is True
    assert res["exact_text_match"] is True

    desc = res["descriptive_agreement"]
    assert desc["sentiment_agree"] == 141
    assert desc["sentiment_disagree"] == 24
    assert desc["topic_set_agree"] == 78
    assert desc["topic_set_disagree"] == 87
    assert desc["distinct_disagreement_cases"] == 99

    assert res["provenance_status"] == STATUS_PROVENANCE_UNVERIFIED
    assert res["is_independent_human_verified"] is False
    assert res["can_promote_to_official_gold_standard"] is False
    assert res["cohens_kappa_published"] is None

    flags = res["cinema_source_flags"]
    assert any(f["stt"] == 76 for f in flags)
    assert len(res["disagreements_df"]) == 99


def test_ann01_historical_baseline_unchanged() -> None:
    res = evaluate_ground_truth(ANN01_PATH)
    assert res["status"] == STATUS_PRELIMINARY
    assert res["is_official_result"] is False
    assert res["n_annotated"] == 165
    assert res["sentiment"]["accuracy"] == 0.7091
    assert res["sentiment"]["macro_f1"] == 0.6239
    assert res["sentiment"]["weighted_f1"] == 0.7176
    assert res["topics"]["micro_f1"] == 0.6228
    assert res["topics"]["macro_f1"] == 0.5471
    assert res["error_analysis"]["total_sentiment_errors"] == 48
