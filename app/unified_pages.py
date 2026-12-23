"""Shared shell for the integrated V2 functions, reusing the V1 visual theme."""
from __future__ import annotations
import streamlit as st
from app.main import require_unified_user, render_sidebar_navigation
from app.ui.theme import setup_page
from app.ui.components import page_header
from app.unified_config import legacy_identity
from app.operations_portal_access import FINANCE, OPERATIONS, REVIEWS
from app.operations_portal import choose_cinema, choose_period, finance_overview, operations_page, reviews_page


def render(kind):
    titles={'revenue':'Tổng quan kinh doanh','whatif':'Mô phỏng kinh doanh','dss':'DSS và kiểm tra dữ liệu',
            'operations':'Vận hành và F&B','reviews':'Chủ đề và cải thiện phục vụ','users':'Quản lý tài khoản'}
    setup_page(titles[kind]+' — Cinema Analytics','🎬')
    engine,user=require_unified_user()
    render_sidebar_navigation(legacy_identity(user))
    page_header(titles[kind],titles[kind],'Cinema Analytics • Dữ liệu nghiên cứu V2',user=None)
    try:
        if kind=='users':
            from app.operations_users import render_users
            render_users(engine,user); return
        route={'operations':OPERATIONS,'reviews':REVIEWS}.get(kind,FINANCE)
        ck=choose_cinema(engine,user,route)
        if kind=='revenue': finance_overview(engine,user,ck)
        elif kind=='operations': operations_page(engine,user,ck)
        elif kind=='reviews': reviews_page(engine,user,ck)
        elif kind=='whatif':
            from app.operations_revenue import whatif_page
            end,days=choose_period(engine,user,FINANCE,ck)
            whatif_page(engine,user,ck,end,days)
        elif kind=='dss':
            from app.operations_revenue import dss_page
            dss_page(engine,user,ck)
    except (PermissionError,ValueError) as exc:
        st.warning(str(exc))
    except Exception as exc:
        import logging
        logging.getLogger(__name__).exception('Unified V2 page failed: %s',kind)
        st.error('Không thể tải chức năng. Kiểm tra log và kết nối V2. Loại lỗi: '+type(exc).__name__)
