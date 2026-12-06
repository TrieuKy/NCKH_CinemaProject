"""
tests/test_review_hub_and_sync.py
----------------------------------
Kiểm thử cho Phase F.2 (Review Hub filtering/sorting) và Phase F.3 (Controlled Google Maps Review Refresh).
"""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from reviews.sync import (
    _SYNC_LOCK,
    check_sync_readiness,
    filter_reviews_df,
    sync_cinema_reviews,
)


def _sample_reviews_df() -> pd.DataFrame:
    return pd.DataFrame([
        {
            "review_id": "r1",
            "cinema_key": 1,
            "cinema_name": "CGV Landmark 81",
            "rating": 5.0,
            "review_text": "Âm thanh IMAX rất đỉnh, nhân viên thân thiện",
            "published_date": date(2026, 9, 20),
            "sentiment_final": "POSITIVE",
            "topics": ["Phòng chiếu & Âm thanh", "Thái độ phục vụ"],
            "topics_str": "Phòng chiếu & Âm thanh, Thái độ phục vụ",
            "is_processed": True,
        },
        {
            "review_id": "r2",
            "cinema_key": 1,
            "cinema_name": "CGV Landmark 81",
            "rating": 2.0,
            "review_text": "Xếp hàng mua bắp nước quá lâu, quầy ít nhân viên",
            "published_date": date(2026, 9, 25),
            "sentiment_final": "NEGATIVE",
            "topics": ["Hàng chờ & Bắp nước", "Thái độ phục vụ"],
            "topics_str": "Hàng chờ & Bắp nước, Thái độ phục vụ",
            "is_processed": True,
        },
        {
            "review_id": "r3",
            "cinema_key": 2,
            "cinema_name": "CGV Vincom Đồng Khởi",
            "rating": 3.0,
            "review_text": "Giá vé hơi cao nhưng phòng sạch",
            "published_date": date(2026, 9, 10),
            "sentiment_final": "NEUTRAL",
            "topics": ["Giá cả & Vé", "Vệ sinh"],
            "topics_str": "Giá cả & Vé, Vệ sinh",
            "is_processed": False,
        },
    ])


def test_filter_reviews_search_and_sort() -> None:
    df = _sample_reviews_df()
    res = filter_reviews_df(df, search_text="bắp nước", cinema_key=1)
    assert len(res) == 1
    assert res.iloc[0]["review_id"] == "r2"

    newest = filter_reviews_df(df, cinema_key=1, sort_order="newest")
    assert newest["review_id"].tolist() == ["r2", "r1"]

    oldest = filter_reviews_df(df, cinema_key=1, sort_order="oldest")
    assert oldest["review_id"].tolist() == ["r1", "r2"]


def test_filter_reviews_date_star_sentiment_topic() -> None:
    df = _sample_reviews_df()
    res = filter_reviews_df(
        df,
        start_date=date(2026, 9, 15),
        end_date=date(2026, 9, 30),
        star_ratings=[5],
        sentiments=["POSITIVE"],
        topics=["Phòng chiếu & Âm thanh"],
    )
    assert len(res) == 1
    assert res.iloc[0]["review_id"] == "r1"


def test_sync_permission_and_confirmation_guards() -> None:
    mock_eng = MagicMock()
    with pytest.raises(PermissionError):
        sync_cinema_reviews(mock_eng, cinema_key=1, confirmed=True, user_role="STAFF")

    with pytest.raises(ValueError):
        sync_cinema_reviews(mock_eng, cinema_key=1, confirmed=False, user_role="MANAGER")


def test_check_sync_readiness_inactive_and_token_redaction(monkeypatch) -> None:
    mock_eng = MagicMock()
    monkeypatch.setenv("APIFY_TOKEN", "secret_apify_tok_12345")

    with patch("reviews.sync.get_cinema_crawl_config", return_value={
        "cinema_key": 2,
        "cinema_id": "CN02",
        "cinema_name": "CGV Vincom Đồng Khởi",
        "is_active": False,
        "google_place_id": None,
        "maps_url": None,
        "expected_keywords": ["dong khoi", "vincom"],
    }):
        info = check_sync_readiness(mock_eng, cinema_key=2)
        assert info["ready"] is False
        assert "is_active=FALSE" in info["reason"]
        assert "secret_apify_tok_12345" not in str(info)


