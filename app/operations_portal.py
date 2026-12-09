"""Authenticated, localhost research portal: separate finance and operations workspaces."""
from __future__ import annotations

import sys
import time
from datetime import timedelta
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))

import pandas as pd
import streamlit as st

from app.operations_portal_access import (
    TARGET, FINANCE, OPERATIONS, REVIEWS, ROUTES,
    authenticate, refresh_user, create_trial_engine,
)
from app.operations_portal_data import (
    cinema_options, date_bounds, load_operations, load_finance, load_reviews,
)
from core.recommendations import recommend
from core.fnb_behavior import eligible_special_ids
from reviews.insights import analyze_topic_breakdown, generate_operational_insights

SESSION_SECONDS=8*3600
GROUPS={'MY_COMBO':'My Combo (gồm Premium)','CGV_COMBO':'CGV Combo (gồm Premium)',
        'MKT_COMBO':'MKT Combo','MOVIE_COMBO':'Movie Combo','POPCORN':'Bắp lẻ',
        'DRINK':'Nước uống','SNACK':'Snack','LEGACY':'Sản phẩm cũ','UNKNOWN':'Chưa phân loại'}
FLAVORS={'SWEET':'Ngọt','CHEESE':'Phô mai','MIX':'Mix','CARAMEL':'Caramel'}
METRICS=[('spp_proxy','SPP ước tính / vé','money'),('admits_proxy','Số vé sạch','count'),
         ('attach_rate','Giao dịch có F&B','rate'),('atp','Giá vé bình quân','money'),
         ('combo_penetration','Hóa đơn có combo','rate'),('premium_rate','Premium / My-CGV','rate'),
         ('flavor_upgrade_rate','Combo đủ điều kiện được up vị','rate'),('addon_rate','Hóa đơn combo có mua thêm','rate')]
STATUS={'TRIAL':'Đề xuất thử nghiệm','CHECK_CONTEXT':'Cần kiểm tra điều kiện',
        'MONITOR':'Duy trì theo dõi','HOLD':'Chưa nên can thiệp'}
KPI_NAMES={'SPP':'Chi tiêu F&B trên mỗi vé','ADMITS':'Lượng vé bán','OCCUPANCY':'Tỷ lệ lấp đầy',
           'ATP':'Giá vé bình quân','ALL':'Chất lượng dữ liệu'}
REVIEW_ACTIONS={
    'Hàng chờ & Bắp nước':'Kiểm tra hàng chờ và phân luồng quầy tại khung giờ bị phản ánh; ưu tiên phục vụ trước khi tăng offer.',
    'Giá cả & Vé':'Đối chiếu giá niêm yết, điều kiện ưu đãi và cách giải thích cho khách; chuyển vấn đề về giá cho bộ phận có thẩm quyền.',
    'Phòng chiếu & Âm thanh':'Kiểm tra điều hòa, âm thanh và hình ảnh tại phòng được phản ánh; báo kỹ thuật nếu xác nhận lỗi.',
    'Thái độ phục vụ':'Xác minh phản hồi và nhắc chuẩn giao tiếp trong họp đầu ca; không quy trách nhiệm cá nhân chỉ từ đánh giá.',
    'Vệ sinh':'Kiểm tra khu vực được phản ánh, lịch vệ sinh và việc bàn giao giữa các suất.',
}


@st.cache_resource(show_spinner=False)
def engine_resource():
    return create_trial_engine()


def fmt(v,kind='count'):
    if v is None or pd.isna(v):
        return 'Chưa xác định'
    if kind=='rate':
        return f'{float(v)*100:.2f}%'.replace('.',',')
    return f'{float(v):,.0f}'.replace(',','.')+('đ' if kind=='money' else '')


def delta(a,b,kind):
    if a is None or b is None:
        return None
    if kind=='rate':
        return f'{float(a-b)*100:+.2f} điểm %'
    return f'{float((a-b)/b)*100:+.2f}%' if b>0 else None


