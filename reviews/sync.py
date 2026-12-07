"""
reviews/sync.py
---------------
Dịch vụ đồng bộ đánh giá Google Maps có kiểm soát (MANAGER-only)
và tiện ích lọc/tìm kiếm/hiển thị đánh giá cho Review Hub.

Bảo mật & toàn vẹn:
- Chỉ MANAGER được phép đồng bộ.
- Yêu cầu xác nhận tường minh trước khi gọi Apify (tránh tốn phí ngoài ý muốn).
- Không bao giờ để lộ APIFY_TOKEN trong UI, log hoặc giá trị trả về.
- Chống chạy trùng lặp đồng thời bằng `_SYNC_LOCK` (`threading.Lock` nội tiến trình):
  chỉ bảo vệ các luồng trong cùng một tiến trình Python/Streamlit, không đồng bộ
  giữa nhiều tiến trình OS hoặc nhiều container độc lập.
- Bảo toàn dữ liệu cũ khi đồng bộ thất bại; không tự bịa review cho CN02/CN03.
"""

from __future__ import annotations

import logging
import os
import re
import threading
from datetime import date, datetime
from typing import Any, Dict, Optional, Sequence, Tuple
from urllib.parse import urlparse

import pandas as pd
from sqlalchemy.engine import Engine

from reviews.analyze import process_unanalyzed
from reviews.crawler import ACTOR_ID, fetch_reviews_apify, get_cinema_crawl_config
from reviews.ingest import SOURCE_APIFY, ingest

logger = logging.getLogger("reviews.sync")

# In-process concurrency lock: prevents overlapping sync runs within the same
# Python/Streamlit worker process. Does NOT coordinate across multiple OS processes.
_SYNC_LOCK = threading.Lock()
DEFAULT_SYNC_LIMIT = 50
MAX_UI_SYNC_LIMIT = 200

MISSING_REVIEW_TEXT_FALLBACK = "Khách hàng chỉ chấm sao, không viết nhận xét."
_MISSING_TEXT_ARTIFACTS = {"", "nan", "none", "null", "na", "n/a"}

_TOKEN_PATTERNS = (
    re.compile(r"apify_api_[A-Za-z0-9_-]+"),
    re.compile(r"(?i)(token\s*=\s*)([^&\s'\"`]+)"),
    re.compile(r"(?i)(bearer\s+)([A-Za-z0-9._-]+)"),
    re.compile(r"(?i)(apify_token\s*[=:]\s*)([^\s'\"`]+)"),
)


def normalize_review_text(value: Any) -> str:
    """
    Chuẩn hóa nội dung văn bản đánh giá an toàn:
    - Trả về "" cho None, NaN, numpy.nan, pd.NA, chuỗi rỗng/khoảng trắng,
      hoặc chuỗi rác lịch sử ("nan", "null", "none", "na", "n/a").
    - Bảo toàn nguyên vẹn nội dung nhận xét thật của khách hàng.
    """
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass

    text_val = str(value).strip()
    if text_val.lower() in _MISSING_TEXT_ARTIFACTS:
        return ""
    return text_val


def _sanitize_http_url(raw_url: Any) -> Optional[str]:
    """Kiểm tra và làm sạch URL http/https để tránh chèn Markdown/XSS không an toàn."""
    if raw_url is None:
        return None
    try:
        if pd.isna(raw_url):
            return None
    except (TypeError, ValueError):
        pass

    candidate = str(raw_url).strip()
    if not candidate:
        return None
    if any(ch in candidate for ch in (" ", "\n", "\r", "\t", "<", ">", '"', "'", "[", "]")):
        return None

    parsed = urlparse(candidate)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return None

    return candidate.replace("(", "%28").replace(")", "%29")


def build_safe_review_source_link(
    review_url: Any = None,
    cinema_maps_url: Any = None,
) -> Optional[Tuple[str, str]]:
    """
    Trả về cặp (nhãn hiển thị tiếng Việt, URL an toàn) cho thẻ đánh giá:
    - Chỉ dùng "Xem đánh giá gốc ↗" khi có URL cấp từng đánh giá hợp lệ.
    - Khi chỉ có URL Google Maps của rạp, dùng "Xem rạp trên Google Maps ↗".
    - Không bao giờ tự bịa URL đánh giá từ review_id.
    """
    safe_review = _sanitize_http_url(review_url)
    if safe_review:
        return ("Xem đánh giá gốc ↗", safe_review)

    safe_cinema = _sanitize_http_url(cinema_maps_url)
    if safe_cinema:
        return ("Xem rạp trên Google Maps ↗", safe_cinema)

    return None


