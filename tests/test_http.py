import os,json,base64,unittest,uuid,io,contextlib,threading,http.cookiejar,urllib.error,urllib.request
from openpyxl import load_workbook
from psycopg2.errors import InsufficientPrivilege,RaiseException
from backend.store import db
from backend.server import Handler,ThreadingHTTPServer,DEMO,sign,identity,Forbidden

ORG='00000000-0000-0000-0000-000000000001'; OTHER='00000000-0000-0000-0000-000000000002'; ACTOR='10000000-0000-0000-0000-000000000001'; ROOT='company/'+ORG+'/'; Q='?start=2026-09&end=2026-11';
class Session:
 def __init__(self,base,role=None):
  self.base=base; self.agent=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
  if role: assert self.call('login',{'persona':role})[0]==200
 def call(self,path,b=None,origin=None):
  h={}; data=None
  if b is not None: h={'Content-Type':'application/json','Origin':origin or self.base};data=json.dumps(b).encode()
  req=urllib.request.Request(self.base+'/api/'+path,data=data,headers=h)
  try: r=self.agent.open(req,timeout=15)
  except urllib.error.HTTPError as exc: r=exc
  with r: content=r.read();return r.status,(json.loads(content) if r.headers.get_content_type()=='application/json' else content),r.headers

@unittest.skipUnless(DEMO and os.environ.get('DATABASE_URL'),'Requires disposable synthetic database')
class HTTP(unittest.TestCase):
 @classmethod
 def setUpClass(c):
  c.server=ThreadingHTTPServer(('127.0.0.1',0),Handler); c.thread=threading.Thread(target=c.server.serve_forever,daemon=True); c.thread.start();c.base=f'http://127.0.0.1:{c.server.server_port}';c.anon=Session(c.base);c.analyst=Session(c.base,'analyst');c.cfo=Session(c.base,'cfo');c.executive=Session(c.base,'executive');c.other=Session(c.base,'other')
 @classmethod
 def tearDownClass(c): c.server.shutdown();c.server.server_close();c.thread.join()
 def req(self,s,path,b=None,status=200,origin=None):
  code,d,h=s.call(path,b,origin);self.assertEqual(code,status,d);return d,h
 def test_unauthenticated(self): self.req(self.anon,ROOT+'analysis'+Q,status=403)
 def test_cross_origin(self): self.req(self.analyst,'logout',{},403,'https://unrelated.example')
 def test_session_validation(self):
  with self.assertRaises(Forbidden): identity(sign(ACTOR,-1))
  with self.assertRaises(Forbidden): identity(sign(ACTOR)+'mismatch')
 def test_roles_and_memberships(self):
  d,_=self.req(self.analyst,'me');self.assertEqual([(r['id'],r['role']) for r in d['companies']],[(ORG,'analyst')])
  d,_=self.req(self.other,'me');self.assertEqual(d['companies'][0]['id'],OTHER)
 def test_cross_company_api(self):
  self.req(self.other,ROOT+'analysis'+Q,status=404);self.req(self.analyst,'company/'+OTHER+'/catalog',status=404)
 def test_cross_company_raw_rls(self):
  with db(ACTOR) as c:
   c.execute('SELECT count(*) n FROM companies');self.assertEqual(c.fetchone()['n'],1)
   c.execute('SELECT count(*) n FROM accounts WHERE company_id=%s',(OTHER,));self.assertEqual(c.fetchone()['n'],0)
 def test_cross_company_writes_db(self):
  with self.assertRaises(InsufficientPrivilege),db(ACTOR) as c:c.execute('INSERT INTO accounts VALUES(%s,%s,%s,%s,%s)',(OTHER,'X','Unauthorized','cash',1))
 def test_audit_mutation_blocked(self):
  with self.assertRaises(InsufficientPrivilege),db(ACTOR) as c:c.execute('DELETE FROM audit_log')
 def test_audit_permission(self):
  self.req(self.analyst,ROOT+'audit',status=403); data,_=self.req(self.cfo,ROOT+'audit');self.assertTrue(any(r['operation']=='LOGIN' for r in data))
 def test_read_only_viewer(self): self.req(self.executive,ROOT+'versions',{'name':'no','kind':'budget'},403)
 def test_financial_output(self):
  d,_=self.req(self.analyst,ROOT+'analysis'+Q);self.assertEqual(d['actual']['revenue'],'2967000.0000');self.assertEqual(d['approved_budget']['revenue'],'2848320.0000');self.assertEqual(len(d['weekly_cash']),13)
 def test_disallowed_date_range(self): self.req(self.analyst,ROOT+'analysis?start=2026-12&end=2026-09',status=400)
 def test_import_approve_new_session_and_dupe(self):
  tag=uuid.uuid4().hex[:10]; payload=f'period,account,amount,currency,reference\n2026-12,1000,120,SAR,{tag}a\n2026-12,4000,-120,SAR,{tag}b\n'; b={'kind':'general_ledger','filename':tag+'.csv','file':base64.b64encode(payload.encode()).decode()};d,_=self.req(self.analyst,ROOT+'imports',b);bid=d['id'];q='?start=2026-12&end=2026-12'; review={'reason':'Reconciled synthetic rows'}
  # Isolate persistence check to the exact staged batch in the report trace.
  prior,_=self.req(self.analyst,ROOT+'analysis'+q);self.assertFalse(any(r['batch_id']==bid for r in prior['source_rows']))
  self.req(self.executive,ROOT+'imports/'+bid+'/approved',review,403);self.req(self.cfo,ROOT+'imports/'+bid+'/approved',review)
  after,_=self.req(self.analyst,ROOT+'analysis'+q);self.assertEqual(len([r for r in after['source_rows'] if r['batch_id']==bid]),2);self.req(self.analyst,ROOT+'imports',b,409)
  with self.assertRaises(RaiseException),db(ACTOR) as c:c.execute('UPDATE imports SET filename=%s WHERE id=%s',('changed.csv',bid))
 def test_version_transition_and_lock(self):
  b={'kind':'budget','name':'Budget QA '+uuid.uuid4().hex[:8],'lines':[{'period':'2027-03','account':'6100','amount':'120'}]}; d,_=self.req(self.analyst,ROOT+'versions',b); v=d['id']; p=ROOT+'versions/'+v+'/'; self.req(self.cfo,p+'approved',{'reason':'not submitted'},409);self.req(self.analyst,p+'submitted',{});self.req(self.analyst,p+'approved',{'reason':'self'},403);self.req(self.cfo,p+'approved',{'reason':'Verified line'});self.req(self.analyst,p+'lines',{'lines':b['lines']},409)
  with self.assertRaises(RaiseException),db(ACTOR) as c:c.execute('UPDATE plan_lines SET amount=0 WHERE version_id=%s',(v,))
  d,_=self.req(self.analyst,ROOT+'versions',{'kind':'budget','name':'Revision '+uuid.uuid4().hex[:8],'parent':v}); lines,_=self.req(self.analyst,ROOT+'versions/'+d['id']);self.assertEqual(lines[0]['amount'],'120.0000')
 def test_forecast_version_approval(self):
  b={'kind':'forecast','name':'Forecast QA '+uuid.uuid4().hex[:8],'asof':'2026-11','horizon':3,'generate':True,'assumptions':{'sales_growth':'.10'},'reason':'10 percent assumption test'}; d,_=self.req(self.analyst,ROOT+'versions',b); v=d['id'];p=ROOT+'versions/'+v+'/'; self.req(self.analyst,p+'submitted',{});self.req(self.cfo,p+'approved',{'reason':'Reviewed assumption'});lines,_=self.req(self.analyst,ROOT+'versions/'+v);self.assertEqual(next(r['amount'] for r in lines if r['account']=='4000' and r['period']=='2026-12'),'1111000.0000')
 def test_commitment_over_budget_and_approval(self):
  tag=uuid.uuid4().hex[:6]; b={'kind':'budget','name':'Commitment QA '+tag,'lines':[{'period':'2027-04','account':'6100','amount':'100','department':'OPS'}]};d,_=self.req(self.analyst,ROOT+'versions',b);v=d['id'];self.req(self.analyst,ROOT+'versions/'+v+'/submitted',{});self.req(self.cfo,ROOT+'versions/'+v+'/approved',{'reason':'QA'});base={**b['lines'][0],'version':v,'description':'Synthetic commitment '+tag}
  r,_=self.req(self.analyst,ROOT+'commitments',{**base,'amount':'101'});self.req(self.cfo,ROOT+'commitments/'+r['id']+'/open',{'reason':'Test cap'},409);self.req(self.cfo,ROOT+'commitments/'+r['id']+'/rejected',{'reason':'Above budget'});
  # Isolate current budget usage by using the test version's available line and close it after approval.
  r,_=self.req(self.analyst,ROOT+'commitments',{**base,'amount':'60'});self.req(self.cfo,ROOT+'commitments/'+r['id']+'/open',{'reason':'Within budget'});self.req(self.cfo,ROOT+'commitments/'+r['id']+'/closed',{'reason':'Test complete'});
 def test_export_formats(self):
  for fmt,expected in [('csv',b'\xef\xbb\xbf'),('xlsx',b'PK'),('pdf',b'%PDF')]:
   with self.subTest(fmt=fmt):
    d,h=self.req(self.analyst,ROOT+'report/executive/'+fmt+Q+'&lang=ar');self.assertTrue(d.startswith(expected));self.assertIn('attachment',h['Content-Disposition']);
    if fmt=='xlsx': self.assertTrue(load_workbook(io.BytesIO(d)).active.sheet_view.rightToLeft)
 def test_scenario_persists_without_changing_actuals(self):
  b={'name':'QA scenario '+uuid.uuid4().hex[:8],'sales':'0.1','cogs':'0','opex':'0','collection_delay':'0','interest_delta':'100','capex_delta':'200','reason':'Documented QA sensitivity','save':True}
  initial,_=self.req(self.analyst,ROOT+'analysis'+Q); rows,_=self.req(self.analyst,ROOT+'scenario'+Q,b);self.assertEqual(rows[0]['cash_impact'],'-300.00')
  final,_=self.req(self.executive,ROOT+'analysis'+Q);self.assertEqual(initial['actual'],final['actual']);self.assertTrue(any(r['name']==b['name'] for r in final['scenarios']))
  ar,_=self.req(self.executive,ROOT+'report/scenarios/csv'+Q);self.assertIn(b['name'].encode(),ar)
 def test_logout(self):
  s=Session(self.base,'executive');_,h=self.req(s,'logout',{});self.assertIn('HttpOnly',h['Set-Cookie']);self.req(s,'me',status=403)
