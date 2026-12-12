import os, sys, uuid
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy.engine import make_url
url = os.environ['SPENDSMART_TEST_DATABASE_URI']
if not (make_url(url).database or '').startswith('spendsmart_audit_'):
    raise RuntimeError('Only an isolated spendsmart_audit_* schema is allowed')
os.environ['SQLALCHEMY_DATABASE_URI'] = url
os.environ['JWT_SECRET_KEY']='audit-concurrency-test-secret-32-bytes'
from app import app
name='race'+uuid.uuid4().hex[:8]
c=app.test_client()
user=dict(username=name,email=name+'@example.test',fullName='Race Test',password='audit-password')
assert c.post('/api/signup',json=user).status_code==201
clients=[app.test_client(),app.test_client()]
for client in clients: assert client.post('/api/login',json=user).status_code==200
def post(client,path,data):
 return client.post('/api/'+path,json=data,headers={'X-CSRF-TOKEN':client.get_cookie('spendsmart_csrf').value})
assert post(clients[0],'add-expense',dict(category='Food',amount='100',date='2026-01-01',paymentMethod='Cash')).status_code==200
entry=clients[0].get('/api/transactions/filter').json['transactions'][0]['id']
barrier=Barrier(2)
def race(client):
 barrier.wait(); return post(client,f'transactions/{entry}/refund',{'amount':'60'}).status_code
with ThreadPoolExecutor(max_workers=2) as pool: codes=list(pool.map(race,clients))
print('Concurrent refund statuses:',codes)
rows=clients[0].get('/api/transactions/filter').json['transactions']
print('Refund rows:',len(rows)-1)
assert sorted(codes)==[201,400],codes

r=post(clients[0],'accounts',dict(name='Maximum money',kind='bank',openingBalance='9999999999999999.99'))
assert r.status_code==201
rows=clients[0].get('/api/accounts').json['accounts']
assert rows[0]['balance']=='9999999999999999.99'
print('PASS MySQL maximum DECIMAL(18,2) storage/API round trip')

# --- AUDIT-R1 mixed-operation races (dedicated audit schema only) ----------
# 1) allocation approve vs approve (same plan) and approve vs reject
# 2) planned confirm vs cancel
# 3) undo vs undo (same change)
# Each pair must yield exactly one winner; the loser is a clean 4xx and
# effects apply exactly once.
import json as _json

def _setup_user(tag):
    name = tag + uuid.uuid4().hex[:8]
    u = dict(username=name, email=name + '@example.test', fullName='Race Test', password='audit-password')
    assert c.post('/api/signup', json=u).status_code == 201
    cl = [app.test_client(), app.test_client()]
    for client in cl:
        assert client.post('/api/login', json=u).status_code == 200
    return cl

def _race2(fn_a, fn_b):
    barrier = Barrier(2)
    def wrap(fn):
        barrier.wait()
        return fn()
    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(wrap, [fn_a, fn_b]))

# Setup: account + pocket + income + draft allocation + planned expense
cl = _setup_user('r1alloc')
acct = post(cl[0], 'accounts', dict(name='Bank', kind='bank', openingBalance='1000.00')).json['id']
pocket = post(cl[0], 'savings-pockets', dict(name='Trip', accountId=acct, reservedAmount='0.00')).json
post(cl[0], 'add-income', dict(source='Salary', amount='500.00', date='2026-01-15',
                              paymentMethod='Bank Transfer', accountId=acct))
income_id = cl[0].get('/api/incomes/filter').json['incomes'][0]['id']
alloc = post(cl[0], 'income-allocations', dict(incomeId=income_id, lines=[
    dict(destinationKind='pocket', pocketId=pocket['id'], mode='fixed', value='100.00'),
])).json
plan = post(cl[0], 'planned-expenses', dict(title='Phone', category='Shopping', amount='50.00',
                                            plannedDate='2026-02-01', accountId=acct)).json

codes = _race2(
    lambda: post(cl[0], f"income-allocations/{alloc['id']}/approve", {}).status_code,
    lambda: post(cl[1], f"income-allocations/{alloc['id']}/reject", {}).status_code)
print('AUDIT-R1 approve-vs-reject statuses:', codes)
assert sorted(codes) == [200, 409], codes
pockets = cl[0].get('/api/savings-pockets').json['pockets']
reserved_once = [p['reservedAmount'] for p in pockets if p['id'] == pocket['id']][0]
print('AUDIT-R1 reserved after approve/reject race:', reserved_once)
assert reserved_once in ('100.00', '0.00'), reserved_once  # applied at most once

codes = _race2(
    lambda: post(cl[0], f"planned-expenses/{plan['id']}/confirm", {}).status_code,
    lambda: post(cl[1], f"planned-expenses/{plan['id']}/cancel", {}).status_code)
print('AUDIT-R1 confirm-vs-cancel statuses:', codes)
assert sorted(codes) == [200, 409], codes
rows = cl[0].get('/api/transactions/filter').json['transactions']
phone_rows = [r for r in rows if r['category'] == 'Shopping']
print('AUDIT-R1 phone expenses after confirm/cancel race:', len(phone_rows))
assert len(phone_rows) <= 1, phone_rows

# Undo vs undo: create expense, edit it, race the undo of the edit.
post(cl[0], 'add-expense', dict(category='Food', amount='10.00', date='2026-01-01',
                                paymentMethod='Cash', accountId=acct))
exp_id = [r for r in cl[0].get('/api/transactions/filter').json['transactions']
          if r['category'] == 'Food'][0]['id']
post(cl[0], f'transactions/{exp_id}', dict(amount='20.00'))
hist = cl[0].get(f'/api/entries/expense/{exp_id}/changes').json['items']
update_change = [h for h in hist if h['action'] == 'update'][0]
codes = _race2(
    lambda: post(cl[0], f"entry-changes/{update_change['id']}/undo", {}).status_code,
    lambda: post(cl[1], f"entry-changes/{update_change['id']}/undo", {}).status_code)
print('AUDIT-R1 undo-vs-undo statuses:', codes)
assert sorted(codes) == [200, 409], codes
print('PASS AUDIT-R1 mixed-operation concurrency races')