def clear_session():
    for key in list(st.session_state.keys()):
        if key.startswith('portal_'):
            del st.session_state[key]


def login_screen(engine):
    st.title('Cinema Analytics — Cổng phân tích V2')
    st.caption('Đăng nhập bằng tài khoản PostgreSQL trên bản sao nghiên cứu. Không sử dụng tài khoản demo.')
    with st.form('portal_login',clear_on_submit=True):
        username=st.text_input('Tên đăng nhập')
        password=st.text_input('Mật khẩu',type='password')
        submitted=st.form_submit_button('Đăng nhập',type='primary')
    if submitted:
        try:
            user=authenticate(engine,username,password)
        except Exception:
            st.error('Không thể xác thực. Kiểm tra database và chạy setup_operations_portal.py trước.')
            return
        if user is None:
            st.error('Tài khoản, mật khẩu hoặc quyền truy cập không hợp lệ.')
            return
        clear_session()
        st.session_state['portal_uid']=user.user_id
        st.session_state['portal_login_at']=time.time()
        st.session_state['portal_identity']=(user.role,user.cinema_key)
        st.rerun()


def current_user(engine):
    uid=st.session_state.get('portal_uid')
    started=st.session_state.get('portal_login_at')
    if not uid or not isinstance(started,(int,float)) or not 0<=time.time()-started<SESSION_SECONDS:
        clear_session()
        return None
    try:
        user=refresh_user(engine,uid)
    except Exception:
        clear_session()
        st.error('Không thể xác minh quyền truy cập hiện tại. Vui lòng đăng nhập lại.')
        return None
    if user is None or (user.role,user.cinema_key)!=st.session_state.get('portal_identity'):
        clear_session()
        st.warning('Tài khoản hoặc quyền truy cập đã thay đổi. Vui lòng đăng nhập lại.')
        return None
    return user


def navigation(user):
    with st.sidebar:
        st.title('Cinema Analytics')
        st.caption('Bản nghiên cứu V2 • '+user.role)
        st.write(user.username)
        if st.button('Đăng xuất',key='portal_logout'):
            clear_session(); st.rerun()
        if user.role=='MANAGER':
            workspace=st.radio('Phân hệ',['Revenue Intelligence','Cinema Operations Hub'],key='portal_workspace')
            if workspace=='Revenue Intelligence':
                return FINANCE
        if user.role in ('MANAGER','SUPERVISOR'):
            section=st.radio('Chức năng',['Tổng quan vận hành','Phản hồi khách hàng'],key='portal_ops_section')
            return OPERATIONS if section=='Tổng quan vận hành' else REVIEWS
        return REVIEWS


def choose_cinema(engine,user,route):
    options=cinema_options(engine,user,route)
    if not options:
        st.error('Không tìm thấy rạp được phép truy cập.'); st.stop()
    names={r['cinema_key']:f"{r['cinema_name']} ({r['cinema_id']})" for r in options}
    if user.role=='MANAGER':
        ck=st.selectbox('Rạp',list(names),format_func=lambda k:names[k],key=f'portal_cinema_{route}')
    else:
        ck=options[0]['cinema_key']
        st.caption('Rạp được phân công: '+names[ck])
    return ck


def choose_period(engine,user,route,ck):
    first,last=date_bounds(engine,user,route,ck)
    if first is None or last is None:
        st.info('Chưa có dữ liệu trong phạm vi rạp này.'); st.stop()
    options=[d for d in (7,14,28) if (last-first).days+1>=2*d]
    if not options:
        st.info('Chưa đủ hai kỳ liên tiếp để so sánh.'); st.stop()
    # A different cinema may have a different date range; use scoped widget keys.
    days=st.selectbox('Độ dài kỳ phân tích',options,format_func=lambda n:f'{n} ngày',key=f'portal_days_{route}_{ck}')
    end=st.date_input('Ngày kết thúc kỳ',last,min_value=first+timedelta(days=2*days-1),max_value=last,
                      key=f'portal_end_{route}_{ck}_{days}')
    st.caption(f'Dữ liệu cuối cùng: {last:%d/%m/%Y}. Đây là phân tích lịch sử, không phải hoạt động hôm nay.')
    return end,days


