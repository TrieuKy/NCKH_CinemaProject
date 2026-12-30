"""Manager-only research panels for the V2 portal. No persistent writes."""
from __future__ import annotations
from contextlib import contextmanager
from datetime import date
from app.operations_portal_access import FINANCE, authorize, read_transaction
from app.operations_portal_data import load_finance


def manager_scope(user, ck):
    scope = authorize(user, FINANCE, ck)
    if scope is None:
        raise PermissionError('Chọn rạp trước khi truy vấn.')
    return scope


def rfm_data(engine, user, ck):
    """RFM is a chain-wide member segmentation, not a cinema-specific model."""
    manager_scope(user, ck)
    from sqlalchemy import text
    with read_transaction(engine) as conn:
        profiles = [dict(r) for r in conn.execute(text('''SELECT cluster_id,cluster_name,customer_count,pct_customers,avg_recency,avg_frequency,avg_monetary,avg_tenure,top_genre,combo_rate FROM cinema_dw.rfm_cluster_profile ORDER BY cluster_id''')).mappings()]
        metrics = [dict(r) for r in conn.execute(text("SELECT metric_name,metric_value FROM cinema_dw.model_metrics WHERE model_name='rfm_kmeans' ORDER BY metric_name")).mappings()]
        count = conn.execute(text('SELECT count(*) FROM cinema_dw.rfm_result')).scalar_one()
        updated = conn.execute(text('SELECT max(calculated_at) FROM cinema_dw.rfm_result')).scalar_one()
        if sum(r['customer_count'] for r in profiles)!=count:
            raise ValueError('RFM profile reconciliation failed')
    return profiles, metrics, count, updated


def forecast_data(engine,user,ck):
    ck=manager_scope(user,ck)
    from sqlalchemy import text
    with read_transaction(engine) as conn:
        rows=[dict(r) for r in conn.execute(text('''SELECT target_date,time_slot,model_name,metric_type,is_test,yhat,yhat_lower,yhat_upper,created_at FROM cinema_dw.forecast_result WHERE cinema_key=:ck ORDER BY target_date,model_name,time_slot,created_at'''),{'ck':ck}).mappings()]
        last=conn.execute(text('''SELECT max(d.full_date) FROM cinema_dw.fact_showtime_summary s JOIN cinema_dw.dim_date d USING(date_key) WHERE s.cinema_key=:ck AND s.tickets_sold_clean IS NOT NULL'''),{'ck':ck}).scalar_one()
    return rows,last


def make_baseline(result,ck):
    from core.what_if import BaselineMetrics
    a=result['current']; start,end,_,_=result['period']
    if result['days_present']!=(end-start).days+1 or not a['admits_proxy'] or not a['fnb_invoices'] or a['atp'] is None or a['attach_rate'] is None or a['average_basket'] is None or a['spt'] is None:
        raise ValueError('Thiếu ngày hoặc giao dịch nền.')
    return BaselineMetrics(cinema_key=ck,cinema_name=f'Rạp {ck}',start_date=start,end_date=end,
        data_days=result['days_present'],max_observed_date=end,
        ticket_revenue_clean=float(a['ticket_revenue_clean']),ticket_qty_clean=int(a['admits_proxy']),
        atp_clean=float(a['atp']),fnb_revenue_clean=float(a['fnb_revenue_clean']),
        available_showtime_capacity=None,showtime_count=0,showtime_qty_clean=0,weighted_occupancy=None,
        ticket_txn_count=int(a['ticket_transactions_clean']),fnb_txn_count=int(a['fnb_invoices']),
        attach_rate=float(a['attach_rate']),avg_fnb_revenue_per_fnb_txn=float(a['average_basket']),
        spp_clean=float(a['spt']),data_source='vw_ops_daily_kpi V2; legacy spp_clean field = SPT',
        capacity_reconciled=False,limitations=('Không có chi phí; không tính lợi nhuận.', 'Không xác minh sức chứa; lượng vé chỉ là giả định, không kết luận khả thi.'))


