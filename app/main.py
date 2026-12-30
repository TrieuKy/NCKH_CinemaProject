"""Single authenticated entrypoint for legacy and V2 research functions.
Start through scripts/run_cinema.py; no role or cinema restrictions after login.
Legacy role fields are compatibility adapters, not actual database role changes.
"""
from __future__ import annotations
import html as _html
import os
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))
import streamlit as st
from app.unified_config import (TARGET, HOME, PAGE_GROUPS, LEGACY_ANALYSIS,
                                REQUIRED_RELATIONS, assert_runtime, legacy_identity)
from app.ui.theme import setup_page
from app.ui.format import format_date
from app.ui.components import page_header, section_header, kpi_card, notice
from app.ui.auth import init_session_state, login_user, logout_user, get_current_user
from app.operations_portal_access import authenticate, refresh_user, read_transaction

CINEMA_MAP={1:'CGV Landmark 81',2:'CGV Vincom Đồng Khởi',3:'CGV Pearl Plaza'}


def get_unified_engine():
    # The legacy DAL and V2 pages share the same cached engine, pinned by launcher.
    from app.data_access import get_db_engine
    assert_runtime(os.environ)
    engine=get_db_engine()
    assert_runtime(os.environ,engine.url.database)
    engine.hide_parameters=True
    return engine


def verify_database(engine):
    from sqlalchemy import text
    with read_transaction(engine) as conn:
        assert_runtime(os.environ,engine.url.database,conn.execute(text('SELECT current_database()')).scalar_one())
        missing=[r for r in REQUIRED_RELATIONS if conn.execute(text('SELECT to_regclass(:name)'),{'name':'cinema_dw.'+r}).scalar_one_or_none() is None]
        if missing:
            raise RuntimeError('Thiếu bảng/view V2: '+', '.join(missing))
        if conn.execute(text('SELECT count(*) FROM cinema_dw.dim_cinema')).scalar_one() < 1:
            raise RuntimeError('Chưa có danh mục rạp.')
        if conn.execute(text('SELECT count(*) FROM cinema_dw.vw_ops_product_catalog WHERE is_v2')).scalar_one() != 27:
            raise RuntimeError('Danh mục sản phẩm V2 chưa được cài đặt đầy đủ.')


def end_session():
    logout_user()
    st.session_state.clear()


def live_session(engine):
    old=get_current_user()
    if not old or st.session_state.get('unified_uid') != str(old.get('user_id')):
        # Reject injected/expired or legacy sessions not established by unified login.
        if old or st.session_state.get('unified_uid'):
            end_session()
        return None
    user=refresh_user(engine,str(old['user_id']))
    if user is None or user.username != old.get('username'):
        end_session()
        return None
    return user


def require_unified_user():
    try:
        engine=get_unified_engine()
        user=live_session(engine)
    except Exception:
        st.error('Không thể xác minh tài khoản hoặc database V2.'); st.stop()
    if user is None:
        st.error('Vui lòng đăng nhập lại.'); st.stop()
    return engine,user


def render_login_screen():
    setup_page('Cinema Analytics — Đăng nhập','🎬')
    _,center,_=st.columns([1,1.6,1])
    with center:
        st.markdown('''<div style="text-align:center;margin-top:36px;margin-bottom:24px;">
          <h1 style="color:#0F172A;font-size:24px;font-weight:800;">CINEMA ANALYTICS</h1>
          <p style="color:#475569;font-size:14px;">Hệ thống phân tích và hỗ trợ quyết định rạp phim</p></div>''',unsafe_allow_html=True)
        with st.container(border=True):
            with st.form('login_form',clear_on_submit=True):
                st.markdown('##### Đăng nhập hệ thống')
                username=st.text_input('Tên đăng nhập:',max_chars=50)
                password=st.text_input('Mật khẩu:',type='password')
                submitted=st.form_submit_button('Đăng nhập',type='primary',use_container_width=True)
            if submitted:
                try:
                    user=authenticate(get_unified_engine(),username,password)
                except Exception:
                    st.error('Không thể xác thực tài khoản. Kiểm tra database V2.'); return
                if user is None:
                    st.error('Tên đăng nhập hoặc mật khẩu không đúng, hoặc tài khoản đã khóa.'); return
                end_session()
                login_user(legacy_identity(user))
                st.session_state['unified_uid']=user.user_id
                st.rerun()
        st.caption('Bản nghiên cứu cục bộ: mọi tài khoản hợp lệ truy cập cùng chức năng. Không dùng tài khoản demo.')


