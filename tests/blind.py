"""Use the same parser, persistence, review, analysis and export code as the API."""
from pathlib import Path
import json,sys,uuid
from backend.store import db,company,pack_stage,pack_review,get_analysis
from backend.reports import export

analyst='10000000-0000-0000-0000-000000000001'; cfo='10000000-0000-0000-0000-000000000002'; tenant='00000000-0000-0000-0000-000000000001'
source=Path(sys.argv[1]); output=Path(sys.argv[2]); output.mkdir(exist_ok=True)
with db(analyst) as c:
    org=company(c,analyst,tenant); c.execute('SELECT id FROM packs WHERE sha256=%s',(__import__('hashlib').sha256(source.read_bytes()).hexdigest(),)); row=c.fetchone()
    pid=row['id'] if row else pack_stage(c,tenant,analyst,source.read_bytes(),'NOVA test inputs',org['base_currency'])['id']
with db(cfo,'Synthetic acceptance test') as c:
    c.execute('SELECT status FROM packs WHERE company_id=%s AND id=%s',(tenant,pid)); status=c.fetchone()['status']
    if status=='draft': pack_review(c,tenant,pid,cfo,'approved','Synthetic acceptance test')
with db(analyst) as c:
    org=company(c,analyst,tenant); result=get_analysis(c,tenant,org,dict(pack=pid,start='2026-01',end='2026-03',filters={},horizon=3))
    (output/'computed-before-control.json').write_text(json.dumps(result,indent=2,ensure_ascii=False,default=str))
    for kind in ('budget','forecast','cash','executive','scenarios','ar','ap'):
        for fmt in ('pdf','xlsx','csv'):
            payload,_=export(kind,result,fmt,'ar',{})
            (output/f'{kind}-ar.{fmt}').write_bytes(payload)
