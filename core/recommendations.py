"""Explainable, conservative historical operational advice; no causal estimates."""
from dataclasses import dataclass
from math import isfinite

@dataclass(frozen=True)
class Policy:
    min_tickets: int = 100
    min_baskets: int = 50
    max_anomaly: float = .03
    relative_gap: float = .05
    rate_gap: float = .03


def recommend(current, reference, *, comparable=False, targets=None,
              service_ready=None, campaign_ready=None, schedule_ready=None,
              occupancy=None, policy=Policy()):
    """Rates are fractions. None means unknown. Context flags require confirmation.

    Reference must be historical, same cinema and comparable period. No ML effect
    size or confidence is inferred. Targets are optional explicit management goals.
    """
    targets = targets or {}
    output = []
    def add(kpi, code, status, reason, action, measure, priority=3):
        output.append(dict(kpi=kpi, code=code, status=status, reason=reason,
                           action=action, measure=measure, priority=priority))
    def num(d,k):
        v=d.get(k)
        if v is None: return None
        v=float(v)
        if not isfinite(v) or v<0: raise ValueError('Invalid metric: '+k)
        if (k.endswith('_rate') or k=='combo_penetration') and v>1:
            raise ValueError('Invalid rate: '+k)
        return v
    def gap(k):
        a=num(current,k); b=num(targets,k) if k in targets else num(reference,k)
        return a is not None and b is not None and b>0 and a < b*(1-policy.relative_gap)
    def lower(k,denom):
        a,b=num(current,k),num(reference,k)
        return (num(current,denom) or 0)>=policy.min_baskets and (num(reference,denom) or 0)>=policy.min_baskets and a is not None and b is not None and b-a>=policy.rate_gap
    quality=all(num(d,k) is not None and num(d,k)<=policy.max_anomaly for d in (current,reference) for k in ('ticket_anomaly_rate','fnb_anomaly_rate'))
    sufficient=all((num(d,'ticket_transactions_clean') or 0)>=policy.min_tickets for d in (current,reference))
    if not comparable or not sufficient or not quality:
        add('ALL','DATA_GATE','HOLD','Thiếu kỳ so sánh phù hợp, mẫu nhỏ hoặc chất lượng dữ liệu chưa đạt.','Kiểm tra dữ liệu và chọn kỳ tương đương.','Độ đầy đủ và tỷ lệ bất thường.',0)
        return output
    if gap('spp_proxy'):
        options=[('attach_rate','ticket_transactions_clean','SPP_ATTACH','Tỷ lệ giao dịch có F&B thấp hơn kỳ tham chiếu.','Giới thiệu bắp nước phù hợp với nhu cầu khách.','Attach Rate, SPP và thời gian chờ.'),
                 ('combo_penetration','fnb_invoices','SPP_COMBO','Tỷ lệ hóa đơn có combo thấp hơn kỳ tham chiếu.','Giới thiệu My/CGV Combo cho khách có nhu cầu mua bắp và nước.','Combo Penetration và SPP.'),
                 ('premium_rate','standard_combo_invoices','SPP_PREMIUM','Tỷ lệ Premium thấp hơn kỳ tham chiếu.','Giới thiệu Premium khi khách muốn thêm snack.','Premium Rate và SPP.'),
                 ('flavor_upgrade_rate','eligible_combo_units','SPP_FLAVOR','Tỷ lệ up vị thấp hơn kỳ tham chiếu.','Giới thiệu vị phô mai hoặc mix nếu khách muốn đổi vị.','Flavor Upgrade Rate và SPP.'),
                 ('addon_rate','combo_invoices','SPP_ADDON','Tỷ lệ mua thêm thấp hơn kỳ tham chiếu.','Giới thiệu sản phẩm bổ sung theo nhu cầu.','Add-on Rate và SPP.')]
        found=False
        for k,den,code,reason,action,measure in options:
            if lower(k,den):
                found=True
                add('SPP',code,'TRIAL' if service_ready is True else 'CHECK_CONTEXT',reason,action if service_ready is True else 'Xác nhận khả năng phục vụ, hàng hóa và nhu cầu trước khi: '+action,measure,1)
        for group in ('MKT','MOVIE'):
            # Never use a zero sales share as proof of availability or opportunity.
            if (campaign_ready or {}).get(group) is True and lower(group.lower()+'_mix_rate','combo_invoices'):
                found=True
                add('SPP','SPP_'+group,'TRIAL' if service_ready is True else 'CHECK_CONTEXT','Tỷ trọng combo thấp hơn kỳ có chương trình tương đương.','Kiểm tra điều kiện và giới thiệu combo đang được xác nhận áp dụng.','Tỷ trọng combo, SPP và thời gian chờ.',2)
        if not found: add('SPP','SPP_DIAGNOSE','HOLD','SPP thấp nhưng chưa xác định được cơ hội bán hàng đáng tin cậy.','Kiểm tra cơ cấu và giá trị hóa đơn; chưa tăng offer đại trà.','SPP và Average Basket.')
    else: add('SPP','SPP_MONITOR','MONITOR','Chưa ghi nhận mức giảm vượt ngưỡng hoặc thiếu mục tiêu hợp lệ.','Theo dõi, không tăng offer chỉ để đạt tỷ lệ.','SPP.')
    if gap('admits_proxy'):
        add('ADMITS','ADMITS_DEMAND','CHECK_CONTEXT','Số vé ghi nhận hợp lệ thấp hơn mục tiêu hoặc kỳ tương đương.','Kiểm tra nhu cầu theo phim, số suất, ghế còn trống và phối hợp marketing nếu phù hợp.','Số vé ghi nhận, số suất và hiệu quả truyền thông.',1)
    else: add('ADMITS','ADMITS_MONITOR','MONITOR','Chưa ghi nhận mức giảm vượt ngưỡng.','Theo dõi lượt vé và lịch chiếu.','Số vé ghi nhận.')
    if occupancy is None:
        add('OCCUPANCY','OCC_UNKNOWN','HOLD','Chưa xác minh sức chứa và toàn bộ lịch chiếu, kể cả suất không bán vé.','Bổ sung dữ liệu lịch chiếu trước khi đánh giá.','Ghế bán / ghế khả dụng.')
    else:
        rate=num(occupancy,'rate'); baseline=num(occupancy,'reference_rate')
        if rate is None or baseline is None or rate>1 or baseline>1: raise ValueError('Invalid occupancy')
        if occupancy.get('verified') is not True:
            add('OCCUPANCY','OCC_UNVERIFIED','HOLD','Sức chứa chưa được xác minh.','Đối chiếu lịch chiếu.','Occupancy.')
        elif baseline-rate>=policy.rate_gap:
            add('OCCUPANCY','OCC_LOW','TRIAL' if schedule_ready is True else 'CHECK_CONTEXT','Tỷ lệ lấp đầy thấp hơn kỳ tương đương.','Rà soát suất ít khách; chuyển đề xuất lịch chiếu cho người có thẩm quyền.','Occupancy và Admits.',2)
        else: add('OCCUPANCY','OCC_MONITOR','MONITOR','Chưa có chênh lệch đáng kể.','Theo dõi.','Occupancy.')
    if gap('atp'):
        add('ATP','ATP_REVIEW','CHECK_CONTEXT','Giá vé bình quân thấp hơn kỳ tham chiếu hoặc mục tiêu.','Đối chiếu loại vé, định dạng và ưu đãi; không tự thay đổi giá hoặc hạn chế ưu đãi hợp lệ.','ATP, Admits và phản hồi khách.',2)
    else: add('ATP','ATP_MONITOR','MONITOR','Chưa ghi nhận mức giảm vượt ngưỡng.','Theo dõi cơ cấu vé.','ATP.')
    return sorted(output,key=lambda x:x['priority'])
