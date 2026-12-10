import os,uuid,json,hashlib
from contextlib import contextmanager
from decimal import Decimal
from datetime import date
import psycopg2
from psycopg2.extras import RealDictCursor,Json,execute_values
from .imports import read_pack,general_import,text
from .finance import decimal,month,COSTS
from .analytics import analyze

class Forbidden(Exception): pass
class Missing(Exception): pass
class Conflict(Exception): pass
WRITERS={'super_admin','cfo','finance_director','finance_manager','fpa_manager','analyst'}
APPROVERS={'super_admin','cfo','finance_director','finance_manager'}
REQUESTERS=WRITERS|{'department_manager','project_manager'}
IMPORT_TYPES={'trial_balance','general_ledger','income_statement','balance_sheet','cash_flow','ar','ap','payroll','inventory','project'}

def uid(v):
    try: return str(uuid.UUID(str(v)))
    except ValueError: raise ValueError('Invalid record ID') from None

def one(cur):
    row=cur.fetchone()
    if row is None: raise Missing('Record not found')
    return row

@contextmanager
def db(actor,reason=''):
    conn=psycopg2.connect(os.environ['DATABASE_URL'],connect_timeout=5)
    try:
        with conn,conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SET LOCAL search_path=fpa,public; SET LOCAL statement_timeout=10000")
            cur.execute("SELECT set_config('fpa.actor',%s,true),set_config('fpa.reason',%s,true)",(uid(actor),reason))
            yield cur
    finally:
        conn.close()

def company(cur,actor,cid,allowed=None):
    cur.execute('SELECT c.*,m.role FROM companies c JOIN memberships m ON c.id=m.company_id WHERE m.user_id=%s AND m.active AND c.id=%s',(actor,uid(cid)))
    org=one(cur)
    if allowed is not None and org['role'] not in allowed: raise Forbidden('Role not authorized')
    return org

def scalar(cur): return next(iter(one(cur).values()))

def digest(blob): return hashlib.sha256(blob).hexdigest()

def pack_stage(cur,cid,actor,blob,name,currency):
    if currency!='SAR': raise ValueError('This pack uses SAR and does not contain FX rates')
    payload=read_pack(blob); pid=str(uuid.uuid4())
    cur.execute('INSERT INTO packs(company_id,id,name,sha256,data,actor_id) VALUES(%s,%s,%s,%s,%s,%s)',(cid,pid,text(name),digest(blob),Json(payload),actor))
    return dict(id=pid,company=payload['company'],status='draft',rows={k:len(v) for k,v in payload.items() if isinstance(v,list)})

def pack_review(cur,cid,id,actor,action,reason):
    if action not in ('approved','rejected'): raise ValueError('Invalid review action')
    cur.execute('SELECT actor_id,status FROM packs WHERE company_id=%s AND id=%s FOR UPDATE',(cid,uid(id))); row=one(cur)
    if row['actor_id']==actor: raise Forbidden('A different person must review this pack')
    if row['status']!='draft': raise Conflict('Pack already reviewed')
    cur.execute('UPDATE packs SET status=%s,reviewer_id=%s,reason=%s,reviewed_at=now() WHERE company_id=%s AND id=%s',(action,actor,text(reason),cid,id))
    return dict(id=id,status=action)

def stage_import(cur,cid,actor,kind,blob,name,mapping,currency):
    if kind not in IMPORT_TYPES: raise ValueError('Unknown import type')
    cur.execute('SELECT code,normal_sign FROM accounts WHERE company_id=%s',(cid,)); accounts={r['code']:r['normal_sign'] for r in cur.fetchall()}
    cur.execute('SELECT month FROM periods WHERE company_id=%s AND NOT locked',(cid,)); allowed={r['month'].isoformat()[:7] for r in cur.fetchall()}
    parsed=general_import(blob,name,mapping,accounts,allowed,currency,kind)
    cur.execute('SELECT kind,code FROM dimensions WHERE company_id=%s',(cid,)); dims={(r['kind'],r['code']) for r in cur.fetchall()}
    dk=('entity','branch','department','project','cost_center','profit_center','product','customer','service')
    for r in parsed:
        if any(r[k] and (k,r[k]) not in dims for k in dk): raise ValueError(f"Unmapped organization dimension on source row {r['row_no']}")
    bid=str(uuid.uuid4()); cur.execute('INSERT INTO imports(company_id,id,kind,filename,sha256,actor_id) VALUES(%s,%s,%s,%s,%s,%s)',(cid,bid,kind,text(name),digest(blob),actor))
    execute_values(cur,'INSERT INTO source_lines(company_id,batch_id,row_no,month,account,amount,currency,reference,raw,entity,branch,department,project,cost_center,profit_center,product,customer,service) VALUES %s',[(cid,bid,r['row_no'],r['period']+'-01',r['account'],r['amount'],r['currency'],r['reference'],Json(r['raw']),*[r[k] for k in dk]) for r in parsed],page_size=500)
    return dict(id=bid,status='draft',rows=len(parsed),sha256=digest(blob))

