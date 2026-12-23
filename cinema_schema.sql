--
-- PostgreSQL database dump
--

\restrict CyGFzKNV2C5ObcPbIUe6iEPgutqTWHBntTqVkTphXy4jCZu22iito76X3njApzJ

-- Dumped from database version 18.3
-- Dumped by pg_dump version 18.3

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: cinema_dw; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA cinema_dw;


--
-- Name: staging; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA staging;


--
-- Name: fn_review_summary(integer[], date, date, text, text[], text[]); Type: FUNCTION; Schema: cinema_dw; Owner: -
--

CREATE FUNCTION cinema_dw.fn_review_summary(p_cinema_keys integer[] DEFAULT NULL::integer[], p_from date DEFAULT NULL::date, p_to date DEFAULT NULL::date, p_grain text DEFAULT 'month'::text, p_sentiments text[] DEFAULT NULL::text[], p_topics text[] DEFAULT NULL::text[]) RETURNS TABLE(period_start date, n integer, du_du_lieu boolean, avg_rating numeric, pct_pos_reviews numeric, pct_neutral_reviews numeric, pct_neg_reviews numeric, n_has_text integer)
    LANGUAGE plpgsql STABLE
    AS $$
BEGIN
    -- Kiểm tra p_grain hợp lệ; sai → báo lỗi ngay, không im lặng
    IF p_grain NOT IN ('day', 'week', 'month', 'year') THEN
        RAISE EXCEPTION
            'p_grain không hợp lệ: "%". Chỉ chấp nhận: day, week, month, year.',
            p_grain
            USING ERRCODE = 'invalid_parameter_value';
    END IF;

    RETURN QUERY
    SELECT
        DATE_TRUNC(p_grain, rr.published_date)::DATE        AS period_start,
        COUNT(*)::INTEGER                                    AS n,
        (COUNT(*) >= 10)                                     AS du_du_lieu,
        ROUND(AVG(rr.rating)::NUMERIC, 2)                   AS avg_rating,
        ROUND(
            100.0 * COUNT(*) FILTER (WHERE nl.sentiment_final = 'POSITIVE')
            / NULLIF(COUNT(*), 0), 2
        )                                                    AS pct_pos_reviews,
        ROUND(
            100.0 * COUNT(*) FILTER (WHERE nl.sentiment_final = 'NEUTRAL')
            / NULLIF(COUNT(*), 0), 2
        )                                                    AS pct_neutral_reviews,
        ROUND(
            100.0 * COUNT(*) FILTER (WHERE nl.sentiment_final = 'NEGATIVE')
            / NULLIF(COUNT(*), 0), 2
        )                                                    AS pct_neg_reviews,
        COUNT(*) FILTER (WHERE rr.has_text)::INTEGER        AS n_has_text
    FROM cinema_dw.review_raw   rr
    JOIN cinema_dw.review_nlp   nl USING (review_id)
    WHERE
        -- Lọc rạp: NULL = tất cả
        (p_cinema_keys IS NULL OR rr.cinema_key = ANY(p_cinema_keys))
        -- Lọc ngày
        AND (p_from IS NULL OR rr.published_date >= p_from)
        AND (p_to   IS NULL OR rr.published_date <= p_to)
        -- Lọc cảm xúc: NULL = tất cả
        AND (p_sentiments IS NULL OR nl.sentiment_final = ANY(p_sentiments))
        -- Lọc chủ đề: giao khác rỗng (đánh giá có ÍT NHẤT 1 chủ đề trong danh sách)
        AND (p_topics IS NULL OR nl.topics && p_topics)
    GROUP BY DATE_TRUNC(p_grain, rr.published_date)
    ORDER BY 1;
END;
$$;


--
-- Name: FUNCTION fn_review_summary(p_cinema_keys integer[], p_from date, p_to date, p_grain text, p_sentiments text[], p_topics text[]); Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON FUNCTION cinema_dw.fn_review_summary(p_cinema_keys integer[], p_from date, p_to date, p_grain text, p_sentiments text[], p_topics text[]) IS 'Tổng hợp đánh giá theo kỳ với bộ lọc đầy đủ. p_grain: day|week|month|year — sai thì raise exception. NULL = bỏ qua bộ lọc đó. du_du_lieu=TRUE khi n>=10.';


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: anomaly_alerts; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.anomaly_alerts (
    alert_id bigint NOT NULL,
    alert_date date NOT NULL,
    alert_type character varying(50) NOT NULL,
    severity character varying(20) DEFAULT 'MEDIUM'::character varying NOT NULL,
    description text,
    entity_type character varying(50),
    entity_id character varying(50),
    status character varying(20) DEFAULT 'NEW'::character varying NOT NULL,
    details jsonb,
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT anomaly_alerts_severity_check CHECK (((severity)::text = ANY ((ARRAY['LOW'::character varying, 'MEDIUM'::character varying, 'HIGH'::character varying, 'CRITICAL'::character varying])::text[]))),
    CONSTRAINT anomaly_alerts_status_check CHECK (((status)::text = ANY ((ARRAY['NEW'::character varying, 'CONFIRMED'::character varying, 'DISMISSED'::character varying])::text[])))
);


--
-- Name: TABLE anomaly_alerts; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.anomaly_alerts IS 'Cảnh báo bất thường suất chiếu, F&B với trạng thái NEW/CONFIRMED/DISMISSED.';


--
-- Name: anomaly_alerts_alert_id_seq; Type: SEQUENCE; Schema: cinema_dw; Owner: -
--

ALTER TABLE cinema_dw.anomaly_alerts ALTER COLUMN alert_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cinema_dw.anomaly_alerts_alert_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: app_user; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.app_user (
    user_id uuid DEFAULT gen_random_uuid() NOT NULL,
    username character varying(50) NOT NULL,
    password_hash character varying(255) NOT NULL,
    role character varying(20) NOT NULL,
    cinema_key integer,
    is_active boolean DEFAULT true,
    CONSTRAINT app_user_role_check CHECK (((role)::text = ANY ((ARRAY['STAFF'::character varying, 'MANAGER'::character varying])::text[])))
);


--
-- Name: daily_manager_report; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.daily_manager_report (
    report_id uuid DEFAULT gen_random_uuid() NOT NULL,
    cinema_key integer NOT NULL,
    report_date date NOT NULL,
    admit_target integer NOT NULL,
    admit_actual integer NOT NULL,
    bo_net numeric(18,0) NOT NULL,
    co_net numeric(18,0) NOT NULL,
    capacity integer NOT NULL,
    concession_transactions integer NOT NULL,
    input_currency_unit character varying(20) DEFAULT 'VND'::character varying NOT NULL,
    notes text,
    entered_by character varying(100) NOT NULL,
    entered_by_user_id uuid,
    status character varying(20) DEFAULT 'SAVED'::character varying NOT NULL,
    revision_no integer DEFAULT 1 NOT NULL,
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT daily_manager_report_admit_actual_check CHECK ((admit_actual >= 0)),
    CONSTRAINT daily_manager_report_admit_target_check CHECK ((admit_target >= 0)),
    CONSTRAINT daily_manager_report_bo_net_check CHECK ((bo_net >= (0)::numeric)),
    CONSTRAINT daily_manager_report_capacity_check CHECK ((capacity > 0)),
    CONSTRAINT daily_manager_report_co_net_check CHECK ((co_net >= (0)::numeric)),
    CONSTRAINT daily_manager_report_concession_transactions_check CHECK ((concession_transactions >= 0)),
    CONSTRAINT daily_manager_report_input_currency_unit_check CHECK (((input_currency_unit)::text = ANY ((ARRAY['VND'::character varying, 'THOUSAND_VND'::character varying])::text[]))),
    CONSTRAINT daily_manager_report_revision_no_check CHECK ((revision_no >= 1)),
    CONSTRAINT daily_manager_report_status_check CHECK (((status)::text = ANY ((ARRAY['SAVED'::character varying, 'UPDATED'::character varying])::text[])))
);


--
-- Name: TABLE daily_manager_report; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.daily_manager_report IS 'Báo cáo cuối ngày do Quản lý rạp nhập (6 chỉ số chuẩn hóa VND, 1 bản ghi/rạp/ngày).';


--
-- Name: daily_manager_report_history; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.daily_manager_report_history (
    history_id bigint NOT NULL,
    report_id uuid NOT NULL,
    cinema_key integer NOT NULL,
    report_date date NOT NULL,
    revision_no integer NOT NULL,
    admit_target integer NOT NULL,
    admit_actual integer NOT NULL,
    bo_net numeric(18,0) NOT NULL,
    co_net numeric(18,0) NOT NULL,
    capacity integer NOT NULL,
    concession_transactions integer NOT NULL,
    input_currency_unit character varying(20) NOT NULL,
    notes text,
    change_action character varying(20) NOT NULL,
    change_reason text,
    changed_by character varying(100) NOT NULL,
    changed_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT daily_manager_report_history_change_action_check CHECK (((change_action)::text = ANY ((ARRAY['INSERT'::character varying, 'UPDATE'::character varying])::text[]))),
    CONSTRAINT daily_manager_report_history_revision_no_check CHECK ((revision_no >= 1))
);


--
-- Name: TABLE daily_manager_report_history; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.daily_manager_report_history IS 'Lịch sử các lần lưu và chỉnh sửa báo cáo cuối ngày của quản lý.';


