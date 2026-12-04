"""
reviews/sync.py
---------------
Dịch vụ đồng bộ đánh giá Google Maps có kiểm soát (MANAGER-only)
và tiện ích lọc/tìm kiếm đánh giá cho Review Hub.

Bảo mật & toàn vẹn:
- Chỉ MANAGER được phép đồng bộ.
- Yêu cầu xác nhận tường minh trước khi gọi Apify (tránh tốn phí ngoài ý muốn).
- Không bao giờ để lộ APIFY_TOKEN trong UI, log hoặc giá trị trả về.
- Chống chạy trùng lặp đồng thời (in-process lock).
- Bảo toàn dữ liệu cũ khi đồng bộ thất bại; không tự bịa review cho CN02/CN03.
"""

from __future__ import annotations

import logging
import os
import threading
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Sequence

import pandas as pd
from sqlalchemy.engine import Engine

from reviews.analyze import process_unanalyzed
from reviews.crawler import ACTOR_ID, fetch_reviews_apify, get_cinema_crawl_config
from reviews.ingest import SOURCE_APIFY, ingest

logger = logging.getLogger("reviews.sync")

_SYNC_LOCK = threading.Lock()
DEFAULT_SYNC_LIMIT = 50
MAX_UI_SYNC_LIMIT = 200


def filter_reviews_df(
    df: pd.DataFrame,
    search_text: str = "",
    cinema_key: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    star_ratings: Optional[Sequence[int]] = None,
    sentiments: Optional[Sequence[str]] = None,
    topics: Optional[Sequence[str]] = None,
    sort_order: str = "newest",
) -> pd.DataFrame:
    """
    Lọc và sắp xếp DataFrame đánh giá gốc theo các tiêu chí của Tab 1 (Đánh giá gốc).
    Hàm thuần túy (pure function) để dễ kiểm thử đơn vị.
    """
    if df is None or df.empty:
        return pd.DataFrame() if df is None else df.copy()

    out = df.copy()

    if cinema_key is not None and "cinema_key" in out.columns:
        out = out[out["cinema_key"] == cinema_key]

    if start_date is not None and "published_date" in out.columns:
        pub_dates = pd.to_datetime(out["published_date"], errors="coerce").dt.date
        out = out[pub_dates >= start_date]

    if end_date is not None and "published_date" in out.columns:
        pub_dates = pd.to_datetime(out["published_date"], errors="coerce").dt.date
        out = out[pub_dates <= end_date]

    if search_text and search_text.strip() and "review_text" in out.columns:
        needle = search_text.strip().lower()
        out = out[out["review_text"].fillna("").astype(str).str.lower().str.contains(needle, regex=False)]

    if star_ratings is not None and len(star_ratings) > 0 and "rating" in out.columns:
        valid_stars = {int(s) for s in star_ratings}
        ratings_num = pd.to_numeric(out["rating"], errors="coerce")
        out = out[ratings_num.round().isin(valid_stars)]

    if sentiments is not None and len(sentiments) > 0 and "sentiment_final" in out.columns:
        valid_sents = {str(s).strip().upper() for s in sentiments}
        out = out[out["sentiment_final"].fillna("").astype(str).str.upper().isin(valid_sents)]

    if topics is not None and len(topics) > 0:
        valid_topics = {str(t).strip() for t in topics}

        def _has_topic(val: Any) -> bool:
            if isinstance(val, list):
                return any(str(x).strip() in valid_topics for x in val)
            if isinstance(val, str):
                parts = [p.strip() for p in val.replace("{", "").replace("}", "").split(",") if p.strip()]
                return any(p in valid_topics for p in parts)
            return False

        col_name = "topics" if "topics" in out.columns else ("topics_str" if "topics_str" in out.columns else None)
        if col_name:
            out = out[out[col_name].apply(_has_topic)]

    if "published_date" in out.columns:
        asc = str(sort_order).lower() == "oldest"
        out = out.sort_values(by="published_date", ascending=asc, na_position="last")

    return out.reset_index(drop=True)


def check_sync_readiness(
    engine: Engine,
    cinema_key: int,
    limit: int = DEFAULT_SYNC_LIMIT,
) -> Dict[str, Any]:
    """
    Kiểm tra điều kiện trước khi đồng bộ Google Maps:
    - Cấu hình rạp trong review_source + dim_cinema
    - review_source.is_active & google_place_id
    - Biến môi trường APIFY_TOKEN (chỉ kiểm tra có/không, tuyệt đối không trả về giá trị token)
    """
    cfg = get_cinema_crawl_config(engine, cinema_key)
    if not cfg:
        return {
            "ready": False,
            "reason": f"Không tìm thấy cấu hình rạp cho cinema_key={cinema_key}.",
            "cinema_key": cinema_key,
            "cinema_name": f"Rạp #{cinema_key}",
            "is_active": False,
            "google_place_id": None,
            "has_token": False,
            "actor_id": ACTOR_ID,
            "limit": limit,
        }

    token_present = bool(os.environ.get("APIFY_TOKEN", "").strip())
    is_active = bool(cfg.get("is_active"))
    place_id = cfg.get("google_place_id")

    if not is_active:
        reason = f"Rạp {cfg['cinema_name']} chưa kích hoạt nguồn Google Maps (is_active=FALSE)."
        ready = False
    elif not place_id:
        reason = f"Rạp {cfg['cinema_name']} chưa có Google Place ID."
        ready = False
    elif not token_present:
        reason = "Chưa cấu hình biến môi trường APIFY_TOKEN trong .env."
        ready = False
    else:
        reason = "Sẵn sàng đồng bộ."
        ready = True

    return {
        "ready": ready,
        "reason": reason,
        "cinema_key": cfg["cinema_key"],
        "cinema_id": cfg["cinema_id"],
        "cinema_name": cfg["cinema_name"],
        "is_active": is_active,
        "google_place_id": place_id,
        "maps_url": cfg.get("maps_url"),
        "expected_keywords": cfg.get("expected_keywords", []),
        "has_token": token_present,
        "actor_id": ACTOR_ID,
        "limit": max(1, min(int(limit), MAX_UI_SYNC_LIMIT)),
    }


