import csv
from datetime import date
from random import Random

import pytest
from core.fnb_behavior import FNB_FIELDS, make_invoice
from core.fnb_catalog import PRODUCT_BY_ID
from etl.fnb_preflight import validate_fnb, load_tickets, inspect_db


def fixture(tmp_path, pid='MY02'):
    ticket = dict(txn_id='TXN1',show_date='2025-12-20',show_time='12:00:00',
                  cinema_id='CN01',customer_id='GUEST',customer_type='WALK_IN',channel_code='POS',
                  qty='2',is_anomaly='0',anomaly_type='',room_id='R101',movie_id='MV01',
                  paid_amount='150000',list_price='75000',discount_amount='0')
    t = tmp_path/'tickets.csv'
    f = tmp_path/'fnb.csv'
    with t.open('w',encoding='utf-8',newline='') as stream:
        w=csv.DictWriter(stream,fieldnames=ticket);w.writeheader();w.writerow(ticket)
    rows=make_invoice(ticket,[(PRODUCT_BY_ID[pid],1)],1,Random(42),0)
    write(f,rows)
    return t,f,rows


def write(f,rows):
    with f.open('w',encoding='utf-8',newline='') as stream:
        w=csv.DictWriter(stream,fieldnames=FNB_FIELDS);w.writeheader();w.writerows(rows)


def test_valid(tmp_path):
    t,f,_=fixture(tmp_path)
    stats,months=validate_fnb(f,load_tickets(t))
    assert stats['matched_clean_fnb_revenue']==105000
    assert stats['clean_tickets_sold']==2
    assert months['2025-12']['MY_COMBO']==1


@pytest.mark.parametrize('field,value,error', [('txn_id','orphan','Orphan'),('unit_price',100,'price/anomaly'),('cinema_id','CN03','context mismatch'),('product_name','wrong','metadata mismatch')])
def test_reject_invalid(tmp_path,field,value,error):
    t,f,rows=fixture(tmp_path)
    rows[0][field]=value
    write(f,rows)
    with pytest.raises(ValueError,match=error):validate_fnb(f,load_tickets(t))


def test_duplicate_line(tmp_path):
    t,f,rows=fixture(tmp_path);write(f,rows*2)
    with pytest.raises(ValueError,match='Duplicate/missing F&B line'):validate_fnb(f,load_tickets(t))


def test_campaign(tmp_path):
    t,f,_=fixture(tmp_path,'MOV01')
    with pytest.raises(ValueError,match='outside simulated campaign'):validate_fnb(f,load_tickets(t))


def test_guard():
    with pytest.raises(ValueError,match='Database not allowed'):inspect_db(None,'postgres',{})