def test_sync_cinema_reviews_success_and_error_redaction(monkeypatch) -> None:
    mock_eng = MagicMock()
    monkeypatch.setenv("APIFY_TOKEN", "secret_apify_tok_12345")
    cfg = {
        "cinema_key": 1,
        "cinema_id": "CN01",
        "cinema_name": "CGV Landmark 81",
        "is_active": True,
        "google_place_id": "ChIJ_test",
        "maps_url": "https://maps.google.com/?q=test",
        "expected_keywords": ["landmark", "81"],
    }

    with (
        patch("reviews.sync.get_cinema_crawl_config", autospec=True, return_value=cfg),
        patch("reviews.sync.fetch_reviews_apify", autospec=True, return_value={
            "status": "SUCCESS",
            "cinema_key": 1,
            "cinema_id": "CN01",
            "actor_name": "compass/google-maps-reviews-scraper",
            "reviews": [{"review_id": "new_1", "rating": 5, "review_text": "Tốt", "published_at": "2026-10-01"}],
            "apify_run_id": "run_1",
            "dataset_id": "ds_1",
        }) as mock_fetch,
        patch("reviews.sync.ingest", autospec=True, return_value={"import_id": 1, "rows_total": 1, "rows_new": 1, "rows_dup": 0, "rows_skipped": 0}) as mock_ingest,
        patch("reviews.sync.process_unanalyzed", autospec=True, return_value=1),
    ):
        res = sync_cinema_reviews(mock_eng, cinema_key=1, limit=50, confirmed=True, user_role="MANAGER")
        assert res["status"] == "OK"
        assert res["rows_fetched"] == 1
        assert res["rows_new"] == 1
        assert res["nlp_processed"] == 1
        assert res["apify_run_id"] == "run_1"
        assert res["dataset_id"] == "ds_1"
        assert res["synced_at"] is not None
        assert "secret_apify_tok_12345" not in str(res)
        mock_fetch.assert_called_once_with(cinema_config=cfg, max_reviews=50, apify_client=None)
        mock_ingest.assert_called_once()

    # Error path: token in exception must be redacted in BOTH return value and logs
    with (
        patch("reviews.sync.get_cinema_crawl_config", autospec=True, return_value=cfg),
        patch("reviews.sync.fetch_reviews_apify", autospec=True, side_effect=RuntimeError("Auth failed for secret_apify_tok_12345")),
    ):
        err_res = sync_cinema_reviews(mock_eng, cinema_key=1, limit=50, confirmed=True, user_role="MANAGER")
        assert err_res["status"] == "ERROR"
        assert err_res["synced_at"] is None
        assert "secret_apify_tok_12345" not in err_res["message"]
        assert "***" in err_res["message"]


def test_sync_concurrent_run_blocked(monkeypatch) -> None:
    mock_eng = MagicMock()
    monkeypatch.setenv("APIFY_TOKEN", "tok_test")
    cfg = {
        "cinema_key": 1,
        "cinema_id": "CN01",
        "cinema_name": "CGV Landmark 81",
        "is_active": True,
        "google_place_id": "ChIJ_test",
        "maps_url": None,
        "expected_keywords": ["landmark"],
    }
    assert _SYNC_LOCK.acquire(blocking=False)
    try:
        with patch("reviews.sync.get_cinema_crawl_config", return_value=cfg):
            res = sync_cinema_reviews(mock_eng, cinema_key=1, limit=20, confirmed=True, user_role="MANAGER")
            assert res["status"] == "CONCURRENT_RUN_BLOCKED"
    finally:
        _SYNC_LOCK.release()