def period_caption(result):
    a,b,c,d=result['period']
    st.caption(f'Kỳ phân tích: {a:%d/%m/%Y} – {b:%d/%m/%Y} | Kỳ tham chiếu: {c:%d/%m/%Y} – {d:%d/%m/%Y}.')
    if not result['comparable']:
        st.warning('Kỳ so sánh thiếu ngày hoặc khác cờ ngày lễ/ngày cao điểm. Không dùng chênh lệch để kết luận hiệu quả.')
    else:
        st.caption('Hai kỳ đủ ngày, cùng thứ và cùng cờ ngày lễ/ngày cao điểm. Chưa kiểm soát đầy đủ phim và nhu cầu.')


def table_metrics(a,b):
    return [{'Chỉ số':label,'Hiện tại':fmt(a[key],kind),'Tham chiếu':fmt(b[key],kind),
             'Chênh lệch':delta(a[key],b[key],kind) or '—'} for key,label,kind in METRICS]


def campaign_comparison(result,prefix):
    start,end,prev,_=result['period']
    days=(end-start).days+1
    current=[{x for x in eligible_special_ids(start+timedelta(days=i)) if x.startswith(prefix)} for i in range(days)]
    reference=[{x for x in eligible_special_ids(prev+timedelta(days=i)) if x.startswith(prefix)} for i in range(days)]
    return any(current) and current==reference