def review_import(cur,cid,id,actor,action):
    if action not in ('approved','rejected'): raise ValueError('Invalid review action')
    # Serialize approval across the tenant to avoid overlapping source approval races.
    cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",(cid,))
    id=uid(id); cur.execute('SELECT kind,actor_id,state FROM imports WHERE company_id=%s AND id=%s FOR UPDATE',(cid,id)); batch=one(cur)
    if batch['actor_id']==actor: raise Forbidden('A different person must approve this import')
    if batch['state']!='draft': raise Conflict('Import already reviewed')
    if action=='approved':
        cur.execute('''SELECT 1 FROM source_lines n JOIN periods p ON (p.company_id,p.month)=(n.company_id,n.month) WHERE n.company_id=%s AND n.batch_id=%s AND p.locked LIMIT 1''',(cid,id))
        if cur.fetchone(): raise Conflict('Import contains a locked period')
        cur.execute('''SELECT 1 FROM source_lines n JOIN source_lines o USING(company_id,month,account,entity,branch,department,project,cost_center,profit_center,product,customer,service) JOIN imports i ON (i.company_id,i.id)=(o.company_id,o.batch_id) WHERE n.company_id=%s AND n.batch_id=%s AND i.state='approved' AND (o.reference=n.reference OR %s NOT IN ('general_ledger','ar','ap') OR i.kind NOT IN ('general_ledger','ar','ap')) LIMIT 1''',(cid,id,batch['kind']))
        if cur.fetchone(): raise Conflict('Overlapping or duplicate approved financial source; reconcile before importing')
    cur.execute('UPDATE imports SET state=%s,reviewed_by=%s,reviewed_at=now() WHERE company_id=%s AND id=%s',(action,actor,cid,id))
    return dict(id=id,status=action)

def current_versions(cur,cid):
    cur.execute('SELECT id,kind,name,status,parent_id,created_by,created_at,approved_by,approved_at,reason FROM versions WHERE company_id=%s ORDER BY created_at DESC,id DESC LIMIT 250',(cid,)); return cur.fetchall()

