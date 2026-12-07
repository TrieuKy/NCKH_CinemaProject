-- =============================================================================
-- sql/08_daily_manager_report.sql
-- Migration: Bảng báo cáo cuối ngày của Quản lý rạp & lịch sử chỉnh sửa.
-- Schema: cinema_dw
-- Rollback: sql/08_daily_manager_report_rollback.sql
-- =============================================================================

SET search_path TO cinema_dw, public;

-- 1. Bảng chính: mỗi cặp (cinema_key, report_date) có đúng 1 bản ghi hiện hành
CREATE TABLE IF NOT EXISTS cinema_dw.daily_manager_report (
    report_id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    cinema_key               INTEGER NOT NULL REFERENCES cinema_dw.dim_cinema(cinema_key),
    report_date              DATE NOT NULL,
    admit_target             INTEGER NOT NULL CHECK (admit_target >= 0),
    admit_actual             INTEGER NOT NULL CHECK (admit_actual >= 0),
    bo_net                   NUMERIC(18, 0) NOT NULL CHECK (bo_net >= 0),      -- Đã chuẩn hóa về VND
    co_net                   NUMERIC(18, 0) NOT NULL CHECK (co_net >= 0),      -- Đã chuẩn hóa về VND
    capacity                 INTEGER NOT NULL CHECK (capacity > 0),
    concession_transactions  INTEGER NOT NULL CHECK (concession_transactions >= 0),
    input_currency_unit      VARCHAR(20) NOT NULL DEFAULT 'VND'
                             CHECK (input_currency_unit IN ('VND', 'THOUSAND_VND')),
    notes                    TEXT,
    entered_by               VARCHAR(100) NOT NULL,
    entered_by_user_id       UUID REFERENCES cinema_dw.app_user(user_id),
    status                   VARCHAR(20) NOT NULL DEFAULT 'SAVED'
                             CHECK (status IN ('SAVED', 'UPDATED')),
    revision_no              INTEGER NOT NULL DEFAULT 1 CHECK (revision_no >= 1),
    created_at               TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at               TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uk_daily_manager_report_cinema_date UNIQUE (cinema_key, report_date)
);

CREATE INDEX IF NOT EXISTS idx_daily_mgr_report_date
    ON cinema_dw.daily_manager_report (report_date DESC);

CREATE INDEX IF NOT EXISTS idx_daily_mgr_report_cinema_date
    ON cinema_dw.daily_manager_report (cinema_key, report_date DESC);

COMMENT ON TABLE cinema_dw.daily_manager_report IS
    'Báo cáo cuối ngày do Quản lý rạp nhập (6 chỉ số chuẩn hóa VND, 1 bản ghi/rạp/ngày).';

-- 2. Bảng lịch sử chỉnh sửa: lưu mọi phiên bản INSERT/UPDATE, không ghi đè âm thầm
CREATE TABLE IF NOT EXISTS cinema_dw.daily_manager_report_history (
    history_id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    report_id                UUID NOT NULL REFERENCES cinema_dw.daily_manager_report(report_id) ON DELETE CASCADE,
    cinema_key               INTEGER NOT NULL REFERENCES cinema_dw.dim_cinema(cinema_key),
    report_date              DATE NOT NULL,
    revision_no              INTEGER NOT NULL CHECK (revision_no >= 1),
    admit_target             INTEGER NOT NULL,
    admit_actual             INTEGER NOT NULL,
    bo_net                   NUMERIC(18, 0) NOT NULL,
    co_net                   NUMERIC(18, 0) NOT NULL,
    capacity                 INTEGER NOT NULL,
    concession_transactions  INTEGER NOT NULL,
    input_currency_unit      VARCHAR(20) NOT NULL,
    notes                    TEXT,
    change_action            VARCHAR(20) NOT NULL CHECK (change_action IN ('INSERT', 'UPDATE')),
    change_reason            TEXT,
    changed_by               VARCHAR(100) NOT NULL,
    changed_at               TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_daily_mgr_history_report
    ON cinema_dw.daily_manager_report_history (report_id, revision_no DESC);

COMMENT ON TABLE cinema_dw.daily_manager_report_history IS
    'Lịch sử các lần lưu và chỉnh sửa báo cáo cuối ngày của quản lý.';