def operations_page(engine,user,ck):
    st.title('Tổng quan vận hành')
    st.caption('Theo dõi KPI tổng hợp, cơ cấu tiêu dùng và hành động có thể thử nghiệm. Không hiển thị bảng doanh thu nội bộ.')
    end,days=choose_period(engine,user,OPERATIONS,ck)
    with st.spinner('Đang phân tích dữ liệu...'):
        result=load_operations(engine,user,ck,end,days)
    a,b=result['current'],result['reference']
    period_caption(result)
    cols=st.columns(3)
    for col,(key,label,kind) in zip(cols,METRICS[:3]):
        col.metric(label,fmt(a[key],kind),delta(a[key],b[key],kind) if result['comparable'] else None)
    st.caption('Admits sử dụng số vé sạch làm đại diện; không phải lượng khách đã soát vé. Tỷ lệ lấp đầy chưa đủ lịch chiếu để xác minh.')
    st.subheader('1. Việc cần quan tâm')
    with st.expander('Thiết lập mục tiêu và điều kiện thử nghiệm',expanded=True):
        st.caption('Mục tiêu tùy chọn do quản lý nhập; không phải chỉ tiêu chính thức. Xác nhận bên dưới chỉ dùng cho kịch bản nghiên cứu lịch sử.')
        c1,c2=st.columns(2)
        spp=c1.number_input('SPP mục tiêu (đ; 0 = không đặt)',min_value=0,value=0,step=1000,key=f'portal_spp_{ck}')
        admits=c2.number_input(f'Số vé mục tiêu trong {days} ngày (0 = không đặt)',min_value=0,value=0,step=100,key=f'portal_admits_{ck}_{days}')
        ready=st.checkbox('Giả định đã kiểm tra hàng hóa, nhu cầu khách và khả năng phục vụ',key=f'portal_ready_{ck}_{end}_{days}')
        campaign_ready={}
        for group,prefix in [('MKT','MKT'),('MOVIE','MOV')]:
            if campaign_comparison(result,prefix):
                campaign_ready[group]=st.checkbox(f'Giả định đã xác nhận chương trình {group} tương đương ở hai kỳ',key=f'portal_campaign_{group}_{ck}_{end}_{days}')
        targets={}
        if spp: targets['spp_proxy']=spp
        if admits: targets['admits_proxy']=admits
    if spp and a['spp_proxy'] is not None:
        st.write(f"Khoảng cách SPP tới mục tiêu: {fmt(max(0,spp-a['spp_proxy']),'money')} trên mỗi vé.")
    if admits:
        st.write(f"Khoảng cách số vé tới mục tiêu: {fmt(max(0,admits-a['admits_proxy']))} vé.")
    advice=recommend(a,b,comparable=result['comparable'],targets=targets,service_ready=ready,campaign_ready=campaign_ready)
    for item in advice:
        with st.container(border=True):
            st.markdown(f"**{KPI_NAMES.get(item['kpi'],item['kpi'])} — {STATUS.get(item['status'],item['status'])}**")
            st.write(item['reason'])
            st.write('Nên làm: '+item['action'])
            st.caption('Theo dõi: '+item['measure'])
    st.caption('Không phải dự báo tác động nhân quả; ưu tiên dựa trên luật nghiệp vụ. Quyết định cuối cùng thuộc người quản lý.')
    tracking_panel(engine,user,ck,end,days,advice,targets,ready,campaign_ready)
    st.subheader('2. Bằng chứng phân tích')
    st.dataframe(table_metrics(a,b),hide_index=True,use_container_width=True)
    st.caption(f"Giao dịch vé cần kiểm tra: {fmt(a['ticket_anomaly_rate'],'rate')} | Dòng F&B cần kiểm tra: {fmt(a['fnb_anomaly_rate'],'rate')}.")
    st.subheader('3. Hành vi mua F&B')
    t1,t2,t3,t4=st.tabs(['Nhóm combo','Sản phẩm','Vị bắp','Mua thêm'])
    with t1:
        if result['mix']:
            denom=a['combo_invoices']
            data=[{'Nhóm combo':GROUPS.get(r['product_group'],r['product_group']),'Hóa đơn':int(r['invoices']),
                   'Tỷ trọng':fmt(r['invoices']/denom,'rate') if denom else '—','Số combo':int(r['units'])} for r in result['mix']]
            st.bar_chart(pd.DataFrame(data).set_index('Nhóm combo')['Hóa đơn'])
            st.dataframe(data,hide_index=True,use_container_width=True)
        else: st.info('Không có hóa đơn combo sạch trong kỳ.')
        st.caption('Tỷ trọng tính trên hóa đơn combo sạch; một hóa đơn có nhiều nhóm có thể được đếm ở nhiều nhóm.')
    with t2:
        st.dataframe([{'Sản phẩm':r['product_name'],'Nhóm':GROUPS.get(r['product_group'],r['product_group']),
                       'Số lượng':int(r['units']),'Hóa đơn có sản phẩm':int(r['invoices'])} for r in result['products']],hide_index=True,use_container_width=True)
    with t3:
        st.dataframe([{'Nhóm':GROUPS.get(r['product_group'],r['product_group']), 'Vị':FLAVORS.get(r['flavor'],r['flavor']),
                       'Số đơn vị':int(r['units'])} for r in result['flavors']],hide_index=True,use_container_width=True)
        st.caption('Vị của bắp lẻ và combo được phân tích riêng. Tỷ lệ up vị chỉ dùng combo đủ điều kiện.')
    with t4:
        st.dataframe([{'Sản phẩm mua thêm':r['product_name'],'Hóa đơn có sản phẩm':int(r['invoices']),
                       'Số lượng':int(r['units'])} for r in result['addons']],hide_index=True,use_container_width=True)
        st.caption('Chỉ xét sản phẩm lẻ xuất hiện cùng combo trong hóa đơn sạch.')


