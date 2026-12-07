"""
tests/test_gmaps_sync_integration.py
------------------------------------
Integration tests for the Google Maps review sync contract:
sync_cinema_reviews -> fetch_reviews_apify -> ingest -> process_unanalyzed.

Uses a simulated ApifyClient at the external network boundary (NO billable API calls)
and exercises real PostgreSQL persistence + cleanup, token log redaction (caplog),
missing-text normalization, and safe source link rendering.
"""

from __future__ import annotations

import logging
import uuid
from datetime import date
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import text

from etl.db import get_engine
from reviews.sync import (
    MISSING_REVIEW_TEXT_FALLBACK,
    _SYNC_LOCK,
    build_safe_review_source_link,
    check_sync_readiness,
    filter_reviews_df,
    normalize_review_text,
    sanitize_error_message,
    sync_cinema_reviews,
)


class FakeDatasetItems:
    def __init__(self, items):
        self.items = items


class FakeDataset:
    def __init__(self, items):
        self._items = items

    def list_items(self):
        return FakeDatasetItems(self._items)


class FakeActor:
    """Mirrors real apify-client 3.6.0 ActorClient.call(run_input=..., run_timeout=...) signature."""

    def __init__(self, run_id: str, dataset_id: str, error: Exception | None = None):
        self._run_id = run_id
        self._dataset_id = dataset_id
        self._error = error
        self.last_run_input = None
        self.last_run_timeout = None

    def call(self, *, run_input=None, run_timeout=None):
        self.last_run_input = run_input
        self.last_run_timeout = run_timeout
        if self._error is not None:
            raise self._error
        return {"id": self._run_id, "defaultDatasetId": self._dataset_id}


class FakeApifyClient:
    """Simulated ApifyClient at the external network boundary (zero billable calls)."""

    def __init__(self, items, run_id="fake_run_001", dataset_id="fake_ds_001", error: Exception | None = None):
        self.actor_obj = FakeActor(run_id=run_id, dataset_id=dataset_id, error=error)
        self.dataset_obj = FakeDataset(items)
        self.requested_actor_id = None
        self.requested_dataset_id = None

    def actor(self, actor_id: str):
        self.requested_actor_id = actor_id
        return self.actor_obj

    def dataset(self, dataset_id: str):
        self.requested_dataset_id = dataset_id
        return self.dataset_obj


@pytest.fixture()
def pg_test_prefix():
    engine = get_engine()
    prefix = f"sync_f8_{uuid.uuid4().hex[:8]}_"
    yield engine, prefix
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM cinema_dw.review_nlp WHERE review_id LIKE :p"),
            {"p": f"{prefix}%"},
        )
        conn.execute(
            text("DELETE FROM cinema_dw.review_raw WHERE review_id LIKE :p"),
            {"p": f"{prefix}%"},
        )
        conn.execute(
            text("DELETE FROM cinema_dw.review_import_log WHERE apify_run_id LIKE :p"),
            {"p": f"{prefix}%"},
        )


def test_full_sync_chain_end_to_end_and_dedup(pg_test_prefix, monkeypatch) -> None:
    engine, prefix = pg_test_prefix
    monkeypatch.setenv("APIFY_TOKEN", "apify_api_fake_token_for_test_only")

    run_id = f"{prefix}run1"
    ds_id = f"{prefix}ds1"
    raw_items = [
        {
            "title": "CGV Vincom Center Landmark 81",
            "address": "720A Điện Biên Phủ, Bình Thạnh",
            "reviewId": f"{prefix}rev_text",
            "stars": 5.0,
            "text": "Âm thanh IMAX cực kỳ sống động, nhân viên nhiệt tình!",
            "publishedAtDate": "2026-10-05T10:00:00.000Z",
            "likesCount": 4,
            "language": "vi",
        },
        {
            "title": "CGV Vincom Center Landmark 81",
            "address": "720A Điện Biên Phủ, Bình Thạnh",
            "reviewId": f"{prefix}rev_star_only",
            "stars": 5.0,
            "text": None,
            "publishedAtDate": "2026-10-04T09:00:00.000Z",
            "likesCount": 0,
            "language": "vi",
        },
    ]

    fake_client = FakeApifyClient(raw_items, run_id=run_id, dataset_id=ds_id)
    res1 = sync_cinema_reviews(
        engine=engine,
        cinema_key=1,
        limit=20,
        confirmed=True,
        user_role="MANAGER",
        apify_client=fake_client,
    )

    assert res1["status"] == "OK"
    assert res1["rows_fetched"] == 2
    assert res1["rows_new"] == 2
    assert res1["rows_dup"] == 0
    assert res1["rows_skipped"] == 0
    assert res1["nlp_processed"] >= 2
    assert res1["apify_run_id"] == run_id
    assert res1["dataset_id"] == ds_id
    assert res1["synced_at"] is not None
    assert fake_client.actor_obj.last_run_input["maxReviews"] == 20

    # Verify DB state: review_raw + review_nlp + review_import_log
    with engine.connect() as conn:
        raw_rows = conn.execute(
            text(
                "SELECT review_id, is_processed, review_text FROM cinema_dw.review_raw "
                "WHERE review_id LIKE :p ORDER BY review_id"
            ),
            {"p": f"{prefix}%"},
        ).fetchall()
        assert len(raw_rows) == 2
        assert all(bool(r[1]) is True for r in raw_rows)

        log_row = conn.execute(
            text(
                "SELECT apify_run_id, dataset_id, rows_new, rows_dup, rows_skipped "
                "FROM cinema_dw.review_import_log WHERE apify_run_id = :rid"
            ),
            {"rid": run_id},
        ).fetchone()
        assert log_row is not None
        assert log_row[0] == run_id
        assert log_row[1] == ds_id
        assert log_row[2] == 2

    # Second run with identical payload -> deduplicated, no new duplicates
    run_id_2 = f"{prefix}run2"
    fake_client_2 = FakeApifyClient(raw_items, run_id=run_id_2, dataset_id=ds_id)
    res2 = sync_cinema_reviews(
        engine=engine,
        cinema_key=1,
        limit=20,
        confirmed=True,
        user_role="MANAGER",
        apify_client=fake_client_2,
    )
    assert res2["status"] == "OK"
    assert res2["rows_fetched"] == 2
    assert res2["rows_new"] == 0
    assert res2["rows_dup"] == 2
    assert res2["rows_skipped"] == 0