--
-- Name: daily_manager_report_history_history_id_seq; Type: SEQUENCE; Schema: cinema_dw; Owner: -
--

ALTER TABLE cinema_dw.daily_manager_report_history ALTER COLUMN history_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cinema_dw.daily_manager_report_history_history_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: dim_channel; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.dim_channel (
    channel_key integer NOT NULL,
    channel_code character varying(20) NOT NULL,
    channel_name character varying(80) NOT NULL,
    channel_group character varying(40) NOT NULL
);


--
-- Name: TABLE dim_channel; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.dim_channel IS 'POS / APP / WEB — kênh App là hướng mở rộng webview.';


--
-- Name: dim_channel_channel_key_seq; Type: SEQUENCE; Schema: cinema_dw; Owner: -
--

ALTER TABLE cinema_dw.dim_channel ALTER COLUMN channel_key ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cinema_dw.dim_channel_channel_key_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: dim_cinema; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.dim_cinema (
    cinema_key integer NOT NULL,
    cinema_id character varying(20) NOT NULL,
    cinema_name character varying(120) NOT NULL,
    district character varying(80) NOT NULL,
    city character varying(80) NOT NULL,
    region character varying(80) DEFAULT 'TP. Hồ Chí Minh'::character varying NOT NULL,
    cinema_segment character varying(40) NOT NULL
);


--
-- Name: TABLE dim_cinema; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.dim_cinema IS '3 rạp CGV: Landmark 81, Vincom Đồng Khởi, Pearl Plaza.';


--
-- Name: dim_cinema_cinema_key_seq; Type: SEQUENCE; Schema: cinema_dw; Owner: -
--

ALTER TABLE cinema_dw.dim_cinema ALTER COLUMN cinema_key ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cinema_dw.dim_cinema_cinema_key_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: dim_customer; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.dim_customer (
    customer_key integer NOT NULL,
    customer_id character varying(20) NOT NULL,
    customer_type character varying(20) NOT NULL,
    is_guest boolean NOT NULL,
    gender character varying(10),
    age_group character varying(20),
    membership_tier character varying(20),
    city character varying(80),
    register_date date,
    CONSTRAINT dim_customer_customer_type_check CHECK (((customer_type)::text = ANY ((ARRAY['MEMBER'::character varying, 'WALK_IN'::character varying])::text[])))
);


--
-- Name: TABLE dim_customer; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.dim_customer IS 'GUEST = khách không định danh. Dùng cho tỷ lệ thành viên, không dùng cho RFM cá nhân.';


--
-- Name: dim_customer_customer_key_seq; Type: SEQUENCE; Schema: cinema_dw; Owner: -
--

ALTER TABLE cinema_dw.dim_customer ALTER COLUMN customer_key ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cinema_dw.dim_customer_customer_key_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: dim_date; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.dim_date (
    date_key integer NOT NULL,
    full_date date NOT NULL,
    day_of_month smallint NOT NULL,
    month_no smallint NOT NULL,
    month_name character varying(20) NOT NULL,
    quarter_no smallint NOT NULL,
    year_no smallint NOT NULL,
    week_of_year smallint NOT NULL,
    day_of_week smallint NOT NULL,
    day_name character varying(20) NOT NULL,
    is_weekend boolean NOT NULL,
    is_holiday boolean NOT NULL,
    is_peak_day boolean DEFAULT false NOT NULL,
    holiday_name character varying(80)
);


--
-- Name: TABLE dim_date; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.dim_date IS 'Chiều thời gian theo ngày — KPI theo tuần/tháng/lễ.';


--
-- Name: dim_movie; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.dim_movie (
    movie_key integer NOT NULL,
    movie_id character varying(20) NOT NULL,
    title character varying(200) NOT NULL,
    genre character varying(50) NOT NULL,
    language character varying(30) NOT NULL,
    duration_min integer NOT NULL,
    rating character varying(10) NOT NULL,
    release_date date NOT NULL,
    country character varying(50) NOT NULL
);


--
-- Name: TABLE dim_movie; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.dim_movie IS 'Chiều phim. Cờ "phim mới" tính lúc ETL: show_date - release_date.';


--
-- Name: dim_movie_movie_key_seq; Type: SEQUENCE; Schema: cinema_dw; Owner: -
--

ALTER TABLE cinema_dw.dim_movie ALTER COLUMN movie_key ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cinema_dw.dim_movie_movie_key_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: dim_pricing; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.dim_pricing (
    pricing_key integer NOT NULL,
    pricing_id character varying(40) NOT NULL,
    ticket_format character varying(20) NOT NULL,
    day_type character varying(20) NOT NULL,
    time_slot character varying(20) NOT NULL,
    customer_type character varying(20) NOT NULL,
    list_price numeric(12,0) NOT NULL,
    discount_rate numeric(5,4) DEFAULT 0 NOT NULL,
    discount_name character varying(80),
    effective_from date NOT NULL,
    effective_to date
);


--
-- Name: TABLE dim_pricing; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.dim_pricing IS 'Giá và mức giảm — phục vụ what-if giá ở giai đoạn sau.';


--
-- Name: dim_pricing_pricing_key_seq; Type: SEQUENCE; Schema: cinema_dw; Owner: -
--

ALTER TABLE cinema_dw.dim_pricing ALTER COLUMN pricing_key ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cinema_dw.dim_pricing_pricing_key_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: dim_product; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.dim_product (
    product_key integer NOT NULL,
    product_id character varying(20) NOT NULL,
    product_name character varying(120) NOT NULL,
    category character varying(40) NOT NULL,
    is_combo boolean NOT NULL,
    list_price numeric(12,0) NOT NULL
);


--
-- Name: TABLE dim_product; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.dim_product IS 'Menu bắp nước. Hạt F&B join về đây.';


--
-- Name: dim_product_product_key_seq; Type: SEQUENCE; Schema: cinema_dw; Owner: -
--

ALTER TABLE cinema_dw.dim_product ALTER COLUMN product_key ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cinema_dw.dim_product_product_key_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: dim_room; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.dim_room (
    room_key integer NOT NULL,
    room_id character varying(20) NOT NULL,
    cinema_key integer NOT NULL,
    room_name character varying(80) NOT NULL,
    room_type character varying(20) NOT NULL,
    capacity integer NOT NULL,
    CONSTRAINT dim_room_capacity_check CHECK ((capacity > 0))
);


--
-- Name: TABLE dim_room; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.dim_room IS 'Phòng chiếu. Capacity dùng đối soát occupancy và anomaly qty_spike.';


--
-- Name: dim_room_room_key_seq; Type: SEQUENCE; Schema: cinema_dw; Owner: -
--

ALTER TABLE cinema_dw.dim_room ALTER COLUMN room_key ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cinema_dw.dim_room_room_key_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: dim_time; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.dim_time (
    time_key integer NOT NULL,
    time_of_day time without time zone NOT NULL,
    hour_no smallint NOT NULL,
    minute_no smallint NOT NULL,
    time_slot character varying(20) NOT NULL,
    is_prime_time boolean NOT NULL
);


--
-- Name: TABLE dim_time; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.dim_time IS 'Chiều giờ — tách khỏi ngày để phân tích khung giờ vàng.';


--
-- Name: etl_log; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.etl_log (
    log_id bigint NOT NULL,
    run_id uuid NOT NULL,
    run_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    step character varying(60) NOT NULL,
    src_rows bigint,
    dwh_rows bigint,
    src_amount numeric(18,0),
    dwh_amount numeric(18,0),
    status character varying(10) NOT NULL,
    message text,
    CONSTRAINT etl_log_status_check CHECK (((status)::text = ANY ((ARRAY['OK'::character varying, 'FAIL'::character varying, 'WARN'::character varying])::text[])))
);


--
-- Name: TABLE etl_log; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.etl_log IS 'Nhật ký ETL. Mỗi lần chạy run_etl.py tạo 1 run_id UUID dùng chung cho tất cả bước.';


--
-- Name: COLUMN etl_log.run_id; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON COLUMN cinema_dw.etl_log.run_id IS 'UUID sinh khi bắt đầu run_etl.py.';


--
-- Name: COLUMN etl_log.step; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON COLUMN cinema_dw.etl_log.step IS 'staging_ticket | staging_fnb | seed_dims | load_fact_ticket | load_fact_fnb | reconcile';


--
-- Name: COLUMN etl_log.src_rows; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON COLUMN cinema_dw.etl_log.src_rows IS 'Số dòng đọc từ CSV hoặc staging.';


--
-- Name: COLUMN etl_log.dwh_rows; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON COLUMN cinema_dw.etl_log.dwh_rows IS 'Số dòng thực sự nạp vào bảng dim/fact.';


--
-- Name: COLUMN etl_log.src_amount; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON COLUMN cinema_dw.etl_log.src_amount IS 'Tổng tiền tính từ staging (reconcile).';


--
-- Name: COLUMN etl_log.dwh_amount; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON COLUMN cinema_dw.etl_log.dwh_amount IS 'Tổng tiền trong fact (reconcile).';


--
-- Name: etl_log_log_id_seq; Type: SEQUENCE; Schema: cinema_dw; Owner: -
--

