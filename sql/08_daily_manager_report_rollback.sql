-- =============================================================================
-- sql/08_daily_manager_report_rollback.sql
-- Rollback migration 08_daily_manager_report.sql
-- =============================================================================

SET search_path TO cinema_dw, public;

DROP TABLE IF EXISTS cinema_dw.daily_manager_report_history;
DROP TABLE IF EXISTS cinema_dw.daily_manager_report;