def tracking_panel(engine,user,ck,end,days,advice,targets,ready,campaign_ready):
    from app.operations_tracking import record_trial,list_trials,evaluate_trial,METRIC
    with st.expander('Theo dõi thử nghiệm chiến lược (mô phỏng lịch sử)'):
        st.warning('Chỉ ghi nhận kịch bản GIẢ ĐỊNH. Không có bằng chứng hành động đã diễn ra hay tác động nhân quả. Kỳ sau là dữ liệu mô phỏng có sẵn.')
        candidates={x['code']:x for x in advice if x['status']=='TRIAL' and x['kpi'] in METRIC}
        if candidates:
            code=st.selectbox('Khuyến nghị đủ điều kiện',list(candidates),format_func=lambda k:candidates[k]['action'],key=f'portal_trial_code_{ck}_{end}_{days}')
            note=st.text_area('Mô tả hành động giả định (không nhập thông tin cá nhân)',max_chars=1000,key=f'portal_trial_note_{ck}_{end}_{days}')
            if st.button('Ghi nhận kịch bản giả định',key=f'portal_trial_save_{ck}_{end}_{days}'):
                try:
                    record_trial(engine,user,ck,end,days,code,note,targets,ready,campaign_ready)
                    st.success('Đã ghi nhận kịch bản giả định.')
                except (ValueError,PermissionError) as exc: st.warning(str(exc))
        else:
            st.info('Không có khuyến nghị TRIAL đủ điều kiện trong kỳ. Có thể chọn một kỳ lịch sử khác, không ép tạo chiến lược.')
        trials=list_trials(engine,user,ck)
        if not trials:
            st.caption('Chưa có kịch bản được ghi nhận tại rạp.'); return
        by_id={r['trial_id']:r for r in trials}
        uid=st.selectbox('Kịch bản đã ghi nhận',list(by_id),format_func=lambda x:f"{by_id[x]['baseline_end']} • {by_id[x]['code']} • {x[:8]}",key=f'portal_trial_selected_{ck}')
        row=by_id[uid]
        st.write(row['action']); st.write(row['note'])
        st.caption(f"Kỳ trước kết thúc {row['baseline_end']}; kỳ sau dài {row['days']} ngày liên tiếp.")
        outcome=row['evaluation']
        if outcome is None and st.button('Đối chiếu và lưu kết quả quan sát',key=f'portal_trial_eval_{ck}_{uid}'):
            outcome=evaluate_trial(engine,user,ck,uid)
        if outcome is None:
            st.info('Chưa đối chiếu kỳ sau.'); return
        labels={'PENDING_DATA':'Chưa đủ dữ liệu kỳ sau','BASELINE_CHANGED':'Dữ liệu nền đã thay đổi; không đối chiếu',
                'INSUFFICIENT_EVIDENCE':'Không đủ căn cứ so sánh','OBSERVED_INCREASE':'KPI tăng quan sát được',
                'OBSERVED_DECREASE':'KPI giảm quan sát được','OBSERVED_UNCHANGED':'KPI không đổi'}
        st.write(labels.get(outcome['status'],outcome['status']))
        if outcome.get('after'):
            before=row['baseline']['metrics']; after=outcome['after']
            st.dataframe([{'Chỉ số':label,'Kỳ trước':fmt(float(before[k]),kind) if before.get(k) is not None else '—',
                           'Kỳ sau':fmt(float(after[k]),kind) if after.get(k) is not None else '—'}
                          for k,label,kind in METRICS],hide_index=True,use_container_width=True)
            if outcome.get('relative_pct') is not None:
                st.metric('Thay đổi KPI kỳ sau so với kỳ trước',f"{float(outcome['relative_pct']):+.2f}%")
        st.caption('Kết quả quan sát không chứng minh chiến lược gây ra thay đổi. Chưa kiểm soát phim, khách hàng, nhu cầu và các can thiệp đồng thời.')


