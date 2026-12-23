from core.recommendations import recommend

def sample():
    return dict(ticket_transactions_clean=1000,fnb_invoices=500,standard_combo_invoices=200,eligible_combo_units=250,combo_invoices=300,ticket_anomaly_rate=.01,fnb_anomaly_rate=.01,spp_proxy=40000,admits_proxy=1800,atp=90000,attach_rate=.5,combo_penetration=.6,premium_rate=.3,flavor_upgrade_rate=.3,addon_rate=.2)

def test_gate():
    a=sample(); a['ticket_anomaly_rate']=.08
    assert recommend(a,sample(),comparable=True)[0]['code']=='DATA_GATE'

def test_low_spp_context():
    a=sample(); a.update(spp_proxy=30000,flavor_upgrade_rate=.1)
    r=recommend(a,sample(),comparable=True)
    assert any(x['code']=='SPP_FLAVOR' and x['status']=='CHECK_CONTEXT' for x in r)
    assert not any(x['status']=='TRIAL' for x in r)
    assert any(x['code']=='SPP_FLAVOR' and x['status']=='TRIAL' for x in recommend(a,sample(),comparable=True,service_ready=True))

def test_no_forced_special():
    a=sample(); a.update(spp_proxy=30000,mkt_mix_rate=0)
    b=sample(); b['mkt_mix_rate']=.2
    assert not any(x['code']=='SPP_MKT' for x in recommend(a,b,comparable=True))

def test_monitor_and_unknown_capacity():
    r=recommend(sample(),sample(),comparable=True)
    assert any(x['code']=='OCC_UNKNOWN' for x in r)
    assert not any(x['status']=='TRIAL' for x in r)

def test_no_action_small_sample():
    a=sample(); a['ticket_transactions_clean']=20
    assert recommend(a,sample(),comparable=True)[0]['status']=='HOLD'

def test_admits_atp():
    a=sample(); a.update(admits_proxy=1000,atp=70000)
    codes={x['code'] for x in recommend(a,sample(),comparable=True)}
    assert {'ADMITS_DEMAND','ATP_REVIEW'}<=codes