ALTER TABLE cinema_dw.etl_log ALTER COLUMN log_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cinema_dw.etl_log_log_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: fact_daily_cinema_summary; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.fact_daily_cinema_summary (
    summary_id uuid DEFAULT gen_random_uuid() NOT NULL,
    date_key integer NOT NULL,
    cinema_key integer NOT NULL,
    ticket_txns integer NOT NULL,
    fnb_txns integer NOT NULL,
    fnb_revenue numeric(18,0) NOT NULL,
    source character varying(20) NOT NULL,
    entered_by uuid,
    entered_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP,
    is_locked boolean DEFAULT false,
    CONSTRAINT ck_daily_txns CHECK ((fnb_txns <= ticket_txns)),
    CONSTRAINT fact_daily_cinema_summary_fnb_revenue_check CHECK ((fnb_revenue >= (0)::numeric)),
    CONSTRAINT fact_daily_cinema_summary_fnb_txns_check CHECK ((fnb_txns >= 0)),
    CONSTRAINT fact_daily_cinema_summary_source_check CHECK (((source)::text = ANY ((ARRAY['MOCK'::character varying, 'MANUAL'::character varying])::text[]))),
    CONSTRAINT fact_daily_cinema_summary_ticket_txns_check CHECK ((ticket_txns >= 0))
);


--
-- Name: fact_fnb; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.fact_fnb (
    fnb_sk bigint NOT NULL,
    date_key integer NOT NULL,
    time_key integer NOT NULL,
    cinema_key integer NOT NULL,
    customer_key integer NOT NULL,
    product_key integer NOT NULL,
    channel_key integer NOT NULL,
    txn_id character varying(20) NOT NULL,
    fnb_line_id character varying(20) NOT NULL,
    qty smallint NOT NULL,
    unit_price numeric(12,0) NOT NULL,
    line_amount numeric(12,0) NOT NULL,
    is_anomaly smallint DEFAULT 0 NOT NULL,
    anomaly_type character varying(40),
    loaded_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT fact_fnb_is_anomaly_check CHECK ((is_anomaly = ANY (ARRAY[0, 1]))),
    CONSTRAINT fact_fnb_qty_check CHECK ((qty >= 0))
);


--
-- Name: TABLE fact_fnb; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.fact_fnb IS 'Fact bắp nước — grain 1 dòng SP / giao dịch. txn_id bắt buộc.';


--
-- Name: COLUMN fact_fnb.txn_id; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON COLUMN cinema_dw.fact_fnb.txn_id IS 'Khóa nghiệp vụ nối với fact_ticket (không phải FK cứng: một txn có thể chưa có F&B).';


--
-- Name: fact_fnb_fnb_sk_seq; Type: SEQUENCE; Schema: cinema_dw; Owner: -
--

ALTER TABLE cinema_dw.fact_fnb ALTER COLUMN fnb_sk ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cinema_dw.fact_fnb_fnb_sk_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: fact_showtime_summary; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.fact_showtime_summary (
    summary_id uuid DEFAULT gen_random_uuid() NOT NULL,
    date_key integer NOT NULL,
    time_key integer NOT NULL,
    cinema_key integer NOT NULL,
    room_key integer NOT NULL,
    movie_key integer NOT NULL,
    tickets_sold integer NOT NULL,
    ticket_revenue numeric(18,0) NOT NULL,
    tickets_sold_clean integer,
    ticket_revenue_clean numeric(18,0),
    source character varying(20) NOT NULL,
    entered_by uuid,
    entered_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP,
    is_locked boolean DEFAULT false,
    CONSTRAINT fact_showtime_summary_source_check CHECK (((source)::text = ANY ((ARRAY['MOCK'::character varying, 'MANUAL'::character varying])::text[]))),
    CONSTRAINT fact_showtime_summary_ticket_revenue_check CHECK ((ticket_revenue >= (0)::numeric)),
    CONSTRAINT fact_showtime_summary_tickets_sold_check CHECK ((tickets_sold >= 0))
);


--
-- Name: fact_ticket; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.fact_ticket (
    ticket_sk bigint NOT NULL,
    date_key integer NOT NULL,
    time_key integer NOT NULL,
    movie_key integer NOT NULL,
    cinema_key integer NOT NULL,
    room_key integer NOT NULL,
    customer_key integer NOT NULL,
    pricing_key integer NOT NULL,
    channel_key integer NOT NULL,
    txn_id character varying(20) NOT NULL,
    qty smallint DEFAULT 1 NOT NULL,
    list_price numeric(12,0) NOT NULL,
    discount_amount numeric(12,0) NOT NULL,
    net_amount numeric(12,0) NOT NULL,
    is_anomaly smallint DEFAULT 0 NOT NULL,
    anomaly_type character varying(40),
    loaded_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT fact_ticket_is_anomaly_check CHECK ((is_anomaly = ANY (ARRAY[0, 1]))),
    CONSTRAINT fact_ticket_qty_check CHECK ((qty >= 0))
);


--
-- Name: TABLE fact_ticket; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.fact_ticket IS 'Fact vé — grain 1 giao dịch x loại ghế. txn_id duy nhất, nối fact_fnb và POS.';


--
-- Name: COLUMN fact_ticket.txn_id; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON COLUMN cinema_dw.fact_ticket.txn_id IS 'Mã giao dịch POS/APP/WEB, UNIQUE, dùng JOIN fact_fnb.';


--
-- Name: fact_ticket_ticket_sk_seq; Type: SEQUENCE; Schema: cinema_dw; Owner: -
--

ALTER TABLE cinema_dw.fact_ticket ALTER COLUMN ticket_sk ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cinema_dw.fact_ticket_ticket_sk_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: forecast_result; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.forecast_result (
    forecast_id bigint NOT NULL,
    target_date date NOT NULL,
    cinema_key integer,
    metric_type character varying(50) DEFAULT 'revenue'::character varying NOT NULL,
    yhat numeric(15,2) NOT NULL,
    yhat_lower numeric(15,2),
    yhat_upper numeric(15,2),
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    model_name character varying(50),
    time_slot character varying(50),
    is_test boolean DEFAULT true
);


--
-- Name: TABLE forecast_result; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.forecast_result IS 'Kết quả dự báo chuỗi thời gian Prophet.';


--
-- Name: forecast_result_forecast_id_seq; Type: SEQUENCE; Schema: cinema_dw; Owner: -
--

ALTER TABLE cinema_dw.forecast_result ALTER COLUMN forecast_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cinema_dw.forecast_result_forecast_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: import_log; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.import_log (
    import_id uuid DEFAULT gen_random_uuid() NOT NULL,
    imported_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP,
    imported_by uuid,
    source character varying(50) NOT NULL,
    file_name character varying(255),
    rows_total integer DEFAULT 0 NOT NULL,
    rows_ok integer DEFAULT 0 NOT NULL,
    rows_error integer DEFAULT 0 NOT NULL,
    message text
);