def scenario(engine,user,ck,end,days,**params):
    manager_scope(user,ck)
    from core.what_if import simulate_behavioral_scenario
    baseline=make_baseline(load_finance(engine,user,ck,end,days),ck)
    return simulate_behavioral_scenario(baseline,**params).to_dict()


class ReadOnlyEngine:
    """Narrow adapter for the existing DSS loader's connect() interface."""
    def __init__(self,engine): self.engine=engine
    @contextmanager
    def connect(self):
        with read_transaction(self.engine) as conn: yield conn


def historical_dss(engine,user,ck):
    ck=manager_scope(user,ck)
    from core.dss import load_dss_inputs_from_db,run_dss_from_dataframes
    inputs=load_dss_inputs_from_db(ReadOnlyEngine(engine),cinema_key=ck)
    # Legacy F&B ratios/occupancy are not V2-compatible. Keep RFM, forecast and
    # anomaly audit; use the existing Operations Engine for F&B, and separate reviews.
    return [d.to_dict() for d in run_dss_from_dataframes(
        rfm_profile_df=inputs.get('rfm_profile_df'),
        anomaly_df=inputs.get('anomaly_df'),
        forecast_df=inputs.get('forecast_df'),
        observed_last_date=inputs.get('observed_last_date'),
        member_last_txn_date=inputs.get('member_last_txn_date'),
        reference_date=date.today(),
        mode='historical_audit')]


def forecast_page(engine,user,ck):
    import streamlit as st
    import pandas as pd
    st.header('Dự báo lượng vé — kết quả nghiên cứu đã lưu')
    rows,last=forecast_data(engine,user,ck)
    st.caption(f'Ngày cuối dữ liệu suất chiếu đã lưu: {last or "Chưa xác định"}. Kết quả mô hình V1 được giữ nguyên để tái lập; không dùng làm dự báo vận hành hiện tại.')
    if not rows: st.info('Chưa có kết quả dự báo.'); return
    df=pd.DataFrame(rows)
    metric=st.selectbox('Đại lượng',sorted(df.metric_type.dropna().unique()),key='portal_fc_metric') if df.metric_type.notna().any() else None
    if metric is None: st.info('Thiếu định nghĩa đại lượng.'); return
    df=df[df.metric_type==metric]
    model=st.selectbox('Mô hình',sorted(df.model_name.unique()),key='portal_fc_model')
    mode=st.radio('Tập kết quả',['Kiểm định','Dự báo đã lưu'],horizontal=True,key='portal_fc_mode')
    df=df[(df.model_name==model)&(df.is_test==(mode=='Kiểm định'))].copy()
    if df.empty: st.info('Không có kết quả trong phạm vi chọn.'); return
    if df.duplicated(['target_date','time_slot']).any():
        st.warning('Có nhiều bản ghi cùng ngày/khung giờ. Hiển thị bảng gốc, không cộng trùng.');
    else:
        for slot,grp in df.groupby('time_slot',dropna=False):
            st.caption(f'Khung giờ: {slot}'); st.line_chart(grp.set_index('target_date')[['yhat']])
    st.dataframe(df,hide_index=True,use_container_width=True)
    st.caption('Khoảng yhat_lower/yhat_upper là khoảng ước lượng của mô hình, không mặc định là khoảng tin cậy 95%.')


def rfm_page(engine,user,ck):
    import streamlit as st
    st.header('RFM + K-Means — toàn hệ thống')
    st.caption('Phân cụm hội viên toàn chuỗi; lựa chọn rạp không lọc hồ sơ cụm.')
    profiles,metrics,count,updated=rfm_data(engine,user,ck)
    st.metric('Hội viên được phân cụm',count); st.caption(f'Lần tính gần nhất: {updated}')
    st.dataframe(profiles,hide_index=True,use_container_width=True)
    st.dataframe(metrics,hide_index=True,use_container_width=True)
    st.caption('Silhouette là độ phân tách cụm, không phải độ chính xác dự đoán. Chỉ hiển thị kết quả tổng hợp.')


