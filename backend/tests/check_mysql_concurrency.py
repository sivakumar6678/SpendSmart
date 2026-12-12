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