def sync_cinema_reviews(
    engine: Engine,
    cinema_key: int,
    limit: int = DEFAULT_SYNC_LIMIT,
    confirmed: bool = False,
    user_role: str = "STAFF",
) -> Dict[str, Any]:
    """
    Thực hiện đồng bộ đánh giá mới nhất từ Google Maps (qua Apify) -> ingest -> NLP.
    Fail-closed nếu không phải MANAGER hoặc chưa xác nhận tường minh.
    """
    if str(user_role or "").strip().upper() != "MANAGER":
        raise PermissionError("Chỉ MANAGER mới được phép đồng bộ đánh giá từ Google Maps.")

    if not confirmed:
        raise ValueError("Cần xác nhận tường minh trước khi chạy tác vụ có thể phát sinh chi phí API.")

    bounded_limit = max(1, min(int(limit), MAX_UI_SYNC_LIMIT))
    readiness = check_sync_readiness(engine, cinema_key, limit=bounded_limit)
    if not readiness["ready"]:
        return {
            "status": "BLOCKED",
            "message": readiness["reason"],
            "cinema_key": cinema_key,
            "cinema_name": readiness.get("cinema_name"),
            "rows_fetched": 0,
            "rows_new": 0,
            "rows_dup": 0,
            "rows_skipped": 0,
            "nlp_processed": 0,
            "synced_at": datetime.now().isoformat(timespec="seconds"),
        }

    if not _SYNC_LOCK.acquire(blocking=False):
        return {
            "status": "CONCURRENT_RUN_BLOCKED",
            "message": "Đang có một tiến trình đồng bộ khác đang chạy. Vui lòng đợi hoàn tất.",
            "cinema_key": cinema_key,
            "cinema_name": readiness.get("cinema_name"),
            "rows_fetched": 0,
            "rows_new": 0,
            "rows_dup": 0,
            "rows_skipped": 0,
            "nlp_processed": 0,
            "synced_at": datetime.now().isoformat(timespec="seconds"),
        }

    try:
        cfg = get_cinema_crawl_config(engine, cinema_key)
        assert cfg is not None

        crawl_res = fetch_reviews_apify(
            google_place_id=cfg["google_place_id"],
            expected_keywords=cfg.get("expected_keywords") or [],
            limit=bounded_limit,
        )
        rows = crawl_res.get("rows") or []

        ingest_res = ingest(
            engine=engine,
            rows=rows,
            source=SOURCE_APIFY,
            cinema_key=cinema_key,
            actor_name=ACTOR_ID,
            apify_run_id=crawl_res.get("run_id"),
            dataset_id=crawl_res.get("dataset_id"),
            message=f"UI sync (limit={bounded_limit})",
        )

        nlp_processed = process_unanalyzed(engine)

        return {
            "status": "OK",
            "message": "Đồng bộ và xử lý ngôn ngữ tự nhiên hoàn tất.",
            "cinema_key": cinema_key,
            "cinema_name": cfg["cinema_name"],
            "rows_fetched": len(rows),
            "rows_new": int(ingest_res.get("rows_new", 0)),
            "rows_dup": int(ingest_res.get("rows_dup", 0)),
            "rows_skipped": int(ingest_res.get("rows_skipped", 0)),
            "nlp_processed": int(nlp_processed),
            "synced_at": datetime.now().isoformat(timespec="seconds"),
        }
    except Exception as exc:
        logger.exception("Google Maps review sync failed for cinema_key=%s", cinema_key)
        # Không bao giờ để lộ token nếu có trong chuỗi lỗi
        err_msg = str(exc)
        token_val = os.environ.get("APIFY_TOKEN", "").strip()
        if token_val and token_val in err_msg:
            err_msg = err_msg.replace(token_val, "***")
        return {
            "status": "ERROR",
            "message": f"Đồng bộ thất bại (dữ liệu cũ vẫn được giữ nguyên): {err_msg}",
            "cinema_key": cinema_key,
            "cinema_name": readiness.get("cinema_name"),
            "rows_fetched": 0,
            "rows_new": 0,
            "rows_dup": 0,
            "rows_skipped": 0,
            "nlp_processed": 0,
            "synced_at": datetime.now().isoformat(timespec="seconds"),
        }
    finally:
        _SYNC_LOCK.release()
