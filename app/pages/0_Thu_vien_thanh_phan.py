"""UI component showcase: original eleven demonstration groups, fixed sample data.
Integrated into the single application; no database writes.
"""
from __future__ import annotations

import time
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))
import pandas as pd
import streamlit as st
from app.main import require_unified_user, render_sidebar_navigation, render_standard_filters
from app.unified_config import HOME, legacy_identity
from app.ui.theme import setup_page
from app.ui.format import (format_currency,format_decimal,format_percent,format_date,
                           format_weekday,format_date_with_weekday,format_delta)
from app.ui.charts import plot_occupancy_heatmap,plot_sentiment_donut
from app.ui.components import (KPI_DICTIONARY,kpi_card,formula_tip,badge,data_source_tag,
    section_header,summary_line,empty_state,notice,run_job,confirm_dialog,data_table,page_header)

setup_page('Thư viện thành phần UI — Cinema Analytics','🧩')
_,user=require_unified_user()
render_sidebar_navigation(legacy_identity(user))
page_header('Thư viện UI','Thư viện thành phần giao diện','Dữ liệu cố định để kiểm thử thiết kế, không đọc hay ghi bảng nghiệp vụ.',user=None)
if st.button('Quay lại trang chủ'):
    st.switch_page(HOME)

section_header('1. Thẻ KPI và công thức','Minh họa chỉ số, xu hướng, tooltip và cảnh báo')
for specs in ([('revenue',1850000000,.085),('tickets',21750,.123),('occupancy',.684,-.021),('atp',85050,0)],
              [('revpas',58200,.042),('fnb_attach_rate',.426,.038),('sph',38500,.05),('anomaly_count',4,.33)]):
    for col,(key,value,delta) in zip(st.columns(4),specs):
        with col:
            if key=='anomaly_count':
                kpi_card(kpi_key=key,value=value,delta=delta,reverse_delta_color=True)
            else:
                kpi_card(kpi_key=key,value=value,delta=delta,compact_currency=(key=='revenue'))
            formula_tip(key)
st.caption('Công thức trong thư viện UI minh họa định nghĩa gốc; KPI vận hành chuẩn xem tại Vận hành và F&B.')

section_header('2. Huy hiệu và mức độ ưu tiên')
a,b=st.columns(2)
with a:
    st.markdown('##### Mức độ ưu tiên')
    st.markdown(' '.join(badge(label,level=level) for label,level in [('Rất cao','critical'),('Cao','high'),('Trung bình','medium'),('Thấp','low')]),unsafe_allow_html=True)
with b:
    st.markdown('##### Trạng thái')
    st.markdown(' '.join(badge(label,level=level) for label,level in [('Đã khóa số','success'),('Chờ duyệt','warning'),('Bất thường','danger'),('Đang chạy','info'),('Bản nháp','secondary')]),unsafe_allow_html=True)

section_header('3. Thẻ nguồn dữ liệu')
st.markdown(' · '.join(data_source_tag(tag) for tag in ('MOCK','MANUAL','SYSTEM')),unsafe_allow_html=True)
st.caption('Mô phỏng · Nhập thủ công · Kho dữ liệu')

section_header('4. Tiêu đề phân mục và dòng tóm tắt')
summary_line([('Cụm rạp','3 rạp'),('Tổng phòng chiếu','15'),('Tổng suất trong kỳ','450'),('Doanh thu gộp','1.850.000.000 đ'),('Trạng thái','Ví dụ kiểm thử')])

section_header('5. Thông báo và trạng thái trống')
a,b=st.columns(2)
with a:
    notice('Minh họa thông báo thông tin.',type='info')
    notice('Minh họa đối soát thành công.',type='success')
    notice('Minh họa dữ liệu cần kiểm tra.',type='warning')
    notice('Minh họa lỗi dữ liệu cần xử lý.',type='danger')
with b:
    empty_state(message='Không có dữ liệu phù hợp với bộ lọc.',icon='📭',action_label='Làm mới bộ lọc',on_action=lambda:st.toast('Đã làm mới bộ lọc!'))