--
-- Name: model_metrics; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.model_metrics (
    metric_id bigint NOT NULL,
    model_name character varying(50) NOT NULL,
    model_version character varying(50) DEFAULT 'v1.0'::character varying,
    metric_name character varying(50) NOT NULL,
    metric_value numeric(14,4) NOT NULL,
    params jsonb,
    evaluated_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: TABLE model_metrics; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.model_metrics IS 'Lịch sử đánh giá chất lượng mô hình phân tích và dự báo.';


--
-- Name: model_metrics_metric_id_seq; Type: SEQUENCE; Schema: cinema_dw; Owner: -
--

ALTER TABLE cinema_dw.model_metrics ALTER COLUMN metric_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cinema_dw.model_metrics_metric_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: recommendation; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.recommendation (
    rec_id bigint NOT NULL,
    rec_type character varying(50) NOT NULL,
    target_entity character varying(50),
    target_id character varying(50),
    title character varying(255) NOT NULL,
    action_plan text,
    priority character varying(20) DEFAULT 'MEDIUM'::character varying NOT NULL,
    evidence jsonb NOT NULL,
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT recommendation_priority_check CHECK (((priority)::text = ANY ((ARRAY['LOW'::character varying, 'MEDIUM'::character varying, 'HIGH'::character varying])::text[])))
);


--
-- Name: TABLE recommendation; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.recommendation IS 'Gợi ý tối ưu vận hành kèm bằng chứng phân tích (evidence JSONB).';


--
-- Name: recommendation_rec_id_seq; Type: SEQUENCE; Schema: cinema_dw; Owner: -
--

ALTER TABLE cinema_dw.recommendation ALTER COLUMN rec_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cinema_dw.recommendation_rec_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: review_import_log; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.review_import_log (
    import_id bigint NOT NULL,
    imported_at timestamp with time zone DEFAULT now() NOT NULL,
    cinema_key integer,
    source character varying(40) NOT NULL,
    actor_name character varying(120),
    apify_run_id character varying(80),
    dataset_id character varying(80),
    raw_file_path text,
    rows_total integer DEFAULT 0 NOT NULL,
    rows_new integer DEFAULT 0 NOT NULL,
    rows_dup integer DEFAULT 0 NOT NULL,
    rows_skipped integer DEFAULT 0 NOT NULL,
    message text
);


--
-- Name: TABLE review_import_log; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.review_import_log IS 'Nhật ký mỗi lần cào hoặc nhập đánh giá. Một dòng = một lần chạy.';


--
-- Name: review_import_log_import_id_seq; Type: SEQUENCE; Schema: cinema_dw; Owner: -
--

ALTER TABLE cinema_dw.review_import_log ALTER COLUMN import_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cinema_dw.review_import_log_import_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: review_nlp; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.review_nlp (
    nlp_id bigint NOT NULL,
    review_id text NOT NULL,
    sentiment_rating character varying(10),
    sentiment_text character varying(10),
    sentiment_final character varying(10) NOT NULL,
    sentiment_score numeric(4,2),
    topics text[] DEFAULT '{}'::text[] NOT NULL,
    model_version character varying(40) DEFAULT 'v1'::character varying NOT NULL,
    analyzed_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT review_nlp_sentiment_final_check CHECK (((sentiment_final)::text = ANY ((ARRAY['POSITIVE'::character varying, 'NEUTRAL'::character varying, 'NEGATIVE'::character varying])::text[]))),
    CONSTRAINT review_nlp_sentiment_rating_check CHECK (((sentiment_rating)::text = ANY ((ARRAY['POSITIVE'::character varying, 'NEUTRAL'::character varying, 'NEGATIVE'::character varying])::text[]))),
    CONSTRAINT review_nlp_sentiment_score_check CHECK (((sentiment_score >= '-1.00'::numeric) AND (sentiment_score <= 1.00))),
    CONSTRAINT review_nlp_sentiment_text_check CHECK (((sentiment_text)::text = ANY ((ARRAY['POSITIVE'::character varying, 'NEUTRAL'::character varying, 'NEGATIVE'::character varying])::text[])))
);


--
-- Name: TABLE review_nlp; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.review_nlp IS 'Kết quả NLP. Khi từ điển thay đổi: tăng model_version rồi chạy lại reviews/analyze.py để hệ thống phân tích lại các dòng có model_version cũ hơn.';


--
-- Name: COLUMN review_nlp.sentiment_final; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON COLUMN cinema_dw.review_nlp.sentiment_final IS '60% rating + 40% text nếu có cả hai; nếu chỉ có rating → dùng rating; nếu chỉ có text → dùng text. Không bao giờ NULL.';


--
-- Name: review_nlp_nlp_id_seq; Type: SEQUENCE; Schema: cinema_dw; Owner: -
--

ALTER TABLE cinema_dw.review_nlp ALTER COLUMN nlp_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cinema_dw.review_nlp_nlp_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: review_raw; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.review_raw (
    raw_id bigint NOT NULL,
    review_id text NOT NULL,
    import_id bigint,
    cinema_key integer NOT NULL,
    rating numeric(2,1),
    review_text text,
    has_text boolean GENERATED ALWAYS AS (((review_text IS NOT NULL) AND (review_text <> ''::text))) STORED NOT NULL,
    lang character varying(20),
    published_date date NOT NULL,
    likes_count integer DEFAULT 0 NOT NULL,
    scraped_at timestamp with time zone DEFAULT now() NOT NULL,
    is_processed boolean DEFAULT false NOT NULL,
    CONSTRAINT review_raw_rating_check CHECK (((rating >= 1.0) AND (rating <= 5.0)))
);


--
-- Name: TABLE review_raw; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.review_raw IS 'Đánh giá thô sau khi cào về. Grain: 1 dòng = 1 đánh giá. Không lưu tên / ảnh / URL hồ sơ người đánh giá. Dòng bị bỏ nếu: thiếu published_date, HOẶC thiếu cả rating lẫn review_text.';


--
-- Name: COLUMN review_raw.has_text; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON COLUMN cinema_dw.review_raw.has_text IS 'Generated column — TRUE khi review_text không NULL và không rỗng.';


--
-- Name: COLUMN review_raw.lang; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON COLUMN cinema_dw.review_raw.lang IS 'Ưu tiên trường ngôn ngữ từ Apify. Fallback: ký tự tiếng Việt có dấu → vi, ngược lại → unknown.';


--
-- Name: review_raw_raw_id_seq; Type: SEQUENCE; Schema: cinema_dw; Owner: -
--

ALTER TABLE cinema_dw.review_raw ALTER COLUMN raw_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cinema_dw.review_raw_raw_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: review_source; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.review_source (
    source_id smallint NOT NULL,
    cinema_key integer NOT NULL,
    google_place_id character varying(100),
    maps_url text,
    is_active boolean DEFAULT false NOT NULL,
    note text,
    expected_keywords text[] DEFAULT '{}'::text[] NOT NULL,
    CONSTRAINT ck_review_source_active_needs_place_id CHECK (((is_active = false) OR (google_place_id IS NOT NULL)))
);


--
-- Name: TABLE review_source; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.review_source IS 'Một dòng / rạp. is_active=TRUE mới được crawler chọn. CN02, CN03 để NULL và is_active=FALSE cho đến khi có Place ID.';


--
-- Name: review_source_source_id_seq; Type: SEQUENCE; Schema: cinema_dw; Owner: -
--

ALTER TABLE cinema_dw.review_source ALTER COLUMN source_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cinema_dw.review_source_source_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: review_topic_dict; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.review_topic_dict (
    topic_id smallint NOT NULL,
    topic_name character varying(80) NOT NULL,
    keywords text[] DEFAULT '{}'::text[] NOT NULL,
    is_active boolean DEFAULT true NOT NULL
);


--
-- Name: TABLE review_topic_dict; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.review_topic_dict IS 'Từ điển chủ đề. Sửa keywords → chạy lại reviews/analyze.py để phân tích lại. Chủ đề "Khác" là fallback khi không khớp bất kỳ chủ đề nào.';


--
-- Name: review_topic_dict_topic_id_seq; Type: SEQUENCE; Schema: cinema_dw; Owner: -
--

ALTER TABLE cinema_dw.review_topic_dict ALTER COLUMN topic_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cinema_dw.review_topic_dict_topic_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: rfm_cluster_profile; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.rfm_cluster_profile (
    cluster_id integer NOT NULL,
    cluster_name character varying(50) NOT NULL,
    customer_count integer NOT NULL,
    pct_customers numeric(6,2) NOT NULL,
    avg_recency numeric(10,2) NOT NULL,
    avg_frequency numeric(10,2) NOT NULL,
    avg_monetary numeric(15,2) NOT NULL,
    top_genre character varying(100),
    combo_rate numeric(6,4),
    updated_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    avg_tenure numeric(10,2) DEFAULT 0
);


--
-- Name: TABLE rfm_cluster_profile; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.rfm_cluster_profile IS 'Hồ sơ cụm khách hàng: RFM trung bình, thể loại xem nhiều nhất và tỷ lệ combo.';


--
-- Name: rfm_result; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.rfm_result (
    customer_key integer NOT NULL,
    customer_id character varying(20) NOT NULL,
    recency_days integer NOT NULL,
    frequency integer NOT NULL,
    monetary numeric(15,2) NOT NULL,
    r_score smallint,
    f_score smallint,
    m_score smallint,
    rfm_score character varying(10),
    cluster_id integer NOT NULL,
    cluster_name character varying(50) NOT NULL,
    calculated_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    tenure_days integer DEFAULT 0
);


--
-- Name: TABLE rfm_result; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.rfm_result IS 'Kết quả phân cụm RFM khách hàng thành viên (is_guest = FALSE).';


--
-- Name: showtime_schedule; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.showtime_schedule (
    schedule_id uuid DEFAULT gen_random_uuid() NOT NULL,
    show_date date NOT NULL,
    show_time time without time zone NOT NULL,
    cinema_key integer NOT NULL,
    room_key integer NOT NULL,
    movie_key integer NOT NULL,
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP
);


--
-- Name: vw_anomaly_showtime; Type: VIEW; Schema: cinema_dw; Owner: -
--

CREATE VIEW cinema_dw.vw_anomaly_showtime AS
 WITH showtime_anom AS (
         SELECT t.date_key,
            t.time_key,
            t.cinema_key,
            t.room_key,
            t.movie_key,
            count(DISTINCT t.txn_id) AS total_txns,
            sum(t.qty) AS total_qty,
            sum(t.net_amount) AS total_revenue,
            count(DISTINCT
                CASE
                    WHEN (t.is_anomaly = 1) THEN t.txn_id
                    ELSE NULL::character varying
                END) AS anom_txns,
            sum(
                CASE
                    WHEN (t.is_anomaly = 1) THEN (t.qty)::integer
                    ELSE 0
                END) AS anom_qty,
            max(t.is_anomaly) AS has_anomaly,
            string_agg(DISTINCT (t.anomaly_type)::text, ', '::text) FILTER (WHERE ((t.anomaly_type IS NOT NULL) AND ((t.anomaly_type)::text <> ''::text))) AS anomaly_types
           FROM cinema_dw.fact_ticket t
          GROUP BY t.date_key, t.time_key, t.cinema_key, t.room_key, t.movie_key
        )
 SELECT s.date_key,
    s.time_key,
    s.room_key,
    s.movie_key,
    d.full_date,
    tm.time_of_day,
    dc.cinema_name,
    dr.room_name,
    dr.room_type,
    dr.capacity,
    dm.title AS movie_title,
    s.total_txns,
    s.total_qty,
    s.total_revenue,
    s.anom_txns,
    s.anom_qty,
    (s.has_anomaly = 1) AS is_anomaly_showtime,
    COALESCE(s.anomaly_types, 'normal'::text) AS anomaly_types,
    round((((s.anom_txns)::numeric / (NULLIF(s.total_txns, 0))::numeric) * (100)::numeric), 2) AS anom_txn_rate_pct,
    round(((s.total_qty)::numeric / (dr.capacity)::numeric), 4) AS occupancy_raw
   FROM (((((showtime_anom s
     JOIN cinema_dw.dim_date d ON ((s.date_key = d.date_key)))
     JOIN cinema_dw.dim_time tm ON ((s.time_key = tm.time_key)))
     JOIN cinema_dw.dim_cinema dc ON ((s.cinema_key = dc.cinema_key)))
     JOIN cinema_dw.dim_room dr ON ((s.room_key = dr.room_key)))
     JOIN cinema_dw.dim_movie dm ON ((s.movie_key = dm.movie_key)));


--
-- Name: VIEW vw_anomaly_showtime; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON VIEW cinema_dw.vw_anomaly_showtime IS 'Phát hiện bất thường mức suất chiếu (occupancy > 1, giá 0đ, lệch doanh thu).';


--
-- Name: COLUMN vw_anomaly_showtime.is_anomaly_showtime; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON COLUMN cinema_dw.vw_anomaly_showtime.is_anomaly_showtime IS 'TRUE nếu suất có ít nhất 1 giao dịch bất thường hoặc vượt capacity.';


--
-- Name: vw_daily_kpi; Type: VIEW; Schema: cinema_dw; Owner: -
--

CREATE VIEW cinema_dw.vw_daily_kpi AS
 WITH ticket_agg AS (
         SELECT fact_ticket.date_key,
            fact_ticket.cinema_key,
            sum(fact_ticket.net_amount) AS ticket_revenue_raw,
            sum(
                CASE
                    WHEN (fact_ticket.is_anomaly = 0) THEN fact_ticket.net_amount
                    ELSE (0)::numeric
                END) AS ticket_revenue_clean,
            sum(fact_ticket.qty) AS ticket_qty_raw,
            sum(
                CASE
                    WHEN (fact_ticket.is_anomaly = 0) THEN (fact_ticket.qty)::integer
                    ELSE 0
                END) AS ticket_qty_clean
           FROM cinema_dw.fact_ticket
          GROUP BY fact_ticket.date_key, fact_ticket.cinema_key
        ), fnb_agg AS (
         SELECT fact_fnb.date_key,
            fact_fnb.cinema_key,
            sum(fact_fnb.line_amount) AS fnb_revenue_raw,
            sum(
                CASE
                    WHEN (fact_fnb.is_anomaly = 0) THEN fact_fnb.line_amount
                    ELSE (0)::numeric
                END) AS fnb_revenue_clean
           FROM cinema_dw.fact_fnb
          GROUP BY fact_fnb.date_key, fact_fnb.cinema_key
        )
 SELECT t.date_key,
    t.cinema_key,
    d.full_date,
    c.cinema_name,
    t.ticket_revenue_raw,
    t.ticket_revenue_clean,
    t.ticket_qty_raw,
    t.ticket_qty_clean,
        CASE
            WHEN (t.ticket_qty_clean > 0) THEN (t.ticket_revenue_clean / (t.ticket_qty_clean)::numeric)
            ELSE (0)::numeric
        END AS atp_clean,
    COALESCE(f.fnb_revenue_raw, (0)::numeric) AS fnb_revenue_raw,
    COALESCE(f.fnb_revenue_clean, (0)::numeric) AS fnb_revenue_clean
   FROM (((ticket_agg t
     JOIN cinema_dw.dim_date d ON ((t.date_key = d.date_key)))
     JOIN cinema_dw.dim_cinema c ON ((t.cinema_key = c.cinema_key)))
     LEFT JOIN fnb_agg f ON (((t.date_key = f.date_key) AND (t.cinema_key = f.cinema_key))));


--
-- Name: VIEW vw_daily_kpi; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON VIEW cinema_dw.vw_daily_kpi IS 'KPI tổng hợp theo ngày và rạp.';


--
-- Name: COLUMN vw_daily_kpi.atp_clean; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON COLUMN cinema_dw.vw_daily_kpi.atp_clean IS 'Average Ticket Price (ATP) = ticket_revenue_clean / ticket_qty_clean.';


--
-- Name: vw_fnb_attach; Type: VIEW; Schema: cinema_dw; Owner: -
--

CREATE VIEW cinema_dw.vw_fnb_attach AS
 WITH ticket_txns AS (
         SELECT fact_ticket.date_key,
            fact_ticket.cinema_key,
            fact_ticket.time_key,
            count(DISTINCT fact_ticket.txn_id) AS ticket_txn_count
           FROM cinema_dw.fact_ticket
          GROUP BY fact_ticket.date_key, fact_ticket.cinema_key, fact_ticket.time_key
        ), fnb_txns AS (
         SELECT f_1.date_key,
            f_1.cinema_key,
            f_1.time_key,
            count(DISTINCT f_1.txn_id) AS fnb_txn_count,
            sum(
                CASE
                    WHEN (f_1.is_anomaly = 0) THEN f_1.line_amount
                    ELSE (0)::numeric
                END) AS fnb_revenue_clean,
            count(DISTINCT
                CASE
                    WHEN p.is_combo THEN f_1.txn_id
                    ELSE NULL::character varying
                END) AS combo_txn_count
           FROM (cinema_dw.fact_fnb f_1
             JOIN cinema_dw.dim_product p ON ((f_1.product_key = p.product_key)))
          GROUP BY f_1.date_key, f_1.cinema_key, f_1.time_key
        )
 SELECT t.date_key,
    t.cinema_key,
    t.time_key,
    d.full_date,
    c.cinema_name,
    tm.time_of_day AS txn_time,
    t.ticket_txn_count,
    COALESCE(f.fnb_txn_count, (0)::bigint) AS fnb_txn_count,
    COALESCE(f.combo_txn_count, (0)::bigint) AS combo_txn_count,
    COALESCE(f.fnb_revenue_clean, (0)::numeric) AS fnb_revenue_clean,
        CASE
            WHEN (t.ticket_txn_count > 0) THEN ((COALESCE(f.fnb_txn_count, (0)::bigint))::numeric / (t.ticket_txn_count)::numeric)
            ELSE (0)::numeric
        END AS attach_rate,
        CASE
            WHEN (t.ticket_txn_count > 0) THEN (COALESCE(f.fnb_revenue_clean, (0)::numeric) / (t.ticket_txn_count)::numeric)
            ELSE (0)::numeric
        END AS spp_clean,
        CASE
            WHEN (t.ticket_txn_count > 0) THEN ((COALESCE(f.combo_txn_count, (0)::bigint))::numeric / (t.ticket_txn_count)::numeric)
            ELSE (0)::numeric
        END AS combo_attach_rate
   FROM ((((ticket_txns t
     JOIN cinema_dw.dim_date d ON ((t.date_key = d.date_key)))
     JOIN cinema_dw.dim_cinema c ON ((t.cinema_key = c.cinema_key)))
     JOIN cinema_dw.dim_time tm ON ((t.time_key = tm.time_key)))
     LEFT JOIN fnb_txns f ON (((t.date_key = f.date_key) AND (t.cinema_key = f.cinema_key) AND (t.time_key = f.time_key))));


--
-- Name: VIEW vw_fnb_attach; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON VIEW cinema_dw.vw_fnb_attach IS 'Phân tích Attach Rate và SPP của F&B.';


--
-- Name: COLUMN vw_fnb_attach.attach_rate; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON COLUMN cinema_dw.vw_fnb_attach.attach_rate IS 'Tỷ lệ giao dịch F&B trên tổng giao dịch vé (fnb_txn_count / ticket_txn_count).';


--
-- Name: COLUMN vw_fnb_attach.spp_clean; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON COLUMN cinema_dw.vw_fnb_attach.spp_clean IS 'Spend Per Patron/Transaction = fnb_revenue_clean / ticket_txn_count (do GUEST không định danh, dùng số giao dịch vé làm mẫu số).';


--
-- Name: COLUMN vw_fnb_attach.combo_attach_rate; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON COLUMN cinema_dw.vw_fnb_attach.combo_attach_rate IS 'Tỷ lệ giao dịch vé có mua combo.';


--
-- Name: vw_showtime_occupancy; Type: VIEW; Schema: cinema_dw; Owner: -
--

CREATE VIEW cinema_dw.vw_showtime_occupancy AS
 WITH showtime_agg AS (
         SELECT t.date_key,
            t.time_key,
            t.cinema_key,
            t.room_key,
            t.movie_key,
            sum(t.qty) AS qty_raw,
            sum(
                CASE
                    WHEN (t.is_anomaly = 0) THEN (t.qty)::integer
                    ELSE 0
                END) AS qty_clean
           FROM cinema_dw.fact_ticket t
          GROUP BY t.date_key, t.time_key, t.cinema_key, t.room_key, t.movie_key
        )
 SELECT s.date_key,
    s.time_key,
    s.room_key,
    s.movie_key,
    dc.cinema_name,
    dr.room_name,
    dr.room_type,
    dm.title AS movie_title,
    dt.time_of_day AS show_time,
    dr.capacity,
    s.qty_clean,
    s.qty_raw,
    ((s.qty_clean)::numeric / (dr.capacity)::numeric) AS occupancy_clean,
    ((s.qty_raw)::numeric / (dr.capacity)::numeric) AS occupancy_raw,
    (((s.qty_clean)::numeric / (dr.capacity)::numeric) < 0.30) AS is_low_demand,
        CASE
            WHEN (((s.qty_clean)::numeric / (dr.capacity)::numeric) < 0.30) THEN 'Thấp điểm'::text
            WHEN (((s.qty_clean)::numeric / (dr.capacity)::numeric) >= 0.70) THEN 'Tốt'::text
            ELSE 'Bình thường'::text
        END AS demand_group
   FROM ((((showtime_agg s
     JOIN cinema_dw.dim_cinema dc ON ((s.cinema_key = dc.cinema_key)))
     JOIN cinema_dw.dim_room dr ON ((s.room_key = dr.room_key)))
     JOIN cinema_dw.dim_movie dm ON ((s.movie_key = dm.movie_key)))
     JOIN cinema_dw.dim_time dt ON ((s.time_key = dt.time_key)));


--
-- Name: VIEW vw_showtime_occupancy; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON VIEW cinema_dw.vw_showtime_occupancy IS 'Phân tích tỷ lệ lấp đầy (occupancy) theo từng suất chiếu.';


--
-- Name: COLUMN vw_showtime_occupancy.occupancy_clean; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON COLUMN cinema_dw.vw_showtime_occupancy.occupancy_clean IS 'Tỷ lệ lấp đầy = qty_clean / capacity. Chỉ dùng dữ liệu sạch.';


--
-- Name: COLUMN vw_showtime_occupancy.occupancy_raw; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON COLUMN cinema_dw.vw_showtime_occupancy.occupancy_raw IS 'Tỷ lệ lấp đầy thô (có thể > 1 nếu có lỗi qty_spike).';


--
-- Name: whatif_run; Type: TABLE; Schema: cinema_dw; Owner: -
--

CREATE TABLE cinema_dw.whatif_run (
    run_id bigint NOT NULL,
    scenario_name character varying(100) NOT NULL,
    params jsonb NOT NULL,
    result jsonb NOT NULL,
    run_by character varying(50),
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: TABLE whatif_run; Type: COMMENT; Schema: cinema_dw; Owner: -
--

COMMENT ON TABLE cinema_dw.whatif_run IS 'Lịch sử chạy mô phỏng what-if với tham số params và kết quả result dạng JSONB.';


--
-- Name: whatif_run_run_id_seq; Type: SEQUENCE; Schema: cinema_dw; Owner: -
--

ALTER TABLE cinema_dw.whatif_run ALTER COLUMN run_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cinema_dw.whatif_run_run_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: fnb; Type: TABLE; Schema: staging; Owner: -
--

CREATE TABLE staging.fnb (
    txn_id text,
    fnb_line_id text,
    sale_date text,
    sale_time text,
    cinema_id text,
    customer_id text,
    customer_type text,
    channel_code text,
    product_id text,
    product_name text,
    product_category text,
    is_combo smallint,
    qty smallint,
    unit_price numeric(12,0),
    line_amount numeric(12,0),
    is_anomaly smallint,
    anomaly_type text
);


--
-- Name: TABLE fnb; Type: COMMENT; Schema: staging; Owner: -
--

COMMENT ON TABLE staging.fnb IS 'Mirror staging_fnb.csv. Ghi đè mỗi lần chạy ETL.';


--
-- Name: ticket; Type: TABLE; Schema: staging; Owner: -
--

CREATE TABLE staging.ticket (
    txn_id text,
    show_date text,
    show_time text,
    cinema_id text,
    cinema_name text,
    district text,
    city text,
    room_id text,
    room_name text,
    room_type text,
    capacity integer,
    movie_id text,
    movie_title text,
    genre text,
    duration_min integer,
    rating text,
    release_date text,
    language text,
    country text,
    customer_id text,
    customer_type text,
    gender text,
    age_group text,
    membership_tier text,
    register_date text,
    channel_code text,
    ticket_format text,
    day_type text,
    time_slot text,
    list_price numeric(12,0),
    discount_rate numeric(5,4),
    discount_amount numeric(12,0),
    paid_amount numeric(12,0),
    qty smallint,
    is_holiday smallint,
    holiday_name text,
    is_anomaly smallint,
    anomaly_type text
);


--
-- Name: TABLE ticket; Type: COMMENT; Schema: staging; Owner: -
--

COMMENT ON TABLE staging.ticket IS 'Mirror staging_ticket.csv. Ghi đè mỗi lần chạy ETL.';


--
-- Name: anomaly_alerts anomaly_alerts_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.anomaly_alerts
    ADD CONSTRAINT anomaly_alerts_pkey PRIMARY KEY (alert_id);


--
-- Name: app_user app_user_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.app_user
    ADD CONSTRAINT app_user_pkey PRIMARY KEY (user_id);


--
-- Name: app_user app_user_username_key; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.app_user
    ADD CONSTRAINT app_user_username_key UNIQUE (username);


--
-- Name: daily_manager_report_history daily_manager_report_history_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.daily_manager_report_history
    ADD CONSTRAINT daily_manager_report_history_pkey PRIMARY KEY (history_id);


--
-- Name: daily_manager_report daily_manager_report_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.daily_manager_report
    ADD CONSTRAINT daily_manager_report_pkey PRIMARY KEY (report_id);


--
-- Name: dim_channel dim_channel_channel_code_key; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.dim_channel
    ADD CONSTRAINT dim_channel_channel_code_key UNIQUE (channel_code);


--
-- Name: dim_channel dim_channel_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.dim_channel
    ADD CONSTRAINT dim_channel_pkey PRIMARY KEY (channel_key);


--
-- Name: dim_cinema dim_cinema_cinema_id_key; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.dim_cinema
    ADD CONSTRAINT dim_cinema_cinema_id_key UNIQUE (cinema_id);


--
-- Name: dim_cinema dim_cinema_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.dim_cinema
    ADD CONSTRAINT dim_cinema_pkey PRIMARY KEY (cinema_key);


--
-- Name: dim_customer dim_customer_customer_id_key; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.dim_customer
    ADD CONSTRAINT dim_customer_customer_id_key UNIQUE (customer_id);


--
-- Name: dim_customer dim_customer_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.dim_customer
    ADD CONSTRAINT dim_customer_pkey PRIMARY KEY (customer_key);


--
-- Name: dim_date dim_date_full_date_key; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.dim_date
    ADD CONSTRAINT dim_date_full_date_key UNIQUE (full_date);


--
-- Name: dim_date dim_date_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.dim_date
    ADD CONSTRAINT dim_date_pkey PRIMARY KEY (date_key);


--
-- Name: dim_movie dim_movie_movie_id_key; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.dim_movie
    ADD CONSTRAINT dim_movie_movie_id_key UNIQUE (movie_id);


--
-- Name: dim_movie dim_movie_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.dim_movie
    ADD CONSTRAINT dim_movie_pkey PRIMARY KEY (movie_key);


--
-- Name: dim_pricing dim_pricing_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.dim_pricing
    ADD CONSTRAINT dim_pricing_pkey PRIMARY KEY (pricing_key);


--
-- Name: dim_pricing dim_pricing_pricing_id_key; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.dim_pricing
    ADD CONSTRAINT dim_pricing_pricing_id_key UNIQUE (pricing_id);


--
-- Name: dim_product dim_product_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.dim_product
    ADD CONSTRAINT dim_product_pkey PRIMARY KEY (product_key);


--
-- Name: dim_product dim_product_product_id_key; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.dim_product
    ADD CONSTRAINT dim_product_product_id_key UNIQUE (product_id);


--
-- Name: dim_room dim_room_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.dim_room
    ADD CONSTRAINT dim_room_pkey PRIMARY KEY (room_key);


--
-- Name: dim_room dim_room_room_id_key; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.dim_room
    ADD CONSTRAINT dim_room_room_id_key UNIQUE (room_id);


--
-- Name: dim_time dim_time_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.dim_time
    ADD CONSTRAINT dim_time_pkey PRIMARY KEY (time_key);


--
-- Name: dim_time dim_time_time_of_day_key; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.dim_time
    ADD CONSTRAINT dim_time_time_of_day_key UNIQUE (time_of_day);


--
-- Name: etl_log etl_log_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.etl_log
    ADD CONSTRAINT etl_log_pkey PRIMARY KEY (log_id);


--
-- Name: fact_daily_cinema_summary fact_daily_cinema_summary_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_daily_cinema_summary
    ADD CONSTRAINT fact_daily_cinema_summary_pkey PRIMARY KEY (summary_id);


--
-- Name: fact_fnb fact_fnb_fnb_line_id_key; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_fnb
    ADD CONSTRAINT fact_fnb_fnb_line_id_key UNIQUE (fnb_line_id);


--
-- Name: fact_fnb fact_fnb_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_fnb
    ADD CONSTRAINT fact_fnb_pkey PRIMARY KEY (fnb_sk);


--
-- Name: fact_showtime_summary fact_showtime_summary_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_showtime_summary
    ADD CONSTRAINT fact_showtime_summary_pkey PRIMARY KEY (summary_id);


--
-- Name: fact_ticket fact_ticket_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_ticket
    ADD CONSTRAINT fact_ticket_pkey PRIMARY KEY (ticket_sk);


--
-- Name: fact_ticket fact_ticket_txn_id_key; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_ticket
    ADD CONSTRAINT fact_ticket_txn_id_key UNIQUE (txn_id);


--
-- Name: forecast_result forecast_result_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.forecast_result
    ADD CONSTRAINT forecast_result_pkey PRIMARY KEY (forecast_id);


--
-- Name: import_log import_log_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.import_log
    ADD CONSTRAINT import_log_pkey PRIMARY KEY (import_id);


--
-- Name: model_metrics model_metrics_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.model_metrics
    ADD CONSTRAINT model_metrics_pkey PRIMARY KEY (metric_id);


--
-- Name: recommendation recommendation_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.recommendation
    ADD CONSTRAINT recommendation_pkey PRIMARY KEY (rec_id);


--
-- Name: review_import_log review_import_log_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.review_import_log
    ADD CONSTRAINT review_import_log_pkey PRIMARY KEY (import_id);


--
-- Name: review_nlp review_nlp_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.review_nlp
    ADD CONSTRAINT review_nlp_pkey PRIMARY KEY (nlp_id);


--
-- Name: review_nlp review_nlp_review_id_key; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.review_nlp
    ADD CONSTRAINT review_nlp_review_id_key UNIQUE (review_id);


--
-- Name: review_raw review_raw_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.review_raw
    ADD CONSTRAINT review_raw_pkey PRIMARY KEY (raw_id);


--
-- Name: review_raw review_raw_review_id_key; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.review_raw
    ADD CONSTRAINT review_raw_review_id_key UNIQUE (review_id);


--
-- Name: review_source review_source_cinema_key_key; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.review_source
    ADD CONSTRAINT review_source_cinema_key_key UNIQUE (cinema_key);


--
-- Name: review_source review_source_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.review_source
    ADD CONSTRAINT review_source_pkey PRIMARY KEY (source_id);


--
-- Name: review_topic_dict review_topic_dict_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.review_topic_dict
    ADD CONSTRAINT review_topic_dict_pkey PRIMARY KEY (topic_id);


--
-- Name: review_topic_dict review_topic_dict_topic_name_key; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.review_topic_dict
    ADD CONSTRAINT review_topic_dict_topic_name_key UNIQUE (topic_name);


--
-- Name: rfm_cluster_profile rfm_cluster_profile_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.rfm_cluster_profile
    ADD CONSTRAINT rfm_cluster_profile_pkey PRIMARY KEY (cluster_id);


--
-- Name: rfm_result rfm_result_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.rfm_result
    ADD CONSTRAINT rfm_result_pkey PRIMARY KEY (customer_key);


--
-- Name: showtime_schedule showtime_schedule_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.showtime_schedule
    ADD CONSTRAINT showtime_schedule_pkey PRIMARY KEY (schedule_id);


--
-- Name: daily_manager_report uk_daily_manager_report_cinema_date; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.daily_manager_report
    ADD CONSTRAINT uk_daily_manager_report_cinema_date UNIQUE (cinema_key, report_date);


--
-- Name: fact_daily_cinema_summary uk_fact_daily_cinema_summary; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_daily_cinema_summary
    ADD CONSTRAINT uk_fact_daily_cinema_summary UNIQUE (date_key, cinema_key);


--
-- Name: fact_showtime_summary uk_fact_showtime_summary; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_showtime_summary
    ADD CONSTRAINT uk_fact_showtime_summary UNIQUE (date_key, time_key, room_key);


--
-- Name: showtime_schedule uk_showtime_schedule; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.showtime_schedule
    ADD CONSTRAINT uk_showtime_schedule UNIQUE (show_date, show_time, room_key);


--
-- Name: whatif_run whatif_run_pkey; Type: CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.whatif_run
    ADD CONSTRAINT whatif_run_pkey PRIMARY KEY (run_id);


--
-- Name: idx_anomaly_alerts_date; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_anomaly_alerts_date ON cinema_dw.anomaly_alerts USING btree (alert_date);


--
-- Name: idx_anomaly_alerts_status; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_anomaly_alerts_status ON cinema_dw.anomaly_alerts USING btree (status);


--
-- Name: idx_daily_mgr_history_report; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_daily_mgr_history_report ON cinema_dw.daily_manager_report_history USING btree (report_id, revision_no DESC);


--
-- Name: idx_daily_mgr_report_cinema_date; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_daily_mgr_report_cinema_date ON cinema_dw.daily_manager_report USING btree (cinema_key, report_date DESC);


--
-- Name: idx_daily_mgr_report_date; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_daily_mgr_report_date ON cinema_dw.daily_manager_report USING btree (report_date DESC);


--
-- Name: idx_fact_fnb_anom; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_fact_fnb_anom ON cinema_dw.fact_fnb USING btree (is_anomaly);


--
-- Name: idx_fact_fnb_cinema; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_fact_fnb_cinema ON cinema_dw.fact_fnb USING btree (cinema_key);


--
-- Name: idx_fact_fnb_date; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_fact_fnb_date ON cinema_dw.fact_fnb USING btree (date_key);


--
-- Name: idx_fact_fnb_product; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_fact_fnb_product ON cinema_dw.fact_fnb USING btree (product_key);


--
-- Name: idx_fact_fnb_txn; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_fact_fnb_txn ON cinema_dw.fact_fnb USING btree (txn_id);


--
-- Name: idx_fact_ticket_anom; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_fact_ticket_anom ON cinema_dw.fact_ticket USING btree (is_anomaly);


--
-- Name: idx_fact_ticket_cinema; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_fact_ticket_cinema ON cinema_dw.fact_ticket USING btree (cinema_key);


--
-- Name: idx_fact_ticket_cust; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_fact_ticket_cust ON cinema_dw.fact_ticket USING btree (customer_key);


--
-- Name: idx_fact_ticket_date; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_fact_ticket_date ON cinema_dw.fact_ticket USING btree (date_key);


--
-- Name: idx_fact_ticket_movie; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_fact_ticket_movie ON cinema_dw.fact_ticket USING btree (movie_key);


--
-- Name: idx_forecast_target_date; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_forecast_target_date ON cinema_dw.forecast_result USING btree (target_date);


--
-- Name: idx_model_metrics_name; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_model_metrics_name ON cinema_dw.model_metrics USING btree (model_name);


--
-- Name: idx_review_nlp_model_ver; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_review_nlp_model_ver ON cinema_dw.review_nlp USING btree (model_version);


--
-- Name: idx_review_nlp_sentiment; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_review_nlp_sentiment ON cinema_dw.review_nlp USING btree (sentiment_final);


--
-- Name: idx_review_nlp_topics; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_review_nlp_topics ON cinema_dw.review_nlp USING gin (topics);


--
-- Name: idx_review_raw_cinema; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_review_raw_cinema ON cinema_dw.review_raw USING btree (cinema_key);


--
-- Name: idx_review_raw_date; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_review_raw_date ON cinema_dw.review_raw USING btree (published_date);


--
-- Name: idx_review_raw_unprocessed; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_review_raw_unprocessed ON cinema_dw.review_raw USING btree (is_processed) WHERE (NOT is_processed);


--
-- Name: idx_rfm_result_cluster; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_rfm_result_cluster ON cinema_dw.rfm_result USING btree (cluster_id);


--
-- Name: idx_rfm_result_cust_id; Type: INDEX; Schema: cinema_dw; Owner: -
--

CREATE INDEX idx_rfm_result_cust_id ON cinema_dw.rfm_result USING btree (customer_id);


--
-- Name: idx_stg_fnb_customer; Type: INDEX; Schema: staging; Owner: -
--

CREATE INDEX idx_stg_fnb_customer ON staging.fnb USING btree (customer_id);


--
-- Name: idx_stg_fnb_id; Type: INDEX; Schema: staging; Owner: -
--

CREATE INDEX idx_stg_fnb_id ON staging.fnb USING btree (fnb_line_id);


--
-- Name: idx_stg_fnb_txn; Type: INDEX; Schema: staging; Owner: -
--

CREATE INDEX idx_stg_fnb_txn ON staging.fnb USING btree (txn_id);


--
-- Name: idx_stg_ticket_channel; Type: INDEX; Schema: staging; Owner: -
--

CREATE INDEX idx_stg_ticket_channel ON staging.ticket USING btree (channel_code);


--
-- Name: idx_stg_ticket_cinema; Type: INDEX; Schema: staging; Owner: -
--

CREATE INDEX idx_stg_ticket_cinema ON staging.ticket USING btree (cinema_id);


--
-- Name: idx_stg_ticket_customer; Type: INDEX; Schema: staging; Owner: -
--

CREATE INDEX idx_stg_ticket_customer ON staging.ticket USING btree (customer_id);


--
-- Name: idx_stg_ticket_movie; Type: INDEX; Schema: staging; Owner: -
--

CREATE INDEX idx_stg_ticket_movie ON staging.ticket USING btree (movie_id);


--
-- Name: idx_stg_ticket_room; Type: INDEX; Schema: staging; Owner: -
--

CREATE INDEX idx_stg_ticket_room ON staging.ticket USING btree (room_id);


--
-- Name: idx_stg_ticket_txn; Type: INDEX; Schema: staging; Owner: -
--

CREATE INDEX idx_stg_ticket_txn ON staging.ticket USING btree (txn_id);


--
-- Name: daily_manager_report daily_manager_report_cinema_key_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.daily_manager_report
    ADD CONSTRAINT daily_manager_report_cinema_key_fkey FOREIGN KEY (cinema_key) REFERENCES cinema_dw.dim_cinema(cinema_key);


--
-- Name: daily_manager_report daily_manager_report_entered_by_user_id_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.daily_manager_report
    ADD CONSTRAINT daily_manager_report_entered_by_user_id_fkey FOREIGN KEY (entered_by_user_id) REFERENCES cinema_dw.app_user(user_id);


--
-- Name: daily_manager_report_history daily_manager_report_history_cinema_key_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.daily_manager_report_history
    ADD CONSTRAINT daily_manager_report_history_cinema_key_fkey FOREIGN KEY (cinema_key) REFERENCES cinema_dw.dim_cinema(cinema_key);


--
-- Name: daily_manager_report_history daily_manager_report_history_report_id_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.daily_manager_report_history
    ADD CONSTRAINT daily_manager_report_history_report_id_fkey FOREIGN KEY (report_id) REFERENCES cinema_dw.daily_manager_report(report_id) ON DELETE CASCADE;


--
-- Name: dim_room dim_room_cinema_key_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.dim_room
    ADD CONSTRAINT dim_room_cinema_key_fkey FOREIGN KEY (cinema_key) REFERENCES cinema_dw.dim_cinema(cinema_key);


--
-- Name: fact_fnb fact_fnb_channel_key_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_fnb
    ADD CONSTRAINT fact_fnb_channel_key_fkey FOREIGN KEY (channel_key) REFERENCES cinema_dw.dim_channel(channel_key);


--
-- Name: fact_fnb fact_fnb_cinema_key_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_fnb
    ADD CONSTRAINT fact_fnb_cinema_key_fkey FOREIGN KEY (cinema_key) REFERENCES cinema_dw.dim_cinema(cinema_key);


--
-- Name: fact_fnb fact_fnb_customer_key_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_fnb
    ADD CONSTRAINT fact_fnb_customer_key_fkey FOREIGN KEY (customer_key) REFERENCES cinema_dw.dim_customer(customer_key);


--
-- Name: fact_fnb fact_fnb_date_key_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_fnb
    ADD CONSTRAINT fact_fnb_date_key_fkey FOREIGN KEY (date_key) REFERENCES cinema_dw.dim_date(date_key);


--
-- Name: fact_fnb fact_fnb_product_key_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_fnb
    ADD CONSTRAINT fact_fnb_product_key_fkey FOREIGN KEY (product_key) REFERENCES cinema_dw.dim_product(product_key);


--
-- Name: fact_fnb fact_fnb_time_key_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_fnb
    ADD CONSTRAINT fact_fnb_time_key_fkey FOREIGN KEY (time_key) REFERENCES cinema_dw.dim_time(time_key);


--
-- Name: fact_ticket fact_ticket_channel_key_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_ticket
    ADD CONSTRAINT fact_ticket_channel_key_fkey FOREIGN KEY (channel_key) REFERENCES cinema_dw.dim_channel(channel_key);


--
-- Name: fact_ticket fact_ticket_cinema_key_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_ticket
    ADD CONSTRAINT fact_ticket_cinema_key_fkey FOREIGN KEY (cinema_key) REFERENCES cinema_dw.dim_cinema(cinema_key);


--
-- Name: fact_ticket fact_ticket_customer_key_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_ticket
    ADD CONSTRAINT fact_ticket_customer_key_fkey FOREIGN KEY (customer_key) REFERENCES cinema_dw.dim_customer(customer_key);


--
-- Name: fact_ticket fact_ticket_date_key_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_ticket
    ADD CONSTRAINT fact_ticket_date_key_fkey FOREIGN KEY (date_key) REFERENCES cinema_dw.dim_date(date_key);


--
-- Name: fact_ticket fact_ticket_movie_key_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_ticket
    ADD CONSTRAINT fact_ticket_movie_key_fkey FOREIGN KEY (movie_key) REFERENCES cinema_dw.dim_movie(movie_key);


--
-- Name: fact_ticket fact_ticket_pricing_key_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_ticket
    ADD CONSTRAINT fact_ticket_pricing_key_fkey FOREIGN KEY (pricing_key) REFERENCES cinema_dw.dim_pricing(pricing_key);


--
-- Name: fact_ticket fact_ticket_room_key_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_ticket
    ADD CONSTRAINT fact_ticket_room_key_fkey FOREIGN KEY (room_key) REFERENCES cinema_dw.dim_room(room_key);


--
-- Name: fact_ticket fact_ticket_time_key_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_ticket
    ADD CONSTRAINT fact_ticket_time_key_fkey FOREIGN KEY (time_key) REFERENCES cinema_dw.dim_time(time_key);


--
-- Name: app_user fk_app_user_cinema; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.app_user
    ADD CONSTRAINT fk_app_user_cinema FOREIGN KEY (cinema_key) REFERENCES cinema_dw.dim_cinema(cinema_key);


--
-- Name: import_log fk_import_log_user; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.import_log
    ADD CONSTRAINT fk_import_log_user FOREIGN KEY (imported_by) REFERENCES cinema_dw.app_user(user_id);


--
-- Name: showtime_schedule fk_schedule_cinema; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.showtime_schedule
    ADD CONSTRAINT fk_schedule_cinema FOREIGN KEY (cinema_key) REFERENCES cinema_dw.dim_cinema(cinema_key);


--
-- Name: showtime_schedule fk_schedule_movie; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.showtime_schedule
    ADD CONSTRAINT fk_schedule_movie FOREIGN KEY (movie_key) REFERENCES cinema_dw.dim_movie(movie_key);


--
-- Name: showtime_schedule fk_schedule_room; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.showtime_schedule
    ADD CONSTRAINT fk_schedule_room FOREIGN KEY (room_key) REFERENCES cinema_dw.dim_room(room_key);


--
-- Name: fact_daily_cinema_summary fk_summ_daily_cinema; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_daily_cinema_summary
    ADD CONSTRAINT fk_summ_daily_cinema FOREIGN KEY (cinema_key) REFERENCES cinema_dw.dim_cinema(cinema_key);


--
-- Name: fact_daily_cinema_summary fk_summ_daily_date; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_daily_cinema_summary
    ADD CONSTRAINT fk_summ_daily_date FOREIGN KEY (date_key) REFERENCES cinema_dw.dim_date(date_key);


--
-- Name: fact_daily_cinema_summary fk_summ_daily_user; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_daily_cinema_summary
    ADD CONSTRAINT fk_summ_daily_user FOREIGN KEY (entered_by) REFERENCES cinema_dw.app_user(user_id);


--
-- Name: fact_showtime_summary fk_summ_show_cinema; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_showtime_summary
    ADD CONSTRAINT fk_summ_show_cinema FOREIGN KEY (cinema_key) REFERENCES cinema_dw.dim_cinema(cinema_key);


--
-- Name: fact_showtime_summary fk_summ_show_date; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_showtime_summary
    ADD CONSTRAINT fk_summ_show_date FOREIGN KEY (date_key) REFERENCES cinema_dw.dim_date(date_key);


--
-- Name: fact_showtime_summary fk_summ_show_movie; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_showtime_summary
    ADD CONSTRAINT fk_summ_show_movie FOREIGN KEY (movie_key) REFERENCES cinema_dw.dim_movie(movie_key);


--
-- Name: fact_showtime_summary fk_summ_show_room; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_showtime_summary
    ADD CONSTRAINT fk_summ_show_room FOREIGN KEY (room_key) REFERENCES cinema_dw.dim_room(room_key);


--
-- Name: fact_showtime_summary fk_summ_show_time; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_showtime_summary
    ADD CONSTRAINT fk_summ_show_time FOREIGN KEY (time_key) REFERENCES cinema_dw.dim_time(time_key);


--
-- Name: fact_showtime_summary fk_summ_show_user; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.fact_showtime_summary
    ADD CONSTRAINT fk_summ_show_user FOREIGN KEY (entered_by) REFERENCES cinema_dw.app_user(user_id);


--
-- Name: forecast_result forecast_result_cinema_key_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.forecast_result
    ADD CONSTRAINT forecast_result_cinema_key_fkey FOREIGN KEY (cinema_key) REFERENCES cinema_dw.dim_cinema(cinema_key);


--
-- Name: review_import_log review_import_log_cinema_key_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.review_import_log
    ADD CONSTRAINT review_import_log_cinema_key_fkey FOREIGN KEY (cinema_key) REFERENCES cinema_dw.dim_cinema(cinema_key);


--
-- Name: review_nlp review_nlp_review_id_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.review_nlp
    ADD CONSTRAINT review_nlp_review_id_fkey FOREIGN KEY (review_id) REFERENCES cinema_dw.review_raw(review_id);


--
-- Name: review_raw review_raw_cinema_key_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.review_raw
    ADD CONSTRAINT review_raw_cinema_key_fkey FOREIGN KEY (cinema_key) REFERENCES cinema_dw.dim_cinema(cinema_key);


--
-- Name: review_raw review_raw_import_id_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.review_raw
    ADD CONSTRAINT review_raw_import_id_fkey FOREIGN KEY (import_id) REFERENCES cinema_dw.review_import_log(import_id);


--
-- Name: review_source review_source_cinema_key_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.review_source
    ADD CONSTRAINT review_source_cinema_key_fkey FOREIGN KEY (cinema_key) REFERENCES cinema_dw.dim_cinema(cinema_key);


--
-- Name: rfm_result rfm_result_customer_key_fkey; Type: FK CONSTRAINT; Schema: cinema_dw; Owner: -
--

ALTER TABLE ONLY cinema_dw.rfm_result
    ADD CONSTRAINT rfm_result_customer_key_fkey FOREIGN KEY (customer_key) REFERENCES cinema_dw.dim_customer(customer_key);


--
-- PostgreSQL database dump complete
--

\unrestrict CyGFzKNV2C5ObcPbIUe6iEPgutqTWHBntTqVkTphXy4jCZu22iito76X3njApzJ