def whatif_page(engine,user,ck,end,days):
    import streamlit as st
    from app.operations_portal import fmt
    st.header('What-if — mô phỏng theo giả định')
    st.warning('Không dự báo tác động nhân quả, không xác nhận sức chứa và không tự thay đổi giá.')
    finance_res = load_finance(engine,user,ck,end,days)
    try:
        baseline = make_baseline(finance_res, ck)
    except ValueError as exc:
        st.error(
            f"Không đủ dữ liệu nền để chạy mô phỏng ({exc}). "
            f"Kỳ chọn hiện có {finance_res['days_present']}/{days} ngày dữ liệu. "
            "Vui lòng chọn khoảng ngày khác có đủ giao dịch vé và bắp nước."
        )
        return
    price=st.slider('Thay đổi ATP (%)',-30,30,0,key='portal_wif_price')
    volume=st.slider('Thay đổi số vé (%)',-30,30,0,key='portal_wif_volume')
    disc=st.slider('Giảm giá F&B giả định (%)',0,30,0,key='portal_wif_disc')
    boost=st.slider('Thay đổi xác suất mua nhóm cân nhắc (điểm %)',-20,20,0,key='portal_wif_boost')
    if st.button('Tính kịch bản',key='portal_wif_run'):
        from core.what_if import simulate_behavioral_scenario
        r=simulate_behavioral_scenario(baseline,price_change_pct=price/100,volume_change_pct=volume/100,fnb_promo_discount_pct=disc/100,fnb_attach_boost_pp=boost/100).to_dict()
        if not r or not r.get('scenario_metrics'):
            st.error('Không tính được kết quả kịch bản từ dữ liệu nền hiện tại.')
            return
        st.caption('Giả định hành vi mô phỏng: 25% thường mua, 35% không mua, 40% cân nhắc; độ nhạy F&B 0,6; độ co giãn vé 0. Không phải tỷ lệ quan sát thực nghiệm.')
        metric_rows = [
            ('ticket_revenue_clean', 'Doanh thu vé thuần', 'money'),
            ('fnb_revenue_clean', 'Doanh thu bắp nước', 'money'),
            ('total_revenue_clean', 'Tổng doanh thu thuần', 'money'),
            ('ticket_qty_clean', 'Số vé ghi nhận hợp lệ', 'count'),
            ('attach_rate', 'Tỷ lệ giao dịch có mua bắp nước', 'rate'),
        ]
        base_m = r.get('baseline_metrics') or {}
        scen_m = r['scenario_metrics']
        rows_tbl = []
        for k, label, kind in metric_rows:
            bv = base_m.get(k)
            sv = scen_m.get(k)
            diff = (float(sv) - float(bv)) if (bv is not None and sv is not None) else None
            rows_tbl.append({
                'Chỉ số': label,
                'Kỳ nền': fmt(bv, kind),
                'Kịch bản giả định': fmt(sv, kind),
                'Chênh lệch': fmt(diff, kind) if diff is not None else '—',
            })
        st.dataframe(rows_tbl, hide_index=True, use_container_width=True)
        for msg in r['assumptions']+r['limitations']+r['warnings']: st.caption(msg)