section_header('6. Biểu đồ Plotly và Heatmap')
a,b=st.columns([1.6,1.2])
with a:
    heatmap_df=pd.DataFrame([[35.2,52,78.4,95,82.5],[22,41.5,65,88,71],[15.5,28,45,84.5,60],[42,68.5,89,98.5,91],[18,32,50.5,76,55]],
       index=['Phòng 1 (IMAX)','Phòng 2 (Gold Class)','Phòng 3 (Standard)','Phòng 4 (Standard)','Phòng 5 (VIP)'],
       columns=['09:30 (Sáng)','13:00 (Trưa)','16:30 (Chiều)','19:45 (Tối)','22:15 (Đêm)'])
    st.plotly_chart(plot_occupancy_heatmap(heatmap_df,title='Tỷ lệ lấp đầy theo phòng và khung giờ (%)',height=380),use_container_width=True)
with b:
    st.plotly_chart(plot_sentiment_donut({'Tích cực':1420,'Trung tính':380,'Tiêu cực':150},title='Phân bố cảm xúc đánh giá rạp',height=380),use_container_width=True)

section_header('7. Bảng dữ liệu và xuất CSV / Excel')
sample=pd.DataFrame([
    {'Mã suất':'SC-101','Phim':'Mai','Cụm rạp':'CGV Landmark 81','Phòng':'P1 - IMAX','Khung giờ':'19:45','Vé bán':245,'Doanh thu (đ)':28500000,'Lấp đầy':'98,0%','Nguồn':'MOCK'},
    {'Mã suất':'SC-102','Phim':'Đào, Phở và Piano','Cụm rạp':'CGV Vincom Đồng Khởi','Phòng':'P2','Khung giờ':'19:00','Vé bán':180,'Doanh thu (đ)':17100000,'Lấp đầy':'90,0%','Nguồn':'MOCK'},
    {'Mã suất':'SC-103','Phim':'Kung Fu Panda 4','Cụm rạp':'CGV Pearl Plaza','Phòng':'P1','Khung giờ':'16:30','Vé bán':95,'Doanh thu (đ)':9750000,'Lấp đầy':'47,5%','Nguồn':'MOCK'},
])
data_table(sample,download_name='danh_sach_suat_chieu_mau.csv',allow_download=True,key='sample_table')

section_header('8. Tác vụ và xác nhận')
a,b=st.columns(2)
with a:
    def demo_job():
        time.sleep(.3)
        return 'Mô phỏng thành công.'
    run_job(job_name='Mô phỏng đồng bộ',func=demo_job,button_label='Chạy mô phỏng Job ETL',success_message='Mô phỏng thành công, không ghi dữ liệu.')
with b:
    if confirm_dialog(title='Minh họa xác nhận',message='Thao tác chỉ minh họa, không ghi database.',confirm_label='Đồng ý',cancel_label='Hủy',key='confirm_demo'):
        st.success('Đã xác nhận thao tác mô phỏng.')

section_header('9. Từ điển KPI')
st.dataframe(pd.DataFrame([{'Mã chỉ số':k,'Tên chỉ số':v['name'],'Công thức tính':v['formula'],'Đơn vị':v.get('unit','-'),'Ý nghĩa':v['tooltip']} for k,v in KPI_DICTIONARY.items()]),use_container_width=True,hide_index=True)

section_header('10. Thanh bộ lọc chuẩn')
a,b=st.tabs(['Bộ lọc toàn hệ thống','Bộ lọc cố định rạp (demo giao diện)'])
with a:
    st.write(render_standard_filters(key_prefix='demo_mgr_'))
with b:
    st.write(render_standard_filters(fixed_cinema_key=1,key_prefix='demo_staff_'))
st.caption('Bộ lọc cố định chỉ minh họa cách hiển thị; không phải phân quyền tài khoản.')

section_header('11. Quy chuẩn định dạng số và ngày')
st.table(pd.DataFrame([{'Khoản mục':k,'Kết quả':v} for k,v in [
    ('Tiền đầy đủ',format_currency(1234567)),('Tiền rút gọn (Tỷ)',format_currency(1850000000,compact=True)),
    ('Tiền rút gọn (Triệu)',format_currency(25400000,compact=True)),('Số thập phân',format_decimal(1234.56,decimals=2)),
    ('Phần trăm',format_percent(.754)),('Ngày',format_date('2026-11-16')),('Thứ',format_weekday('2026-11-16')),
    ('Ngày và thứ',format_date_with_weekday('2026-11-16')),('Delta tăng',format_delta(.052)['text']),
    ('Delta giảm',format_delta(-.031)['text']),('Delta bất thường',format_delta(.05,reverse_color=True)['text'])]]))
st.success('Hoàn tất thư viện thành phần giao diện.')
