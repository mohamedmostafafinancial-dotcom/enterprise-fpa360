import os,json,base64,binascii,uuid,mimetypes,hmac,hashlib,secrets,time,threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse,parse_qs
from urllib.request import Request,urlopen
from urllib.error import HTTPError,URLError
from http.cookies import SimpleCookie
from functools import lru_cache
import jwt,psycopg2
from .store import *
from .reports import REPORTS,export

ROOT=Path(__file__).resolve().parents[1]; DIST=ROOT/'web'/'dist'
DEMO=os.environ.get('FPA_DEMO')=='1'; KEY=secrets.token_bytes(32); TTL=900
DEMO_PERSONAS={'analyst':'10000000-0000-0000-0000-000000000001','cfo':'10000000-0000-0000-0000-000000000002','executive':'10000000-0000-0000-0000-000000000003','other':'10000000-0000-0000-0000-000000000004'}
SUPABASE=os.environ.get('SUPABASE_URL','').rstrip('/'); PUBLISHABLE=os.environ.get('SUPABASE_PUBLISHABLE_KEY',''); ISSUER=SUPABASE+'/auth/v1'
LIMITS={}; GUARD=threading.Lock()

@lru_cache
def jwks(): return jwt.PyJWKClient(ISSUER+'/.well-known/jwks.json',timeout=5)

def verify_supabase(token):
    try:
        pub=jwks().get_signing_key_from_jwt(token)
        if pub.algorithm_name not in ('ES256','RS256'): raise ValueError('Unsupported signing algorithm')
        claims=jwt.decode(token,pub.key,algorithms=['ES256','RS256'],audience='authenticated',issuer=ISSUER,options={'require':['exp','iat','sub','aud','iss']})
        return uid(claims['sub'])
    except Exception: raise Forbidden('Session expired or invalid') from None

def sign(actor,ttl=TTL):
    raw=f'{actor}.{int(time.time())+ttl}.{secrets.token_hex(8)}'; return raw+'.'+hmac.new(KEY,raw.encode(),hashlib.sha256).hexdigest()

def identity(raw):
    if not raw: raise Forbidden('Sign in first')
    if not DEMO: return verify_supabase(raw)
    try:
        actor,deadline,nonce,sig=raw.split('.'); wanted=hmac.new(KEY,f'{actor}.{deadline}.{nonce}'.encode(),hashlib.sha256).hexdigest()
        if not hmac.compare_digest(wanted,sig) or int(deadline)<=time.time() or actor not in DEMO_PERSONAS.values(): raise ValueError()
        return actor
    except ValueError: raise Forbidden('Session expired or invalid') from None

def options(q):
    g=lambda k,d='':q.get(k,[d])[-1]
    start=month(g('start','2026-09' if DEMO else date.today().isoformat()[:7])); end=month(g('end','2026-11' if DEMO else start)); h=int(g('horizon','12'))
    return dict(start=start,end=end,horizon=h,pack=g('pack'),budget=g('budget'),forecast=g('forecast'),filters={k:g(k) for k in ('department','project','branch','entity')})