def dss_page(engine,user,ck):
    import streamlit as st
    from core.ticket_audit import load_reclassified_ticket_summary
    st.header('DSS và kiểm tra dữ liệu bán vé')
    st.caption('Tái sử dụng tầng kiểm toán giao dịch theo bằng chứng (không đánh dấu vé 0đ hợp lệ là lỗi nghiêm trọng).')
    if st.button('Phân tích lịch sử',key='portal_dss_run'):
        decisions=historical_dss(engine,user,ck)
        if not decisions: st.info('Không có kết quả vượt điều kiện luật hiện tại.')
        for d in decisions:
            with st.container(border=True):
                st.markdown(f"**{d['title']}**")
                st.caption(f"{d['source_model']} | {d['as_of_date']} | {d['severity']}")
                st.write(d['recommendation'])
                exp = d.get('explanation')
                if isinstance(exp, dict):
                    if exp.get('what_happened'):
                        st.markdown(f"- **Hiện trạng:** {exp['what_happened']}")
                    if exp.get('why_triggered'):
                        st.markdown(f"- **Lý do kích hoạt:** {exp['why_triggered']}")
                    if exp.get('why_recommended'):
                        st.markdown(f"- **Cơ sở khuyến nghị:** {exp['why_recommended']}")
                    checks = exp.get('manager_checks') or []
                    if checks:
                        st.markdown("- **Kiểm tra đề xuất:** " + "; ".join(str(c) for c in checks))
                elif exp:
                    st.write(exp)
                ev = d.get('evidence') or {}
                if isinstance(ev, dict) and ev:
                    ev_summary = ', '.join(f"{k}: {v}" for k, v in list(ev.items())[:5])
                    st.caption(f"Bằng chứng tóm tắt: {ev_summary}")
                for note in d['limitations']: st.caption(note)
    st.subheader('Kiểm tra dữ liệu bán vé theo bằng chứng (3 nhóm)')
    audit_res = load_reclassified_ticket_summary(ReadOnlyEngine(engine), cinema_key=ck)
    if audit_res.get('status') != 'OK':
        st.info('Chưa có dữ liệu giao dịch vé để đối chiếu.')
        return
    s = audit_res['summary']
    total_txns = int(s.get('total_txns', 0))
    total_showtimes = int(s.get('total_showtimes', 0))
    priority_txns = int(s.get('priority_action_txns', 0))
    reconcil_txns = int(s.get('reconciliation_txns', 0))
    promo_txns = int(s.get('promo_info_txns', 0))
    valid_promo_txns = int(s.get('valid_promotion_txns', 0))
    review_showtimes = int(s.get('review_required_showtimes', 0))
    confirmed_showtimes = int(s.get('confirmed_error_showtimes', 0))
    reconcil_showtimes = int(s.get('reconciliation_showtimes', 0))
    action_txns = priority_txns + reconcil_txns
    action_txn_rate = (action_txns / total_txns * 100.0) if total_txns else 0.0
    review_showtime_rate = (review_showtimes / total_showtimes * 100.0) if total_showtimes else 0.0
    promo_txn_rate = (promo_txns / total_txns * 100.0) if total_txns else 0.0

    c1, c2, c3 = st.columns(3)
    with c1:
        with st.container(border=True):
            st.markdown('**1. Cần xử lý ưu tiên**')
            st.metric('Giao dịch lỗi có bằng chứng', f'{priority_txns:,} / {total_txns:,}', f'{(priority_txns / total_txns * 100.0) if total_txns else 0.0:.2f}%')
            st.caption(f'Suất chiếu liên quan: {confirmed_showtimes:,} / {total_showtimes:,}. Chỉ gồm sai dữ liệu cấu trúc hoặc lỗi đã đối soát và xác nhận.')
    with c2:
        with st.container(border=True):
            st.markdown('**2. Cần đối chiếu**')
            st.metric('Giao dịch cần kiểm tra', f'{reconcil_txns:,} / {total_txns:,}', f'{(reconcil_txns / total_txns * 100.0) if total_txns else 0.0:.2f}%')
            st.caption(
                f'Suất chiếu liên quan: {reconcil_showtimes:,} / {total_showtimes:,}. '
                f'Gồm {int(s.get("revenue_diff_txns", 0)):,} chênh lệch doanh thu '
                f'(trong đó {int(s.get("revenue_over_list_txns", 0)):,} thực thu vượt giá niêm yết thiếu thông tin phụ phí) '
                f'và {int(s.get("group_qty_txns", 0)):,} giao dịch số lượng lớn.'
            )
    with c3:
        with st.container(border=True):
            st.markdown('**3. Thông tin khuyến mãi**')
            st.metric('Vé 0đ / ưu đãi chưa đủ chứng từ', f'{promo_txns:,} / {total_txns:,}', f'{promo_txn_rate:.2f}%')
            st.caption(
                f'Đã xác minh nguồn: {valid_promo_txns:,}. '
                f'Khớp giảm 100%: {int(s.get("discount_math_matched_txns", 0)):,}; '
                f'vé 0đ thiếu mã/điểm: {int(s.get("unverified_zero_price_txns", 0)):,}. Không mặc định là lỗi.'
            )

    st.markdown(
        f"**Tỷ lệ giao dịch cần đối chiếu/xử lý:** **{action_txn_rate:.2f}%** ({action_txns:,}/{total_txns:,} giao dịch) "
        f"| **Tỷ lệ suất chiếu liên quan:** **{review_showtime_rate:.2f}%** ({review_showtimes:,}/{total_showtimes:,} suất)."
    )

    if not audit_res['showtimes'].empty:
        with st.expander('Mở chi tiết suất chiếu cần xử lý / đối chiếu (tối đa 20 suất ưu tiên)', expanded=False):
            disp = audit_res['showtimes'].rename(columns={
                'cinema_name': 'Rạp', 'full_date': 'Ngày', 'movie_title': 'Phim',
                'time_of_day': 'Giờ chiếu', 'room_name': 'Phòng',
                'reconciliation_txns': 'Cần đối chiếu', 'confirmed_error_txns': 'Lỗi xác nhận',
                'estimated_impact_vnd': 'Giá trị đối chiếu (đ)', 'severity_level': 'Mức độ',
            })
            cols_show = [c for c in ['Rạp', 'Ngày', 'Phim', 'Giờ chiếu', 'Phòng', 'Cần đối chiếu', 'Lỗi xác nhận', 'Giá trị đối chiếu (đ)', 'Mức độ'] if c in disp.columns]
            st.dataframe(disp[cols_show].head(20), hide_index=True, use_container_width=True)

    with st.expander('Thông tin khuyến mãi & vé 0đ cần bổ sung chứng từ (không mặc định lỗi)', expanded=False):
        st.markdown(
            f"- Giao dịch vé 0đ chưa có mã voucher/đổi điểm trong nguồn dữ liệu: **{int(s.get('unverified_zero_price_txns', 0)):,}**\n"
            f"- Giao dịch khớp phép tính giảm giá (chưa có mã chương trình): **{int(s.get('discount_math_matched_txns', 0)):,}**\n"
            f"- Giao dịch khuyến mãi đã xác minh nguồn: **{valid_promo_txns:,}**\n"
            "- Việc nên làm: bổ sung đối chiếu voucher/đổi điểm thành viên ở kỳ vận hành tiếp theo; không coi vé 0đ là sự cố nếu không có bằng chứng vô hiệu."
        )

    with st.expander('Tóm tắt số liệu kiểm định (dành cho nghiên cứu)', expanded=False):
        audit_rows = [
            ('Tổng giao dịch vé', f"{total_txns:,}"),
            ('Không phát hiện bất thường', f"{int(s.get('no_anomaly_detected_txns', 0)):,}"),
            ('Khớp phép tính giảm giá', f"{int(s.get('discount_math_matched_txns', 0)):,}"),
            ('Khuyến mãi đã xác minh nguồn', f"{valid_promo_txns:,}"),
            ('Cần xử lý ưu tiên', f"{priority_txns:,}"),
            ('Cần đối chiếu', f"{reconcil_txns:,}"),
            ('Thông tin khuyến mãi / vé 0đ', f"{promo_txns:,}"),
            ('Suất chiếu cần rà soát', f"{review_showtimes:,} / {total_showtimes:,}"),
        ]
        st.dataframe([{'Chỉ số': k, 'Giá trị': v} for k, v in audit_rows], hide_index=True, use_container_width=True)