def finance_overview(engine,user,ck):
    st.title('Revenue Intelligence — Doanh thu nội bộ')
    st.caption('Chỉ dành cho MANAGER. Sử dụng giao dịch sạch từ dữ liệu mô phỏng V2, không cộng dữ liệu nhập tay.')
    end,days=choose_period(engine,user,FINANCE,ck)
    with st.spinner('Đang tổng hợp doanh thu...'):
        result=load_finance(engine,user,ck,end,days)
    period_caption(result)
    if result['days_present']!=days:
        st.warning(f"Chỉ có {result['days_present']}/{days} ngày có dữ liệu; tổng doanh thu có thể chưa đầy đủ.")
    a,b=result['current'],result['reference']
    cols=st.columns(3)
    for col,key,label in [(cols[0],'ticket_revenue_clean','Doanh thu vé sạch'),(cols[1],'fnb_revenue_clean','Doanh thu F&B sạch')]:
        col.metric(label,fmt(a[key],'money'),delta(a[key],b[key],'money') if result['comparable'] else None)
    cols[2].metric('Tổng doanh thu sạch',fmt(a['ticket_revenue_clean']+a['fnb_revenue_clean'],'money'))
    if result['daily']:
        chart=pd.DataFrame(result['daily']).rename(columns={'date':'Ngày','ticket':'Vé','fnb':'F&B'}).set_index('Ngày').astype(float)
        st.line_chart(chart)
        st.dataframe(chart.reset_index(),hide_index=True,use_container_width=True)
    st.subheader('Chỉ số kinh doanh')
    st.dataframe(table_metrics(a,b),hide_index=True,use_container_width=True)
    st.caption('F&B sạch ở đây chỉ gồm dòng F&B sạch khớp giao dịch vé sạch. SPP dùng số vé sạch, không dùng số hóa đơn vé.')



def finance_page(engine,user,ck):
    from app.operations_revenue import manager_scope,rfm_page,forecast_page,whatif_page,dss_page
    manager_scope(user,ck)
    section=st.sidebar.radio('Revenue Intelligence',['Doanh thu','Phân khúc RFM','Dự báo lượng vé','What-if','DSS lịch sử'],key='portal_fin_section')
    if section=='Doanh thu': finance_overview(engine,user,ck)
    elif section=='Phân khúc RFM': rfm_page(engine,user,ck)
    elif section=='Dự báo lượng vé': forecast_page(engine,user,ck)
    elif section=='What-if':
        end,days=choose_period(engine,user,FINANCE,ck)
        whatif_page(engine,user,ck,end,days)
    else: dss_page(engine,user,ck)