def test_token_never_leaks_to_logs_or_return_value(pg_test_prefix, monkeypatch, caplog) -> None:
    engine, _ = pg_test_prefix
    fake_token = "apify_api_SUPER_SECRET_TOKEN_99999"
    monkeypatch.setenv("APIFY_TOKEN", fake_token)

    failing_client = FakeApifyClient(
        [],
        error=RuntimeError(
            f"HTTP 401 Unauthorized calling https://api.apify.com/v2/acts?token={fake_token} "
            f"with Bearer {fake_token}"
        ),
    )

    with caplog.at_level(logging.DEBUG, logger="reviews.sync"):
        res = sync_cinema_reviews(
            engine=engine,
            cinema_key=1,
            limit=10,
            confirmed=True,
            user_role="MANAGER",
            apify_client=failing_client,
        )

    assert res["status"] == "ERROR"
    assert res["synced_at"] is None
    assert res["attempted_at"] is not None
    assert fake_token not in res["message"]
    assert fake_token not in str(res)
    assert "***" in res["message"]
    assert fake_token not in caplog.text
    assert "RuntimeError" in caplog.text


def test_missing_token_and_invalid_cinema_config(monkeypatch) -> None:
    engine = get_engine()
    monkeypatch.setenv("APIFY_TOKEN", "")

    readiness_missing_tok = check_sync_readiness(engine, cinema_key=1, limit=20)
    assert readiness_missing_tok["ready"] is False
    assert "APIFY_TOKEN" in readiness_missing_tok["reason"]

    readiness_invalid_cinema = check_sync_readiness(engine, cinema_key=99999, limit=20)
    assert readiness_invalid_cinema["ready"] is False
    assert "99999" in readiness_invalid_cinema["reason"]


def test_partial_status_when_nlp_fails_after_ingest(monkeypatch) -> None:
    mock_eng = MagicMock()
    monkeypatch.setenv("APIFY_TOKEN", "apify_api_tok_partial")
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
            "apify_run_id": "run_partial",
            "dataset_id": "ds_partial",
            "reviews": [{"review_id": "r1", "rating": 5.0, "review_text": "Tốt", "published_at": "2026-10-05"}],
        }),
        patch("reviews.sync.ingest", autospec=True, return_value={"import_id": 10, "rows_total": 1, "rows_new": 1, "rows_dup": 0, "rows_skipped": 0}),
        patch("reviews.sync.process_unanalyzed", autospec=True, side_effect=RuntimeError("NLP DB timeout")),
    ):
        res = sync_cinema_reviews(mock_eng, cinema_key=1, limit=10, confirmed=True, user_role="MANAGER")
        assert res["status"] == "PARTIAL"
        assert res["rows_new"] == 1
        assert res["nlp_processed"] == 0
        assert res["synced_at"] is not None


