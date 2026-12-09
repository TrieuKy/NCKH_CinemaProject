"""Local research preview only. Not an authenticated production page."""
from datetime import timedelta
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import streamlit as st
from sqlalchemy import create_engine, text
from core.operations import aggregate_kpis
from core.recommendations import recommend
from etl.db import get_engine

TARGET = 'cinema_dw_migration_test'

@st.cache_data(ttl=120, show_spinner=False)
def read_data():
    base = get_engine()
    engine = create_engine(base.url.set(database=TARGET), pool_pre_ping=True)
    try:
        with engine.begin() as conn:
            conn.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
            if conn.execute(text('SELECT current_database()')).scalar_one() != TARGET:
                raise RuntimeError('Sai database thử nghiệm')
            rows = [dict(r) for r in conn.execute(text('SELECT * FROM cinema_dw.vw_ops_daily_kpi ORDER BY full_date')).mappings()]
            days = dict(conn.execute(text('SELECT full_date,is_holiday FROM cinema_dw.dim_date')).all())
        totals = aggregate_kpis(rows)
        for key, expected in {'ticket_transactions_raw':458804,'admits_proxy':805664,'fnb_revenue_clean':28964511000,'fnb_invoices':241015}.items():
            if totals[key] != expected:
                raise RuntimeError('Sai baseline V2: '+key)
        return rows, days
    finally:
        engine.dispose()
        base.dispose()


def fmt(value, style):
    if value is None:
        return 'Chưa xác định'
    if style == 'rate':
        return f'{float(value)*100:.2f}%'.replace('.', ',')
    return f'{float(value):,.0f}'.replace(',', '.') + ('đ' if style == 'money' else '')


def main():
    st.set_page_config(page_title='Cinema Operations – Research Preview', layout='wide')
    st.title('Tổng quan vận hành rạp')
    st.warning('Bản thử nghiệm nội bộ trên dữ liệu mô phỏng V2; chưa có xác thực người dùng. Không chia sẻ ra mạng. Kết quả ML cũ chưa được cập nhật.')
    if st.button('Đọc lại dữ liệu'):
        read_data.clear()
    try:
        with st.spinner('Đang tổng hợp dữ liệu lịch sử...'):
            rows, days = read_data()
    except Exception as exc:
        st.error(f'Không thể đọc hoặc đối soát dữ liệu: {exc}')
        st.stop()
    cinemas = {r['cinema_id']:r['cinema_name'] for r in rows}
    cinema = st.selectbox('Rạp', sorted(cinemas), format_func=lambda x: f'{cinemas[x]} ({x})')
    subset = [r for r in rows if r['cinema_id']==cinema]
    first, last = min(r['full_date'] for r in subset), max(r['full_date'] for r in subset)
    if last-first < timedelta(days=13):
        st.error('Chưa đủ 14 ngày dữ liệu để so sánh.'); st.stop()
    end = st.date_input('Ngày cuối kỳ phân tích (7 ngày)', last, min_value=first+timedelta(days=13), max_value=last)
    start = end-timedelta(days=6)
    prev = start-timedelta(days=7)
    cur = [r for r in subset if start<=r['full_date']<=end]
    ref = [r for r in subset if prev<=r['full_date']<start]
    comparable = (len(cur)==len(ref)==7 and len({r['full_date'] for r in cur})==len({r['full_date'] for r in ref})==7 and all(start+timedelta(days=i) in days and prev+timedelta(days=i) in days and days[start+timedelta(days=i)]==days[prev+timedelta(days=i)] for i in range(7)))
    a,b = aggregate_kpis(cur),aggregate_kpis(ref)
    st.caption(f'Kỳ phân tích: {start:%d/%m/%Y} – {end:%d/%m/%Y} | Kỳ tham chiếu: {prev:%d/%m/%Y} – {(start-timedelta(days=1)):%d/%m/%Y}. Ngày dữ liệu cuối: {last:%d/%m/%Y}.')
    st.caption('So sánh sơ bộ cùng thứ và cờ ngày lễ; chưa kiểm soát đầy đủ cơ cấu phim, nhu cầu hay năng lực phục vụ.')
    if not comparable: st.warning('Hai kỳ chưa đủ điều kiện so sánh.')
    metrics = [('spp_proxy','SPP (ước tính theo vé)','money'),('admits_proxy','Số vé sạch','count'),('attach_rate','Tỷ lệ mua F&B','rate'),('premium_rate','Tỷ lệ Premium','rate'),('flavor_upgrade_rate','Tỷ lệ up vị','rate'),('addon_rate','Tỷ lệ mua thêm','rate'),('combo_penetration','Tỷ lệ hóa đơn có combo','rate'),('atp','Giá vé bình quân','money')]
    cols=st.columns(3)
    for col,(key,label,style) in zip(cols,metrics[:3]):
        col.metric(label,fmt(a[key],style))
    st.subheader('So sánh chỉ số với kỳ trước')
    table=[]
    for key,label,style in metrics:
        x,y=a[key],b[key]
        delta='—'
        if x is not None and y is not None:
            if style=='rate': delta=f'{float(x-y)*100:+.2f} điểm %'
            elif y>0: delta=f'{float((x-y)/y)*100:+.2f}%'
        table.append({'Chỉ số':label,'Kỳ phân tích':fmt(x,style),'Kỳ tham chiếu':fmt(y,style),'Chênh lệch':delta})
    st.dataframe(table,hide_index=True,use_container_width=True)
    st.subheader('Mục tiêu vận hành (tùy chọn)')
    st.caption('Mục tiêu do người dùng nhập để thử nghiệm, không phải chỉ tiêu CGV. Nếu không nhập, dùng kỳ tham chiếu.')
    use_target=st.checkbox('Sử dụng mục tiêu SPP và/hoặc số vé')
    targets={}
    if use_target:
        spp=st.number_input('SPP mục tiêu (đ; 0 = không đặt)',min_value=0,value=0,step=1000)
        admits=st.number_input('Số vé mục tiêu trong 7 ngày (0 = không đặt)',min_value=0,value=0,step=100)
        if spp: targets['spp_proxy']=spp
        if admits: targets['admits_proxy']=admits
    ready=st.checkbox('Giả định đã xác nhận nhu cầu khách, khả năng phục vụ và hàng hóa (chỉ mô phỏng)')
    advice=recommend(a,b,comparable=comparable,targets=targets,service_ready=ready)
    st.subheader('Gợi ý hỗ trợ quyết định')
    labels={'TRIAL':'Đề xuất thử nghiệm','CHECK_CONTEXT':'Cần kiểm tra điều kiện','MONITOR':'Duy trì theo dõi','HOLD':'Chưa nên can thiệp'}
    for item in advice:
        with st.container(border=True):
            st.markdown(f"**{item['kpi']} — {labels.get(item['status'],item['status'])}**")
            st.write(item['reason'])
            st.write('Hành động: '+item['action'])
            st.caption('Đo lường: '+item['measure'])
    st.caption('Không xác nhận hiệu quả nhân quả, không tự điều chỉnh giá hoặc lịch chiếu. Occupancy chưa đủ dữ liệu; MKT/Movie chưa được xác nhận điều kiện.')

if __name__=='__main__':
    main()