def base_data(cur,cid,org,options):
    cur.execute("""SELECT to_char(s.month,'YYYY-MM') period,s.account,a.label,a.category,s.amount,s.entity,s.branch,s.department,s.project,s.cost_center,s.profit_center,s.product,s.customer,s.service,s.reference,s.row_no,s.raw,i.id batch_id,i.filename FROM source_lines s JOIN accounts a ON (a.company_id,a.code)=(s.company_id,s.account) JOIN imports i ON (i.company_id,i.id)=(s.company_id,s.batch_id) WHERE s.company_id=%s AND i.state='approved' AND s.month BETWEEN %s::date-interval '12 months' AND %s::date AND (i.kind NOT IN ('ar','ap','payroll','project','inventory') OR i.filename='synthetic-finance-demo.csv') ORDER BY s.month,s.account,s.row_no LIMIT 50001""",(cid,options['start']+'-01',options['end']+'-01'))
    actual=cur.fetchall()
    if len(actual)>50000: raise ValueError('Selection exceeds 50,000 financial lines; reduce the period range')
    data=dict(actual=actual,currency=org['base_currency'],policy=org['policy'],minimum_cash=org['policy'].get('minimum_cash',0))
    versions=current_versions(cur,cid); data['drivers']={}
    for kind in ('budget','forecast'):
        explicit=options.get(kind)
        if explicit:
            version=next((r for r in versions if r['kind']==kind and r['id']==explicit and r['status']=='approved'),None)
            if not version: raise Missing('Approved version not found')
        else:
            cur.execute("SELECT v.id,v.kind,v.name,v.approved_at FROM versions v WHERE v.company_id=%s AND v.kind=%s AND v.status='approved' AND EXISTS (SELECT 1 FROM plan_lines l WHERE l.company_id=v.company_id AND l.version_id=v.id AND l.month BETWEEN %s AND %s) ORDER BY v.approved_at DESC,v.id DESC LIMIT 1",(cid,kind,options['start']+'-01',options['end']+'-01'))
            version=cur.fetchone()
        data[kind+'_selected']=version
        if not version: data[kind]=[]; continue
        cur.execute("SELECT to_char(l.month,'YYYY-MM') period,l.account,a.label,a.category,l.department,l.project,l.amount FROM plan_lines l JOIN accounts a ON (a.company_id,a.code)=(l.company_id,l.account) WHERE l.company_id=%s AND l.version_id=%s",(cid,version['id'])); data[kind]=cur.fetchall()
        if kind=='forecast':
            cur.execute('SELECT name,value FROM assumptions WHERE company_id=%s AND version_id=%s',(cid,version['id'])); data['drivers']={r['name']:r['value'] for r in cur.fetchall()}
    cur.execute("SELECT id,party,reference,kind,issue_date::text,due_date::text,outstanding FROM open_items WHERE company_id=%s LIMIT 10000",(cid,)); items=cur.fetchall(); data.update({k:[r for r in items if r['kind']==k] for k in ('ar','ap')})
    cur.execute("SELECT movement_date::text,category,amount,description FROM cash_movements WHERE company_id=%s ORDER BY movement_date LIMIT 10000",(cid,)); data['cash_movements']=cur.fetchall()
    cur.execute("SELECT DISTINCT ON(month,account) to_char(month,'YYYY-MM') period,account,owner,explanation,action,status FROM variance_notes WHERE company_id=%s ORDER BY month,account,created_at DESC",(cid,)); data['notes']=cur.fetchall()
    cur.execute("SELECT to_char(c.month,'YYYY-MM') period,c.account,c.department,c.project,c.amount,a.category FROM commitments c JOIN accounts a ON (a.company_id,a.code)=(c.company_id,c.account) WHERE c.company_id=%s AND c.state='open'",(cid,)); data['commitments']=cur.fetchall()
    return data

def get_analysis(cur,cid,org,options):
    pid=options.get('pack')
    if pid:
        cur.execute("SELECT name,data FROM packs WHERE company_id=%s AND id=%s AND status='approved'",(cid,uid(pid))); pack=one(cur); data=pack['data']; data['policy']=org['policy']
    else: data=base_data(cur,cid,org,options)
    cur.execute('SELECT id,name,sales,cogs,opex,collection_delay,interest_delta,capex_delta,reason FROM scenario_specs WHERE company_id=%s ORDER BY created_at DESC LIMIT 100',(cid,)); data['saved_scenarios']=cur.fetchall()
    out=analyze(data,options['start'],options['end'],options['filters'],options['horizon']); out.update(status=('Synthetic workbook' if os.environ.get('FPA_DEMO')=='1' else 'Approved imported workbook') if pid else ('Synthetic demo' if os.environ.get('FPA_DEMO')=='1' else 'Approved sources only'), budget_selected=data.get('budget_selected'),forecast_selected=data.get('forecast_selected'),pack=pid,departments=[r['name'] for r in data.get('departments',[])],minimum_cash=data.get('minimum_cash'))
    return out