def test_normalize_review_text_handles_nan_and_preserves_real_text() -> None:
    assert normalize_review_text(None) == ""
    assert normalize_review_text(np.nan) == ""
    assert normalize_review_text(float("nan")) == ""
    assert normalize_review_text(pd.NA) == ""
    assert normalize_review_text("") == ""
    assert normalize_review_text("   \t\n ") == ""
    assert normalize_review_text("nan") == ""
    assert normalize_review_text("NaN") == ""
    assert normalize_review_text("null") == ""
    assert normalize_review_text("NULL") == ""
    assert normalize_review_text("Rạp sạch, âm thanh tốt!") == "Rạp sạch, âm thanh tốt!"
    assert MISSING_REVIEW_TEXT_FALLBACK == "Khách hàng chỉ chấm sao, không viết nhận xét."

    # Filtering for "nan" must NOT match missing-text reviews
    df = pd.DataFrame([
        {"review_id": "1", "cinema_key": 1, "review_text": np.nan, "published_date": date(2026, 10, 4)},
        {"review_id": "2", "cinema_key": 1, "review_text": "nan", "published_date": date(2026, 10, 4)},
        {"review_id": "3", "cinema_key": 1, "review_text": "Ghế ngồi êm", "published_date": date(2026, 10, 5)},
    ])
    assert filter_reviews_df(df, search_text="nan").empty
    assert len(filter_reviews_df(df, search_text="Ghế")) == 1


def test_build_safe_review_source_link_accuracy_and_safety() -> None:
    # Cinema-level URL only -> label must explicitly say cinema
    cinema_only = build_safe_review_source_link(
        review_url=None,
        cinema_maps_url="https://www.google.com/maps/place/CGV+Landmark+81",
    )
    assert cinema_only is not None
    assert cinema_only[0] == "Xem rạp trên Google Maps ↗"

    # Genuine review-level URL -> label says original review
    review_level = build_safe_review_source_link(
        review_url="https://www.google.com/maps/reviews/data=!4m8!14m7!1m6",
        cinema_maps_url="https://www.google.com/maps/place/CGV+Landmark+81",
    )
    assert review_level is not None
    assert review_level[0] == "Xem đánh giá gốc ↗"

    # Unsafe URLs rejected
    assert build_safe_review_source_link(review_url="javascript:alert(1)", cinema_maps_url=None) is None


def test_crawler_matches_real_apify_actor_client_signature() -> None:
    """Verify _call_actor_compat matches the real installed apify-client ActorClient.call signature."""
    import inspect
    from datetime import timedelta
    from apify_client import ApifyClient
    from reviews.crawler import _call_actor_compat

    real_actor = ApifyClient("dummy_token_for_sig_check").actor("dummy/actor")
    real_sig = inspect.signature(real_actor.call)
    assert "run_timeout" in real_sig.parameters
    assert "timeout_secs" not in real_sig.parameters

    # Bind _call_actor_compat's resolved kwargs against the real ActorClient.call signature
    fake = FakeActor("r1", "d1")
    _call_actor_compat(fake, run_input={"placeIds": ["x"]}, timeout_secs=120)
    assert fake.last_run_timeout == timedelta(seconds=120)

    bound = real_sig.bind_partial(run_input={"placeIds": ["x"]}, run_timeout=fake.last_run_timeout)
    assert bound.arguments["run_timeout"] == timedelta(seconds=120)


def test_sync_error_categories_no_token_network_and_no_new_reviews(pg_test_prefix, monkeypatch) -> None:
    engine, _ = pg_test_prefix

    # 1. Missing token -> BLOCKED + NO_TOKEN
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    res_no_tok = sync_cinema_reviews(engine, cinema_key=1, confirmed=True, user_role="MANAGER")
    assert res_no_tok["status"] == "BLOCKED"
    assert res_no_tok["error_category"] == "NO_TOKEN"

    # 2. Network error -> ERROR + NETWORK_ERROR
    monkeypatch.setenv("APIFY_TOKEN", "apify_api_fake_token")
    net_client = FakeApifyClient([], error=ConnectionError("Connection timed out to api.apify.com"))
    res_net = sync_cinema_reviews(
        engine, cinema_key=1, confirmed=True, user_role="MANAGER", apify_client=net_client
    )
    assert res_net["status"] == "ERROR"
    assert res_net["error_category"] == "NETWORK_ERROR"

    # 3. Empty dataset -> OK + NO_NEW_REVIEWS
    empty_client = FakeApifyClient([])
    res_empty = sync_cinema_reviews(
        engine, cinema_key=1, confirmed=True, user_role="MANAGER", apify_client=empty_client
    )
    assert res_empty["status"] == "OK"
    assert res_empty["error_category"] == "NO_NEW_REVIEWS"
    assert res_empty["rows_new"] == 0
    assert build_safe_review_source_link(review_url="https://evil.com/a b", cinema_maps_url=None) is None
    assert sanitize_error_message("Bearer abc123secret") == "Bearer ***"