def sanitize_error_message(exc_or_msg: BaseException | str) -> str:
    """
    Ẩn hoàn toàn APIFY_TOKEN và các mẫu token/bearer phổ biến khỏi thông báo lỗi
    trước khi ghi log hoặc trả về giao diện.
    """
    msg = str(exc_or_msg or "")
    token_val = os.environ.get("APIFY_TOKEN", "").strip()
    if token_val and token_val in msg:
        msg = msg.replace(token_val, "***")

    for pat in _TOKEN_PATTERNS:
        if pat.groups == 0:
            msg = pat.sub("***", msg)
        else:
            msg = pat.sub(r"\1***", msg)
    return msg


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
        normalized_texts = out["review_text"].apply(normalize_review_text).str.lower()
        out = out[normalized_texts.str.contains(needle, regex=False)]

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
        error_category = "INACTIVE_SOURCE"
    elif not place_id:
        reason = f"Rạp {cfg['cinema_name']} chưa có Google Place ID."
        ready = False
        error_category = "NO_PLACE_ID"
    elif not token_present:
        reason = "Chưa cấu hình biến môi trường APIFY_TOKEN trong .env."
        ready = False
        error_category = "NO_TOKEN"
    else:
        reason = "Sẵn sàng đồng bộ."
        ready = True
        error_category = None

    return {
        "ready": ready,
        "reason": reason,
        "error_category": error_category,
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
    apify_client: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Thực hiện đồng bộ đánh giá mới nhất từ Google Maps (qua Apify) -> ingest -> NLP.
    Fail-closed nếu không phải MANAGER hoặc chưa xác nhận tường minh.
    """
    if str(user_role or "").strip().upper() != "MANAGER":
        raise PermissionError("Chỉ MANAGER mới được phép đồng bộ đánh giá từ Google Maps.")

    if not confirmed:
        raise ValueError("Cần xác nhận tường minh trước khi chạy tác vụ có thể phát sinh chi phí API.")

    attempted_at = datetime.now().isoformat(timespec="seconds")
    bounded_limit = max(1, min(int(limit), MAX_UI_SYNC_LIMIT))
    readiness = check_sync_readiness(engine, cinema_key, limit=bounded_limit)
    if not readiness["ready"]:
        return {
            "status": "BLOCKED",
            "error_category": readiness.get("error_category") or "BLOCKED",
            "message": readiness["reason"],
            "cinema_key": cinema_key,
            "cinema_name": readiness.get("cinema_name"),
            "rows_fetched": 0,
            "rows_new": 0,
            "rows_dup": 0,
            "rows_skipped": 0,
            "nlp_processed": 0,
            "apify_run_id": None,
            "dataset_id": None,
            "attempted_at": attempted_at,
            "synced_at": None,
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
            "apify_run_id": None,
            "dataset_id": None,
            "attempted_at": attempted_at,
            "synced_at": None,
        }

    try:
        cfg = get_cinema_crawl_config(engine, cinema_key)
        assert cfg is not None

        crawl_res = fetch_reviews_apify(
            cinema_config=cfg,
            max_reviews=bounded_limit,
            apify_client=apify_client,
        )

        if crawl_res.get("status") == "SKIPPED_INACTIVE":
            return {
                "status": "BLOCKED",
                "message": crawl_res.get("message") or f"Rạp {cfg['cinema_name']} chưa kích hoạt nguồn Google Maps.",
                "cinema_key": cinema_key,
                "cinema_name": cfg["cinema_name"],
                "rows_fetched": 0,
                "rows_new": 0,
                "rows_dup": 0,
                "rows_skipped": 0,
                "nlp_processed": 0,
                "apify_run_id": None,
                "dataset_id": None,
                "attempted_at": attempted_at,
                "synced_at": None,
            }

        reviews = crawl_res.get("reviews") or []
        apify_run_id = crawl_res.get("apify_run_id")
        dataset_id = crawl_res.get("dataset_id")
        actor_name = crawl_res.get("actor_name") or ACTOR_ID

        ingest_res = ingest(
            engine=engine,
            rows=reviews,
            cinema_key=cinema_key,
            source=SOURCE_APIFY,
            actor_name=actor_name,
            apify_run_id=apify_run_id,
            dataset_id=dataset_id,
        )

        rows_fetched = len(reviews)
        rows_new = int(ingest_res.get("rows_new", 0))
        rows_dup = int(ingest_res.get("rows_dup", 0))
        rows_skipped = int(ingest_res.get("rows_skipped", 0))
        committed_at = datetime.now().isoformat(timespec="seconds")

        try:
            nlp_processed = int(process_unanalyzed(engine))
        except Exception as nlp_exc:
            nlp_err_type = type(nlp_exc).__name__
            safe_nlp_err = sanitize_error_message(nlp_exc)
            logger.error(
                "NLP post-processing failed after review ingest | cinema_key=%s | error_type=%s | detail=%s",
                cinema_key,
                nlp_err_type,
                safe_nlp_err,
            )
            return {
                "status": "PARTIAL",
                "message": (
                    f"Đã lưu dữ liệu đánh giá (Mới: {rows_new}, Trùng: {rows_dup}, Bỏ qua: {rows_skipped}) "
                    f"nhưng bước phân tích NLP gặp lỗi ({nlp_err_type}): {safe_nlp_err}"
                ),
                "cinema_key": cinema_key,
                "cinema_name": cfg["cinema_name"],
                "rows_fetched": rows_fetched,
                "rows_new": rows_new,
                "rows_dup": rows_dup,
                "rows_skipped": rows_skipped,
                "nlp_processed": 0,
                "apify_run_id": apify_run_id,
                "dataset_id": dataset_id,
                "attempted_at": attempted_at,
                "synced_at": committed_at,
            }

        if rows_skipped > 0:
            return {
                "status": "PARTIAL",
                "message": (
                    f"Đồng bộ hoàn tất một phần: có {rows_skipped}/{rows_fetched} bản ghi bị bỏ qua "
                    "do thiếu trường bắt buộc."
                ),
                "cinema_key": cinema_key,
                "cinema_name": cfg["cinema_name"],
                "rows_fetched": rows_fetched,
                "rows_new": rows_new,
                "rows_dup": rows_dup,
                "rows_skipped": rows_skipped,
                "nlp_processed": nlp_processed,
                "apify_run_id": apify_run_id,
                "dataset_id": dataset_id,
                "attempted_at": attempted_at,
                "synced_at": committed_at,
            }

        no_new = (rows_fetched == 0 or rows_new == 0)
        msg_ok = (
            "Đồng bộ hoàn tất: không có đánh giá mới nào (tất cả đã có hoặc rỗng)."
            if no_new
            else "Đồng bộ và xử lý ngôn ngữ tự nhiên hoàn tất."
        )
        return {
            "status": "OK",
            "error_category": "NO_NEW_REVIEWS" if no_new else None,
            "message": msg_ok,
            "cinema_key": cinema_key,
            "cinema_name": cfg["cinema_name"],
            "rows_fetched": rows_fetched,
            "rows_new": rows_new,
            "rows_dup": rows_dup,
            "rows_skipped": rows_skipped,
            "nlp_processed": nlp_processed,
            "apify_run_id": apify_run_id,
            "dataset_id": dataset_id,
            "attempted_at": attempted_at,
            "synced_at": committed_at,
        }
    except Exception as exc:
        err_type = type(exc).__name__
        safe_err = sanitize_error_message(exc)
        low_err = safe_err.lower()
        if any(k in low_err for k in ("connection", "timeout", "timed out", "network", "dns", "ssl", "socket")):
            err_cat = "NETWORK_ERROR"
        else:
            err_cat = "APIFY_ERROR"
        logger.error(
            "Google Maps review sync failed | cinema_key=%s | error_type=%s | category=%s | detail=%s",
            cinema_key,
            err_type,
            err_cat,
            safe_err,
        )
        return {
            "status": "ERROR",
            "error_category": err_cat,
            "message": f"Đồng bộ thất bại (dữ liệu cũ vẫn được giữ nguyên): {safe_err}",
            "cinema_key": cinema_key,
            "cinema_name": readiness.get("cinema_name"),
            "rows_fetched": 0,
            "rows_new": 0,
            "rows_dup": 0,
            "rows_skipped": 0,
            "nlp_processed": 0,
            "apify_run_id": None,
            "dataset_id": None,
            "attempted_at": attempted_at,
            "synced_at": None,
        }
    finally:
        _SYNC_LOCK.release()