def create_version(cur,cid,actor,org,body):
    kind=body.get('kind'); name=text(body.get('name')); parent=body.get('parent') or None
    if kind not in ('budget','forecast','scenario','management_adjustment'): raise ValueError('Invalid plan type')
    v=str(uuid.uuid4())
    if parent:
        parent=uid(parent); cur.execute("SELECT kind,status FROM versions WHERE company_id=%s AND id=%s",(cid,parent)); source=one(cur)
        if source['kind']!=kind or source['status']!='approved': raise ValueError('Parent must be an approved version of the same type')
    cur.execute('INSERT INTO versions(company_id,id,kind,name,parent_id,created_by,reason) VALUES(%s,%s,%s,%s,%s,%s,%s)',(cid,v,kind,name,parent,actor,body.get('reason')))
    if parent:
        cur.execute('INSERT INTO plan_lines SELECT company_id,%s,month,account,department,project,amount,driver FROM plan_lines WHERE company_id=%s AND version_id=%s',(v,cid,parent))
        cur.execute('INSERT INTO assumptions SELECT company_id,%s,name,value,reason FROM assumptions WHERE company_id=%s AND version_id=%s',(v,cid,parent))
    assumptions=body.get('assumptions',{})
    if assumptions:
        if kind!='forecast' or not isinstance(assumptions,dict): raise ValueError('Forecast driver overrides only')
        why=text(body.get('reason'))
        rules={'sales_growth':(-.99,2),'service_growth':(-.99,2),'payroll_growth':(-.99,2),'cost_inflation':(-.99,2),'cogs_ratio':(0,2),'collection_days':(0,365),'payment_days':(0,365),'rent':(0,1e10),'marketing':(0,1),'transport':(0,1)}
        for k,value in assumptions.items():
            n=decimal(value)
            if k not in rules or not decimal(rules[k][0])<=n<=decimal(rules[k][1]): raise ValueError('Driver outside allowed range')
            cur.execute('INSERT INTO assumptions VALUES(%s,%s,%s,%s,%s) ON CONFLICT(company_id,version_id,name) DO UPDATE SET value=EXCLUDED.value,reason=EXCLUDED.reason',(cid,v,k,n,why))
    if body.get('generate'):
        if kind!='forecast' or parent: raise ValueError('Generate a fresh forecast instead of revising an existing one')
        from .finance import forecast,plus_month
        asof=month(body.get('asof')); actual=base_data(cur,cid,org,dict(start=asof,end=asof))['actual']; actual=[r for r in actual if r['period']==asof]
        results=[r for r in forecast(actual,assumptions,int(body.get('horizon',12))) if not r['account'].startswith('DRIVER-')]
        if not results: raise ValueError('No approved actuals in the selected period')
        grouped={}
        for r in results:
            key=(r['period'],r['account'],r['department'],r['project']); grouped[key]=grouped.get(key,Decimal(0))+r['amount']
        save_lines(cur,cid,v,[dict(period=k[0],account=k[1],department=k[2],project=k[3],amount=str(n)) for k,n in grouped.items()])
    elif body.get('lines'): save_lines(cur,cid,v,body['lines'])
    return dict(id=v,status='draft')

def save_lines(cur,cid,v,lines):
    if not isinstance(lines,list) or not 1<=len(lines)<=10000: raise ValueError('Provide one to 10,000 plan lines')
    for line in lines:
        if not isinstance(line,dict): raise ValueError('Invalid plan line')
        p=month(line.get('period')); amount=decimal(line.get('amount')); account=text(line.get('account')); dep=line.get('department') or ''; proj=line.get('project') or ''
        if amount.as_tuple().exponent < -4: raise ValueError('Maximum 4 decimal places')
        cur.execute('SELECT 1 FROM periods WHERE company_id=%s AND month=%s AND NOT locked',(cid,p+'-01'))
        if not cur.fetchone(): raise ValueError('Unknown or locked period')
        cur.execute('SELECT 1 FROM accounts WHERE company_id=%s AND code=%s',(cid,account))
        if not cur.fetchone(): raise ValueError('Unmapped account')
        for key,val in [('department',dep),('project',proj)]:
            if val:
                cur.execute('SELECT 1 FROM dimensions WHERE company_id=%s AND kind=%s AND code=%s',(cid,key,text(val)))
                if not cur.fetchone(): raise ValueError('Unmapped '+key)
        cur.execute('INSERT INTO plan_lines(company_id,version_id,month,account,department,project,amount) VALUES(%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(company_id,version_id,month,account,department,project) DO UPDATE SET amount=EXCLUDED.amount',(cid,v,p+'-01',account,dep,proj,amount))

