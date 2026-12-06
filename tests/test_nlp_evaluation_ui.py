"""
tests/test_nlp_evaluation_ui.py
-------------------------------
Unit & integration tests cho Stage B (Shared UI) và Stage C (7_NLP_Model_Evaluation.py).
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.ui.auth import clear_sensitive_session_state
from app.ui.components import badge, dataframe_to_safe_csv, sanitize_csv_cell
from scripts.eval_reviews_nlp import (
    STATUS_PRELIMINARY,
    compute_row_level_predictions,
    evaluate_ground_truth,
    inspect_annotation_file,
)


def test_csv_formula_injection_sanitization() -> None:
    assert sanitize_csv_cell("=CMD()") == "'=CMD()"
    assert sanitize_csv_cell("+1+1") == "'+1+1"
    assert sanitize_csv_cell("-2+3") == "'-2+3"
    assert sanitize_csv_cell("@SUM(A1)") == "'@SUM(A1)"
    assert sanitize_csv_cell("Bình thường") == "Bình thường"

    df = pd.DataFrame([{"review_id": "R1", "review_text": "=HYPERLINK(\"http://x\")"}])
    csv_text = dataframe_to_safe_csv(df).decode("utf-8-sig")
    assert "'=HYPERLINK" in csv_text


def test_compute_row_level_predictions_consistent_with_evaluate(tmp_path: Path) -> None:
    csv_path = tmp_path / "ann01_bom.csv"
    content = (
        "\ufeffreview_id,review_text,human_sentiment,human_topics,annotator_id,annotation_status\n"
        'R01,"Phòng chiếu sạch sẽ,\nâm thanh rất tốt",POSITIVE,Phòng chiếu & Âm thanh,ANN_01,DONE\n'
        'R02,"Phim không tệ nhưng chờ vé hơi lâu",NEUTRAL,Hàng chờ & Bắp nước;Giá cả & Vé,ANN_01,DONE\n'
        'R03,"Ok",NEUTRAL,Khác,ANN_01,DONE\n'
    )
    csv_path.write_text(content, encoding="utf-8")

    res = evaluate_ground_truth(csv_path=csv_path)
    assert res["status"] == STATUS_PRELIMINARY
    assert res["is_official_result"] is False
    assert res["n_total"] == 3
    assert res["n_annotated"] == 3
    assert "row_predictions" in res
    assert len(res["row_predictions"]) == 3

    n_err_rows = sum(1 for r in res["row_predictions"] if not r["is_correct"])
    assert n_err_rows == res["error_analysis"]["total_sentiment_errors"]

    df_norm, _ = inspect_annotation_file(csv_path)
    row_df = compute_row_level_predictions(df_norm, "human_sentiment", "human_topics_list")
    assert len(row_df) == 3
    assert bool(row_df.loc[row_df["review_id"] == "R02", "is_multi_topic"].iloc[0]) is True
    assert bool(row_df.loc[row_df["review_id"] == "R03", "is_short_text"].iloc[0]) is True


def test_leakage_column_rejected(tmp_path: Path) -> None:
    bad_csv = tmp_path / "leak.csv"
    bad_csv.write_text(
        "review_id,review_text,human_sentiment,human_topics,annotator_id,annotation_status,rating\n"
        "R1,Hay lam,POSITIVE,Khác,ANN_01,DONE,5\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="rò rỉ"):
        inspect_annotation_file(bad_csv)


def test_staff_denied_on_nlp_evaluation_page() -> None:
    staff = {
        "user_id": "u-staff",
        "username": "staff_cn01",
        "role": "STAFF",
        "cinema_key": 1,
        "login_time": datetime.now(),
    }
    at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app/main.py"), default_timeout=20)
    at.session_state["logged_in"] = True
    at.session_state["user"] = staff
    at.session_state["login_time"] = staff["login_time"]
    at.run()
    at.switch_page("pages/7_NLP_Model_Evaluation.py").run()
    assert not at.exception
    assert len(at.error) >= 1
    assert "không có quyền" in at.error[0].value.lower()


def test_manager_can_open_nlp_evaluation_and_render_results() -> None:
    mgr = {
        "user_id": "u-mgr",
        "username": "mgr_01",
        "role": "MANAGER",
        "cinema_key": None,
        "login_time": datetime.now(),
    }
    at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app/main.py"), default_timeout=20)
    at.session_state["logged_in"] = True
    at.session_state["user"] = mgr
    at.session_state["login_time"] = mgr["login_time"]
    at.run()
    at.switch_page("pages/7_NLP_Model_Evaluation.py").run()
    assert not at.exception
    assert len(at.error) == 0
    assert len(at.tabs) == 6


def test_safe_rendering_html_escaping_and_unverified_cinema_scope(tmp_path: Path) -> None:
    # 1. badge() escapes HTML special characters
    b_html = badge('<script>alert("xss")</script>', level="warning")
    assert "<script>" not in b_html
    assert "&lt;script&gt;" in b_html

    # 2. Uploaded CSV with markup-like filename string and HTML/Markdown in review_text
    xss_csv = tmp_path / "xss_test_cn02.csv"
    xss_csv.write_text(
        "review_id,review_text,human_sentiment,human_topics,annotator_id,annotation_status\n"
        'R_XSS,"<script>alert(1)</script> **bold** # heading",NEGATIVE,Phòng chiếu & Âm thanh,ANN_01,DONE\n',
        encoding="utf-8",
    )
    res = evaluate_ground_truth(csv_path=xss_csv)

    mgr = {
        "user_id": "u-mgr",
        "username": "mgr_01",
        "role": "MANAGER",
        "cinema_key": None,
        "login_time": datetime.now(),
    }
    at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app/main.py"), default_timeout=20)
    at.session_state["logged_in"] = True
    at.session_state["user"] = mgr
    at.session_state["login_time"] = mgr["login_time"]
    at.session_state["nlp_eval_result"] = res
    at.session_state["nlp_eval_filename"] = "<img src=x onerror=alert(1)>_cn02.csv"
    at.session_state["nlp_eval_timestamp"] = "2026-12-04 14:23:00"
    at.run()
    at.switch_page("pages/7_NLP_Model_Evaluation.py").run()
    assert not at.exception

    all_md = "\n".join(m.value for m in at.markdown)
    assert "<img src=x onerror=alert(1)>" not in all_md
    assert "&lt;img src=x onerror=alert(1)&gt;" in all_md
    assert "Chưa xác minh (schema 6 cột không có cinema_key)" in all_md
    assert "<script>alert(1)</script>" not in all_md
    assert any("<script>alert(1)</script>" in t.value for t in at.text)


def test_review_analytics_scientific_warning_and_role_isolation() -> None:
    for role, ckey in [("MANAGER", None), ("STAFF", 1)]:
        at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app/main.py"), default_timeout=20)
        at.session_state["logged_in"] = True
        at.session_state["user"] = {
            "user_id": f"u-{role}",
            "username": f"user_{role.lower()}",
            "role": role,
            "cinema_key": ckey,
            "login_time": datetime.now(),
        }
        at.session_state["login_time"] = datetime.now()
        at.run()
        at.switch_page("pages/4_Review_Analytics.py").run()
        assert not at.exception
        all_md = "\n".join(m.value for m in at.markdown)
        assert "ANN_01" in all_md
        assert "165/165" in all_md
        assert "0.7091" in all_md
        assert "0.6239" in all_md
        assert "0.6228" in all_md
        assert "PRELIMINARY_EVALUATION" in all_md
        assert "is_official_result = False" in all_md
        assert "chưa hoàn thành" not in all_md.lower()
        assert "chưa có human ground truth" not in all_md.lower()


def test_nlp_overview_displays_real_annotator_id_not_na(tmp_path) -> None:
    """E.1.2: Trang NLP Overview hiển thị đúng annotator_id thực tế thay vì N/A."""
    custom_csv = tmp_path / "custom_ann.csv"
    custom_csv.write_text(
        "review_id,review_text,human_sentiment,human_topics,annotator_id,annotation_status\n"
        'R_1,"Phòng chiếu sạch sẽ, âm thanh rất hay",POSITIVE,Phòng chiếu & Âm thanh,ANN_99,DONE\n',
        encoding="utf-8",
    )
    res = evaluate_ground_truth(csv_path=custom_csv)
    assert res["quality_report"]["annotator_ids"] == ["ANN_99"]

    mgr = {
        "user_id": "u-mgr",
        "username": "mgr_01",
        "role": "MANAGER",
        "cinema_key": None,
        "login_time": datetime.now(),
    }
    at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app/main.py"), default_timeout=20)
    at.session_state["logged_in"] = True
    at.session_state["user"] = mgr
    at.session_state["login_time"] = mgr["login_time"]
    at.session_state["nlp_eval_result"] = res
    at.session_state["nlp_eval_filename"] = "custom_ann.csv"
    at.session_state["nlp_eval_timestamp"] = "2026-12-04 15:00:00"
    at.run()
    at.switch_page("pages/7_NLP_Model_Evaluation.py").run()
    assert not at.exception

    all_md = "\n".join(m.value for m in at.markdown)
    assert "ANN_99" in all_md
    assert "Người gán nhãn: <strong>N/A</strong>" not in all_md


def test_notice_banners_across_business_pages_have_no_raw_markdown() -> None:
    """E.1.1: Không có chuỗi Markdown **...** hoặc `...` thô trong các lệnh gọi notice() của app/."""
    import ast
    from pathlib import Path

    bad_calls: list[tuple[str, int]] = []
    for p in Path("app").rglob("*.py"):
        txt = p.read_text(encoding="utf-8")
        tree = ast.parse(txt)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "notice":
                src = ast.get_source_segment(txt, node) or ""
                if "**" in src or "`" in src:
                    bad_calls.append((str(p), node.lineno))
    assert bad_calls == [], f"Phát hiện Markdown thô trong notice(): {bad_calls}"

    # Kiểm tra runtime render trên các trang đại diện (KPI, RFM, DSS, What-If)
    mgr = {
        "user_id": "u-mgr",
        "username": "mgr_01",
        "role": "MANAGER",
        "cinema_key": None,
        "login_time": datetime.now(),
    }
    for page in [
        "pages/1_KPI_Dashboard.py",
        "pages/2_RFM_Segmentation.py",
        "pages/5_DSS_Dashboard.py",
        "pages/6_What_If_Analysis.py",
    ]:
        at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app/main.py"), default_timeout=20)
        at.session_state["logged_in"] = True
        at.session_state["user"] = mgr
        at.session_state["login_time"] = mgr["login_time"]
        at.run()
        at.switch_page(page).run()
        assert not at.exception, f"Lỗi khi mở {page}: {at.exception}"
        notice_mds = [m.value for m in at.markdown if 'class="notice-box' in m.value]
        for nm in notice_mds:
            assert "**" not in nm, f"Còn ký tự ** thô trong notice của {page}: {nm}"
            assert "`" not in nm, f"Còn ký tự ` thô trong notice của {page}: {nm}"