class Handler(BaseHTTPRequestHandler):
    server_version='FPA360'; sys_version=''
    def setup(self):
        super().setup(); self.connection.settimeout(20)
    def log_message(self,fmt,*args):
        # Do not log URLs, tokens, uploaded filenames, or financial values.
        pass
    def response(self,status,payload,mime='application/json; charset=utf-8',headers=()):
        if not isinstance(payload,bytes): payload=json.dumps(payload,ensure_ascii=False,default=str,separators=(',',':')).encode()
        self.send_response(status); self.send_header('Content-Type',mime); self.send_header('Content-Length',str(len(payload))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('X-Frame-Options','DENY'); self.send_header('Referrer-Policy','no-referrer'); self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'self'");
        if not DEMO: self.send_header('Strict-Transport-Security','max-age=31536000')
        for k,v in headers: self.send_header(k,v)
        self.end_headers(); self.wfile.write(payload)
    def body(self):
        if self.headers.get_content_type()!='application/json': raise ValueError('Use application/json')
        n=int(self.headers.get('Content-Length','0'))
        if not 0<n<=5_500_000: raise ValueError('Invalid or oversized request')
        d=json.loads(self.rfile.read(n))
        if not isinstance(d,dict): raise ValueError('Expected a JSON object')
        return d
    def session(self):
        jar=SimpleCookie(); jar.load(self.headers.get('Cookie','')); return identity(jar['fpa_session'].value if 'fpa_session' in jar else None)
    def cookie(self,token='',ttl=0):
        return ('Set-Cookie',f'fpa_session={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={ttl}'+('' if DEMO else '; Secure'))
    def same_origin(self):
        origin=self.headers.get('Origin'); expected=os.environ.get('FPA_ORIGIN',f'http://{self.headers.get("Host")}') if DEMO else os.environ['FPA_ORIGIN']
        if origin!=expected: raise Forbidden('Cross-origin writes are not allowed')
    def throttle(self):
        now=int(time.time()); ip=self.client_address[0]
        with GUARD:
            if len(LIMITS)>5000: LIMITS.clear()
            start,count=LIMITS.get(ip,(now,0)); count=count+1 if now-start<60 else 1; LIMITS[ip]=(start if now-start<60 else now,count)
        return count<=30
    def login(self,body):
        if not self.throttle(): return self.response(429,{'error':'Wait one minute before retrying'})
        if DEMO:
            actor=DEMO_PERSONAS.get(body.get('persona'))
            if not actor: raise Forbidden('Unknown demo role')
            token=sign(actor); ttl=TTL
        else:
            request=Request(ISSUER+'/token?grant_type=password',data=json.dumps({'email':text(body.get('email')),'password':text(body.get('password'))}).encode(),headers={'apikey':PUBLISHABLE,'Content-Type':'application/json'},method='POST')
            try:
                with urlopen(request,timeout=8) as res: data=json.load(res)
            except HTTPError as e:
                if e.code in (400,401,403): raise Forbidden('Sign-in failed') from None
                if e.code==429: return self.response(429,{'error':'Sign-in rate limit'})
                raise URLError('Authentication service unavailable') from None
            token=data['access_token']; actor=verify_supabase(token); ttl=min(TTL,int(data['expires_in']))
        with db(actor,'Sign in') as cur:
            cur.execute("SELECT fpa.record_login()")
        self.response(200,{'ok':True},headers=[self.cookie(token,ttl)])
    def run_route(self,method):
        path=urlparse(self.path); parts=path.path.strip('/').split('/'); q=parse_qs(path.query)
        if parts[0]!='api':
            if method!='GET': raise Missing('Route not found')
            if path.path=='/': fp=DIST/'index.html'
            elif len(parts)==2 and parts[0]=='assets' and parts[1].replace('-','').replace('.','').replace('_','').isalnum(): fp=DIST/'assets'/parts[1]
            else: raise Missing('Page not found')
            if not fp.is_file(): raise Missing('Run the web build first')
            return self.response(200,fp.read_bytes(),mimetypes.guess_type(fp)[0] or 'application/octet-stream')
        if method=='POST': self.same_origin()
        if method=='GET' and parts==['api','config']: return self.response(200,dict(demo=DEMO))
        if method=='GET' and parts==['api','health']: return self.response(200,{'status':'running'})
        if method=='POST' and parts==['api','login']: return self.login(self.body())
        if method=='POST' and parts==['api','logout']: return self.response(200,{'ok':True},headers=[self.cookie()])
        actor=self.session()
        if method=='GET' and parts==['api','me']:
            with db(actor) as cur:
                cur.execute('SELECT c.id,c.name,c.base_currency,c.fiscal_start,m.role FROM companies c JOIN memberships m ON c.id=m.company_id WHERE m.user_id=%s AND m.active ORDER BY c.name',(actor,)); result=cur.fetchall()
            return self.response(200,dict(actor=actor,companies=result,demo=DEMO))
        if len(parts)<4 or parts[1]!='company': raise Missing('Route not found')
        cid=uid(parts[2]); act=parts[3]; tail=parts[4:]; b=self.body() if method=='POST' else {}
        reason=b.get('reason','')
        if not isinstance(reason,str) or len(reason)>200: raise ValueError('Reason must be no longer than 200 characters')
        with db(actor,reason) as cur:
            org=company(cur,actor,cid); role=org['role']
            def allow(roles):
                if role not in roles: raise Forbidden('Role not authorized')
            if method=='GET':
                if act=='analysis': result=get_analysis(cur,cid,org,options(q))
                elif act=='report' and len(tail)==2:
                    o=options(q); lang=q.get('lang',['en'])[0]; result=get_analysis(cur,cid,org,o); payload,mime=export(tail[0],result,tail[1],lang,o['filters'])
                    return self.response(200,payload,mime,[('Content-Disposition',f'attachment; filename="fpa360-{tail[0]}.{tail[1]}"')])
                elif act=='catalog':
                    cur.execute('SELECT code,label,category,normal_sign FROM accounts WHERE company_id=%s ORDER BY code',(cid,)); acct=cur.fetchall(); cur.execute('SELECT kind,code,label FROM dimensions WHERE company_id=%s ORDER BY kind,code',(cid,)); result=dict(accounts=acct,dimensions=cur.fetchall(),reports=REPORTS)
                elif act=='versions':
                    if tail:
                        cur.execute("SELECT to_char(month,'YYYY-MM') period,account,department,project,amount FROM plan_lines WHERE company_id=%s AND version_id=%s ORDER BY month,account,department,project LIMIT 10000",(cid,uid(tail[0]))); result=cur.fetchall()
                    else: result=current_versions(cur,cid)
                elif act=='packs':
                    cur.execute("SELECT id,name,status,created_at,actor_id,reason,data->>'company' company,(SELECT min(x->>'period') FROM jsonb_array_elements(data->'actual') x) start_period,(SELECT max(x->>'period') FROM jsonb_array_elements(data->'actual') x) end_period FROM packs WHERE company_id=%s ORDER BY created_at DESC LIMIT 100",(cid,)); result=cur.fetchall()
                elif act=='imports':
                    cur.execute('SELECT id,kind,filename,state,sha256,actor_id,created_at,reviewed_at FROM imports WHERE company_id=%s ORDER BY created_at DESC LIMIT 100',(cid,)); result=cur.fetchall()
                elif act=='commitments':
                    cur.execute("SELECT *,to_char(month,'YYYY-MM') period FROM commitments WHERE company_id=%s ORDER BY month DESC,id LIMIT 200",(cid,)); result=cur.fetchall()
                elif act=='audit':
                    allow(APPROVERS|{'auditor'}); cur.execute('SELECT id,actor_id,at,operation,relation,reason FROM audit_log WHERE company_id=%s ORDER BY id DESC LIMIT 150',(cid,)); result=cur.fetchall()
                else: raise Missing('Route not found')
            elif method=='POST':
                if act in ('packs','imports'):
                    if not tail:
                        allow(WRITERS); name=text(b.get('filename'))
                        if not isinstance(b.get('file'),str): raise ValueError('File is required')
                        blob=base64.b64decode(b['file'],validate=True)
                        if act=='packs': result=pack_stage(cur,cid,actor,blob,name,org['base_currency'])
                        else:
                            if not isinstance(b.get('mapping',{}),dict): raise ValueError('Invalid mapping')
                            result=stage_import(cur,cid,actor,b.get('kind'),blob,name,b.get('mapping',{}),org['base_currency'])
                    elif len(tail)==2:
                        allow(APPROVERS); text(reason)
                        result=pack_review(cur,cid,tail[0],actor,tail[1],reason) if act=='packs' else review_import(cur,cid,tail[0],actor,tail[1])
                    else: raise Missing('Route not found')
                elif act=='versions':
                    if not tail: allow(WRITERS); result=create_version(cur,cid,actor,org,b)
                    elif len(tail)==2: result=version_action(cur,cid,tail[0],actor,role,tail[1],b)
                    else: raise Missing('Route not found')
                elif act=='commitments':
                    if not tail: allow(REQUESTERS); result=commitment_action(cur,cid,None,actor,org,'request',b)
                    elif len(tail)==2: text(reason); result=commitment_action(cur,cid,tail[0],actor,org,tail[1],b)
                    else: raise Missing('Route not found')
                elif act=='notes':
                    allow(WRITERS); code=text(b.get('account')); p=month(b.get('period')); status=b.get('status')
                    if status not in ('open','in_progress','closed'): raise ValueError('Invalid follow-up status')
                    cur.execute('INSERT INTO variance_notes(company_id,id,month,account,owner,explanation,action,status,author) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)',(cid,str(uuid.uuid4()),p+'-01',code,text(b.get('owner')),text(b.get('explanation')),text(b.get('action')),status,actor)); result={'ok':True}
                elif act=='accounts':
                    allow(APPROVERS); code,label,cat=text(b.get('code')),text(b.get('label')),text(b.get('category')); sign_value=int(b.get('sign',1)); cur.execute('INSERT INTO accounts VALUES(%s,%s,%s,%s,%s)',(cid,code,label,cat,sign_value)); result={'ok':True}
                elif act=='cash-movement':
                    allow(WRITERS); cur.execute('INSERT INTO cash_movements VALUES(%s,%s,%s,%s,%s,%s)',(cid,str(uuid.uuid4()),date.fromisoformat(text(b.get('date'))),text(b.get('category')),decimal(b.get('amount')),text(b.get('description')))); result={'ok':True}
                elif act=='open-item':
                    allow(WRITERS); cur.execute('INSERT INTO open_items VALUES(%s,%s,%s,%s,%s,%s,%s,%s)',(cid,str(uuid.uuid4()),b.get('kind'),text(b.get('reference')),text(b.get('party')),date.fromisoformat(text(b.get('issue_date'))),date.fromisoformat(text(b.get('due_date'))),decimal(b.get('outstanding')))); result={'ok':True}
                elif act=='scenario':
                    allow(WRITERS); from .finance import scenarios
                    o=options(q); out=get_analysis(cur,cid,org,o); spec={k:decimal(b.get(k)) for k in ('sales','cogs','opex','collection_delay')}; spec.update({k:decimal(b.get(k,0) or 0) for k in ('interest_delta','capex_delta')})
                    if any(not Decimal('-.99')<=spec[k]<=Decimal(3) for k in ('sales','cogs','opex')) or abs(spec['collection_delay'])>365: raise ValueError('Scenario assumptions out of range')
                    from .finance import plus_month
                    days=(date.fromisoformat(plus_month(o['end'],1)+'-01')-date.fromisoformat(o['start']+'-01')).days
                    name=text(b.get('name')); result=scenarios(out['source_rows'],[dict(name=name,**spec)],days)
                    if not result: raise ValueError('No approved baseline data in this selection')
                    if b.get('save') is True:
                        cur.execute('INSERT INTO scenario_specs(company_id,id,name,sales,cogs,opex,collection_delay,interest_delta,capex_delta,owner,reason) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',(cid,str(uuid.uuid4()),name,*[spec[k] for k in ('sales','cogs','opex','collection_delay','interest_delta','capex_delta')],actor,text(reason)))
                else: raise Missing('Route not found')
            else: raise Missing('Route not found')
        return self.response(200,result)
    def handle_route(self,method):
        try: return self.run_route(method)
        except Forbidden as e: status,error=403,str(e)
        except Missing as e: status,error=404,str(e)
        except Conflict as e: status,error=409,str(e)
        except (ValueError,TypeError,binascii.Error) as e: status,error=400,str(e)
        except psycopg2.errors.UniqueViolation: status,error=409,'Duplicate upload or existing record'
        except (psycopg2.errors.CheckViolation,psycopg2.errors.ForeignKeyViolation,psycopg2.errors.RaiseException,psycopg2.errors.NumericValueOutOfRange,psycopg2.errors.NotNullViolation): status,error=422,'Data violates a database integrity or immutability rule'
        except (psycopg2.OperationalError,URLError): status,error=503,'Service temporarily unavailable'
        except (BrokenPipeError,ConnectionResetError,TimeoutError): return
        except Exception as e:
            if DEMO and os.environ.get('FPA_DEBUG')=='1': import traceback; traceback.print_exc()
            status,error=500,'Unexpected server error'
        return self.response(status,{'error':error})
    def do_GET(self): return self.handle_route('GET')
    def do_POST(self): return self.handle_route('POST')

if __name__=='__main__':
    if not os.environ.get('DATABASE_URL'): raise SystemExit('DATABASE_URL is required')
    if DEMO and os.environ.get('FPA_HOST','127.0.0.1') not in ('127.0.0.1','localhost'): raise SystemExit('Role-switching demo can only listen on loopback')
    if not DEMO and (not SUPABASE.startswith('https://') or not PUBLISHABLE or not os.environ.get('FPA_ORIGIN','').startswith('https://')): raise SystemExit('SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY, and HTTPS FPA_ORIGIN required')
    ThreadingHTTPServer((os.environ.get('FPA_HOST','127.0.0.1'),int(os.environ.get('PORT','8066'))),Handler).serve_forever()