def version_action(cur,cid,v,actor,role,action,body):
    v=uid(v); cur.execute('SELECT created_by,status FROM versions WHERE company_id=%s AND id=%s FOR UPDATE',(cid,v)); row=one(cur)
    if action in ('lines','submitted'):
        if role not in WRITERS or actor!=row['created_by']: raise Forbidden('Only the version owner may edit or submit')
        if row['status']!='draft': raise Conflict('Version is not a draft')
        if action=='lines': save_lines(cur,cid,v,body.get('lines')); return dict(id=v,status='draft')
        cur.execute('SELECT 1 FROM plan_lines WHERE company_id=%s AND version_id=%s LIMIT 1',(cid,v))
        if not cur.fetchone(): raise ValueError('Cannot submit a version without plan lines')
        cur.execute("UPDATE versions SET status='submitted' WHERE company_id=%s AND id=%s",(cid,v))
    elif action in ('approved','rejected'):
        if role not in APPROVERS or actor==row['created_by']: raise Forbidden('A different authorized reviewer is required')
        if row['status']!='submitted': raise Conflict('Version must be submitted')
        cur.execute('UPDATE versions SET status=%s,approved_by=%s,approved_at=now(),reason=%s WHERE company_id=%s AND id=%s',(action,actor,text(body.get('reason')),cid,v))
    else: raise ValueError('Unknown version action')
    return dict(id=v,status=action)

def commitment_action(cur,cid,id,actor,org,action,body):
    cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",(cid,))
    if action=='request':
        id=str(uuid.uuid4()); v=uid(body.get('version')); p=month(body.get('period'))+'-01'; a=text(body.get('account')); dep=body.get('department') or ''; proj=body.get('project') or ''; value=decimal(body.get('amount'))
        cur.execute("SELECT a.category,p.locked FROM accounts a JOIN periods p USING(company_id) WHERE a.company_id=%s AND a.code=%s AND p.month=%s",(cid,a,p)); target=one(cur)
        if target['category'] not in COSTS or target['locked'] or value<=0 or value.as_tuple().exponent<-4: raise ValueError('Commitment requires positive spending in an open period')
        cur.execute("SELECT 1 FROM plan_lines l JOIN versions v ON (l.company_id,l.version_id)=(v.company_id,v.id) WHERE l.company_id=%s AND l.version_id=%s AND v.kind='budget' AND v.status='approved' AND l.month=%s AND l.account=%s AND l.department=%s AND l.project=%s",(cid,v,p,a,dep,proj)); one(cur)
        cur.execute("INSERT INTO commitments(company_id,id,version_id,month,account,department,project,amount,description,state,requested_by) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,'requested',%s)",(cid,id,v,p,a,dep,proj,value,text(body.get('description')),actor)); return dict(id=id,state='requested')
    if action not in ('open','rejected','closed'): raise ValueError('Unknown commitment action')
    if org['role'] not in APPROVERS: raise Forbidden('Authorized approver required')
    id=uid(id); cur.execute('SELECT * FROM commitments WHERE company_id=%s AND id=%s FOR UPDATE',(cid,id)); r=one(cur)
    if r['requested_by']==actor: raise Forbidden('A different approver is required')
    if (action=='closed' and r['state']!='open') or (action!='closed' and r['state']!='requested'): raise Conflict('Invalid commitment transition')
    if action=='open':
        fields=(cid,r['month'],r['account'],r['department'],r['project']); cur.execute('SELECT amount FROM plan_lines WHERE company_id=%s AND month=%s AND account=%s AND department=%s AND project=%s AND version_id=%s',(*fields,r['version_id'])); approved=scalar(cur)
        cur.execute("SELECT coalesce(sum(s.amount),0) FROM source_lines s JOIN imports i ON (s.company_id,s.batch_id)=(i.company_id,i.id) WHERE i.state='approved' AND i.kind NOT IN ('ar','ap','payroll','project','inventory') AND (s.company_id,s.month,s.account,s.department,s.project)=(%s,%s,%s,%s,%s)",fields); actual=scalar(cur)
        cur.execute("SELECT coalesce(sum(amount),0) FROM commitments WHERE (company_id,month,account,department,project)=(%s,%s,%s,%s,%s) AND state='open'",fields); opened=scalar(cur)
        if not org['policy'].get('allow_over_budget',False) and approved-actual-opened<r['amount']: raise Conflict('Over budget: available '+str(approved-actual-opened))
    cur.execute('UPDATE commitments SET state=%s,approved_by=%s WHERE company_id=%s AND id=%s',(action,actor,cid,id)); return dict(id=id,state=action)