def reviews_page(engine,user,ck):
    st.title('Phản hồi khách hàng')
    st.caption('Phân hệ vận hành riêng, không kết hợp đánh giá với doanh thu. Dữ liệu đánh giá là bản sao tại thời điểm backup, không đồng bộ trực tiếp.')
    first,last=date_bounds(engine,user,REVIEWS,ck)
    if first is None or last is None:
        st.info('Chưa có đánh giá có ngày phát hành tại rạp này.'); return
    end=st.date_input('Đánh giá đến ngày',last,min_value=first,max_value=last,key=f'portal_review_end_{ck}')
    days=st.selectbox('Khoảng thời gian',[30,90,365],index=1,format_func=lambda n:f'{n} ngày',key=f'portal_review_days_{ck}')
    start=max(first,end-timedelta(days=days-1))
    rows=load_reviews(engine,user,ck,start,end)
    st.caption(f'Kỳ đánh giá: {start:%d/%m/%Y} – {end:%d/%m/%Y} | Ngày đánh giá cuối trong bản sao: {last:%d/%m/%Y}.')
    if not rows:
        st.info('Không có đánh giá trong kỳ đã chọn.'); return
    df=pd.DataFrame(rows)
    df['sentiment_final']=df['sentiment_final'].fillna('').astype(str).str.upper()
    classified=df[df['sentiment_final'].isin(['POSITIVE','NEUTRAL','NEGATIVE'])].copy()
    coverage=len(classified)/len(df)
    cols=st.columns(3)
    cols[0].metric('Đánh giá',len(df))
    cols[1].metric('Điểm sao trung bình',f"{pd.to_numeric(df['rating'],errors='coerce').mean():.2f}/5" if df['rating'].notna().any() else 'Chưa xác định')
    cols[2].metric('Có nhãn NLP hợp lệ',fmt(coverage,'rate'))
    if not classified.empty:
        sentiment=classified['sentiment_final'].value_counts().reindex(['POSITIVE','NEUTRAL','NEGATIVE'],fill_value=0)
        sentiment.index=['Tích cực','Trung tính','Tiêu cực']
        st.bar_chart(sentiment)
    st.subheader('Việc cần kiểm tra tại rạp')
    if len(classified)<10 or coverage<.70:
        st.info('Chưa đủ mẫu hoặc độ bao phủ NLP thấp; chưa đề xuất chiến lược từ phản hồi.')
    else:
        breakdown=analyze_topic_breakdown(classified)
        if not breakdown.empty:
            st.dataframe(breakdown[breakdown['n']>0][['topic','n','negative_count','pct_negative']].rename(columns={'topic':'Chủ đề','n':'Lượt nhắc','negative_count':'Tiêu cực','pct_negative':'Tiêu cực (%)'}),hide_index=True,use_container_width=True)
        insights=[x for x in generate_operational_insights(classified) if x['n']>0 and x['priority']!='DUY TRÌ']
        if not insights: st.info('Chưa có chủ đề vượt ngưỡng ưu tiên hiện tại.')
        for x in insights:
            with st.container(border=True):
                st.markdown(f"**{x['topic']} — {x['priority']}**")
                st.write(f"{x['negative_count']}/{x['n']} lượt nhắc tiêu cực ({x['pct_negative']}%).")
                st.write(REVIEW_ACTIONS.get(x['topic'],'Xác minh phản hồi và kiểm tra quy trình liên quan.'))
        st.caption('Dựa trên nhãn NLP có sẵn và luật chủ đề. Không xác nhận nguyên nhân; một đánh giá có thể nhắc nhiều chủ đề. Ngưỡng bao phủ 70% là giả định nghiên cứu.')
    with st.expander('Xem các đánh giá gần nhất (tối đa 100)'):
        display=df[['published_date','rating','review_text','sentiment_final']].head(100).copy()
        display['sentiment_final']=display['sentiment_final'].map({'POSITIVE':'Tích cực','NEUTRAL':'Trung tính','NEGATIVE':'Tiêu cực'}).fillna('Chưa phân tích')
        st.dataframe(display.rename(columns={'published_date':'Ngày','rating':'Sao','review_text':'Nội dung','sentiment_final':'NLP'}),hide_index=True,use_container_width=True)


def main():
    st.set_page_config(page_title='Cinema Analytics V2',layout='wide')
    st.caption(f'Không gian nghiên cứu • {TARGET} • dữ liệu phân tích chỉ đọc; lưu riêng kịch bản giả định')
    engine=engine_resource()
    user=current_user(engine)
    if user is None:
        login_screen(engine); return
    route=navigation(user)
    if route not in ROUTES.get(user.role,()):
        st.error('Không có quyền truy cập.'); st.stop()
    try:
        ck=choose_cinema(engine,user,route)
        {FINANCE:finance_page,OPERATIONS:operations_page,REVIEWS:reviews_page}[route](engine,user,ck)
    except PermissionError:
        st.error('Không có quyền truy cập dữ liệu hoặc database không hợp lệ.')
    except Exception as exc:
        st.error('Không thể tải phân tích. Kiểm tra View, kết nối và phiên bản dữ liệu. Loại lỗi: '+type(exc).__name__)

if __name__=='__main__':
    main()