def render_sidebar_navigation(user: dict[str, Any]):
    # Called by existing pages as well as new pages; central main verifies login first.
    with st.sidebar:
        st.markdown('''<div class="sidebar-brand-box"><div><div class="sidebar-brand-title">CINEMA ANALYTICS</div><div class="sidebar-brand-sub">Nền tảng hỗ trợ quyết định</div></div></div>''',unsafe_allow_html=True)
        for group,pages in PAGE_GROUPS:
            st.markdown(f'<div class="sidebar-section-label">{_html.escape(group)}</div>',unsafe_allow_html=True)
            for path,label,_ in pages:
                st.page_link(path,label=label)
        username=_html.escape(str(user.get('username','Người dùng')))
        st.markdown(f'''<div class="sidebar-user-card"><div class="sidebar-user-name">{username}</div><div style="font-size:12px;color:#475569;margin-top:4px;">Không gian nghiên cứu toàn hệ thống</div></div>''',unsafe_allow_html=True)
        st.caption('Dữ liệu V2 • cục bộ • mọi tài khoản có cùng chức năng')
        if st.button('Đăng xuất',key='unified_logout',use_container_width=True):
            end_session(); st.rerun()


def render_standard_filters(user_role='MANAGER',fixed_cinema_key=None,show_cinema=True,show_date=True,show_source=True,key_prefix='filter_'):
    """Compatible filter component for existing UI library; no role gate.
    A fixed cinema is only a presentation/demo option, not authorization.
    """
    result={}
    with st.container(border=True):
        st.caption('BỘ LỌC DỮ LIỆU')
        cols=st.columns(3)
        if show_cinema:
            with cols[0]:
                if fixed_cinema_key is not None:
                    if fixed_cinema_key not in CINEMA_MAP: raise ValueError('Rạp không hợp lệ')
                    ck=fixed_cinema_key
                    st.selectbox('Rạp:',[CINEMA_MAP[ck]],disabled=True,key=key_prefix+'cinema_fixed')
                else:
                    ck=st.selectbox('Rạp:',[None,*CINEMA_MAP],format_func=lambda k:CINEMA_MAP.get(k,'Tất cả cụm rạp'),key=key_prefix+'cinema_select')
                result.update(cinema_key=ck,cinema_name=CINEMA_MAP.get(ck,'Tất cả cụm rạp'))
        if show_date:
            with cols[1]:
                preset=st.selectbox('Khoảng thời gian:',['30 ngày gần nhất','7 ngày gần nhất','Hôm nay','Tháng này','Quý này','Tùy chọn...'],key=key_prefix+'date_preset')
                today=date.today(); end=today
                if preset=='Hôm nay': start=today
                elif preset=='7 ngày gần nhất': start=today-timedelta(days=6)
                elif preset=='30 ngày gần nhất': start=today-timedelta(days=29)
                elif preset=='Tháng này': start=today.replace(day=1)
                elif preset=='Quý này': start=today.replace(month=((today.month-1)//3)*3+1,day=1)
                else:
                    dates=st.date_input('Chọn ngày bắt đầu - kết thúc:',value=(today-timedelta(days=29),today),key=key_prefix+'custom_dates')
                    if isinstance(dates,(tuple,list)) and dates: start,end=dates[0],dates[-1]
                    elif isinstance(dates,date): start=end=dates
                    else: start=end=today
                result.update(start_date=start,end_date=end,date_label=f'{format_date(start)} → {format_date(end)}')
        if show_source:
            with cols[2]:
                result['source']=st.selectbox('Nguồn dữ liệu:',[None,'MOCK','MANUAL'],format_func=lambda x:{None:'Tất cả','MOCK':'Dữ liệu mô phỏng nghiên cứu','MANUAL':'Báo cáo quản lý nhập tay'}[x],key=key_prefix+'source_select')
    return result


def render_home_page(user: dict[str,Any]):
    from sqlalchemy import text
    from core.operations import aggregate_kpis
    from app.operations_portal import fmt
    engine=get_unified_engine()
    render_sidebar_navigation(user)
    page_header('Trang chủ',f"Xin chào, {user['username']}!",'Tổng quan dữ liệu và hỗ trợ quyết định tại rạp.',user=None)
    ck=st.selectbox('Xem theo cụm rạp:',[None,*CINEMA_MAP],format_func=lambda k:CINEMA_MAP.get(k,'Tất cả cụm rạp'),key='unified_home_cinema')
    with read_transaction(engine) as conn:
        where=' WHERE cinema_key=:ck' if ck is not None else ''
        params={'ck':ck} if ck is not None else {}
        last=conn.execute(text('SELECT max(full_date) FROM cinema_dw.vw_ops_daily_kpi_v2'+where),params).scalar_one_or_none()
        if last is None:
            st.info('Chưa có dữ liệu giao dịch.'); return
        start=last-timedelta(days=6)
        rows=conn.execute(text('SELECT * FROM cinema_dw.vw_ops_daily_kpi_v2 WHERE full_date BETWEEN :start AND :end'+(' AND cinema_key=:ck' if ck is not None else '')),{**params,'start':start,'end':last}).mappings().all()
        metrics=aggregate_kpis(rows)
        report_count=conn.execute(text('SELECT count(*) FROM cinema_dw.daily_manager_report WHERE report_date=:today'+(' AND cinema_key=:ck' if ck is not None else '')),{**params,'today':date.today()}).scalar_one()
        report_last=conn.execute(text('SELECT max(report_date) FROM cinema_dw.daily_manager_report'+where),params).scalar_one_or_none()
        fc_last=conn.execute(text('SELECT max(target_date) FROM cinema_dw.forecast_result WHERE is_test=FALSE'+(' AND cinema_key=:ck' if ck is not None else '')),params).scalar_one_or_none()
        review_last=conn.execute(text('SELECT max(published_date) FROM cinema_dw.review_raw'+where),params).scalar_one_or_none()
    section_header('Số liệu giao dịch V2',f'{format_date(start)} – {format_date(last)} · Dữ liệu mô phỏng nghiên cứu (cập nhật đến {format_date(last)})')
    notice(
        f'<strong>Phạm vi dữ liệu mô phỏng:</strong> Khối KPI 7 ngày trên dùng bộ dữ liệu giao dịch POS mô phỏng nghiên cứu (cập nhật đến ngày <strong>{format_date(last)}</strong>), '
        f'tách biệt với báo cáo nhập tay hàng ngày (cập nhật gần nhất: <strong>{format_date(report_last) if report_last else "Chưa có"}</strong>).',
        type='info',
    )
    labels=(('Doanh thu vé thuần','ticket_revenue_clean','money'),('Doanh thu bắp nước','fnb_revenue_clean','money'),('Số vé ghi nhận','recorded_tickets','count'),('Chi tiêu bắp nước / vé','spp_proxy','money'),('Tỷ lệ giao dịch có mua bắp nước','attach_rate','rate'))
    for col,(label,key,kind) in zip(st.columns(5),labels):
        with col: kpi_card(label,fmt(metrics[key],kind))
    st.caption(f"Số vé ghi nhận gồm {fmt(metrics['paid_tickets'],'count')} vé có thanh toán và {fmt(metrics['zero_price_tickets'],'count')} vé 0đ (khuyến mãi/ưu đãi). Không cộng báo cáo nhập tay; số vé ghi nhận không phải lượt khách thực tế qua cổng soát vé.")
    section_header('Tình trạng vận hành')
    for col,label,value in zip(st.columns(4),('Dữ liệu POS cập nhật đến','Báo cáo cuối ngày hôm nay','Ngày cuối dự báo đã lưu','Ngày đánh giá mới nhất'),(format_date(last),str(report_count),format_date(fc_last) if fc_last else 'Chưa có',format_date(review_last) if review_last else 'Chưa có')):
        with col: kpi_card(label,value)
    st.caption('Ngày cuối dự báo không xác nhận dự báo còn hiệu lực. Kiểm tra trang Dự báo để xem độ mới và chất lượng.')
    section_header('Thao tác nhanh')
    for col,path,label in zip(st.columns(4),('pages/9_Doanh_thu_V2.py','pages/12_Operations_Hub.py','pages/8_Bao_cao_cuoi_ngay.py','pages/4_Review_Analytics.py'),('Doanh thu','Vận hành & F&B','Báo cáo cuối ngày','Phản hồi khách hàng')):
        with col: st.page_link(path,label=label)


def main():
    st.set_page_config(page_title='Cinema Analytics DW — Hệ thống phân tích rạp phim',page_icon='🎬',layout='wide')
    try:
        assert_runtime(os.environ)
        if not hasattr(st,'navigation') or not hasattr(st,'Page'):
            raise RuntimeError('Cần Streamlit >= 1.36.')
        engine=get_unified_engine()
        # Verify on every rerun before routing; never silently fall back to V1 DB.
        verify_database(engine)
        init_session_state()
        user=live_session(engine)
    except Exception as exc:
        st.error('Không thể khởi động hệ thống nghiên cứu V2.')
        if isinstance(exc,RuntimeError): st.write(str(exc))
        else: st.caption(type(exc).__name__)
        st.caption('Khởi động bằng python scripts/run_cinema.py. Không sửa DB_NAME trong .env.')
        st.stop()
    if user is None:
        st.navigation([st.Page(render_login_screen,title='Đăng nhập',default=True)],position='hidden').run()
        return
    # A single navigation registry exposes all old and new pages only after login.
    pages=[st.Page(path,title=label,url_path=url,default=(path==HOME)) for _,group in PAGE_GROUPS for path,label,url in group]
    chosen=st.navigation(pages,position='hidden')
    st.markdown('<style>.page-breadcrumb > div:last-child {display:none}</style>',unsafe_allow_html=True)
    if chosen.url_path in LEGACY_ANALYSIS:
        st.warning('Đối chiếu nghiên cứu: trang giữ công thức V1 trên cùng dữ liệu V2. SPP, Attach Rate và Occupancy có thể khác định nghĩa V2. Không sử dụng làm chỉ số vận hành chuẩn.')
    chosen.run()


if __name__=='__main__':
    main()
