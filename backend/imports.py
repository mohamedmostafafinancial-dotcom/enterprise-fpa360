import csv,io,re,zipfile
from datetime import date,datetime
from openpyxl import load_workbook
from .finance import decimal,month,Z

MAX_BYTES=4_000_000
MAX_ROWS=15000
PACK={
 'Company Profile':('Field','Value'), 'Departments':('Department ID','Department','Cost Center'),
 'Chart of Accounts':('Code','Account','Category','Statement'), 'Actuals':('Period','Department','Account Code','Account','Actual SAR'),
 'Budget':('Period','Department','Account Code','Account','Budget SAR'), 'Forecast Drivers':('Driver','Value','Notes'),
 'AR Aging':('Customer','Invoice Date','Due Date','Outstanding SAR'), 'AP Aging':('Supplier','Invoice Date','Due Date','Outstanding SAR'),
 'Cash Forecast Inputs':('Period','Opening Cash','Collections','Supplier Payments','Payroll','CAPEX','Other Cash Flow'),
 'Scenario Assumptions':('Scenario','Sales Change %','COGS Change %','OPEX Change %','Collection Delay Days'),
 'Product Profitability':('Product','Units Sold','Selling Price SAR','Unit Cost SAR')}
DRIVERS={'product sales monthly growth':'sales_growth','service revenue monthly growth':'service_growth','cogs % of product sales':'cogs_ratio','monthly payroll growth':'payroll_growth','monthly rent and utilities':'rent','marketing % of product sales':'marketing','transportation % of product sales':'transport','average collection period':'collection_days','supplier payment period':'payment_days'}
CATEGORIES={'revenue':'revenue','cost of sales':'cogs','operating expense':'opex','payroll':'payroll','depreciation':'depreciation','amortization':'amortization','interest':'interest','tax':'tax','cash':'cash','accounts receivable':'receivables','accounts payable':'payables','inventory':'inventory','credit purchases':'credit_purchases','credit sales':'credit_sales','other current assets':'other_current_assets','other current liabilities':'other_current_liabilities','capex':'capex'}

def text(x):
    v=str(x).strip() if x is not None else ''
    if not v or len(v)>200: raise ValueError('Missing or excessively long text')
    return v

def period(x):
    if isinstance(x,date): return month(x)
    return month(text(x))

def iso(x):
    if isinstance(x,datetime): x=x.date()
    if isinstance(x,date): return x.isoformat()
    return date.fromisoformat(text(x)).isoformat()

def plain(w):
    return str(w) if isinstance(w,(date,datetime)) else w

def xlsx(blob):
    if len(blob)>MAX_BYTES: raise ValueError('Maximum upload is 4 MB')
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            entries=archive.infolist()
            if len(entries)>500 or sum(x.file_size for x in entries)>35_000_000 or any(x.flag_bits&1 for x in entries): raise ValueError('Workbook exceeds expansion limits or is encrypted')
        return load_workbook(io.BytesIO(blob),read_only=True,data_only=False,keep_links=False)
    except ValueError: raise
    except Exception: raise ValueError('Unsupported or damaged workbook') from None

def values(sheet):
    if (sheet.max_row or 0)>MAX_ROWS+1 or (sheet.max_column or 0)>100: raise ValueError('Sheet exceeds size limits')
    for i, row in enumerate(sheet.iter_rows(),1):
        if i>MAX_ROWS+1 or len(row)>100: raise ValueError('Sheet exceeds size limits')
        if any(cell.data_type=='f' for cell in row): raise ValueError(f'Formula in {sheet.title}, row {i}; export values first')
        yield [c.value for c in row]

def read_pack(blob):
    wb=xlsx(blob)
    def read(title,fn):
        if title not in wb.sheetnames: raise ValueError('Missing sheet: '+title)
        rows=iter(values(wb[title])); keys=PACK[title]; header=next(rows,[])
        if any(header.count(x)!=1 for x in keys): raise ValueError('Invalid column headers: '+title)
        indexes=[header.index(x) for x in keys]; out=[]
        for i,r in enumerate(rows,2):
            if not any(x is not None for x in r): continue
            try: out.append(fn(*[r[j] for j in indexes])|{'source_sheet':title,'row_no':i})
            except (ValueError,KeyError,IndexError) as e: raise ValueError(f'{title} row {i}: {e}') from None
        return out
    def num(v):
        n=decimal(v)
        if n.as_tuple().exponent < -6: raise ValueError('More than 6 decimal places')
        return str(n)
    def nonnegative(v):
        n=num(v)
        if decimal(n)<0: raise ValueError('Negative amount is not allowed')
        return n
    def unique(rows,keys,table):
        seen=set()
        for r in rows:
            k=tuple(r[x] for x in keys)
            if k in seen: raise ValueError('Duplicate in '+table+' on row '+str(r['row_no']))
            seen.add(k)
    try:
        company={r['field']:r['value'] for r in read('Company Profile',lambda k,v:dict(field=text(k),value=plain(v)))}
        if company.get('Currency')!='SAR': raise ValueError('This workbook schema is SAR-only')
        minimum=nonnegative(company['Minimum Cash Policy']); text(company['Company'])
        departments=read('Departments',lambda c,n,cc:dict(code=text(c),name=text(n),cost_center=text(cc)))
        unique(departments,('name',),'Departments'); unique(departments,('code',),'Departments')
        accounts=read('Chart of Accounts',lambda c,n,t,s:dict(account=text(c),label=text(n),category=CATEGORIES[text(t).lower()],statement=text(s)))
        unique(accounts,('account',),'Chart of Accounts'); mapped={r['account']:r for r in accounts}; dept={r['name']:r for r in departments}
        def fin(p,d,c,n,a):
            code=text(c); dp=text(d); acct=mapped[code]; center=dept[dp]['cost_center']
            return dict(period=period(p),department=dp,project='',account=code,label=acct['label'],source_account=text(n),category=acct['category'],amount=num(a),cost_center=center)
        actual=read('Actuals',fin); budget=read('Budget',fin)
        for title,rows in [('Actuals',actual),('Budget',budget)]:
            if not rows: raise ValueError('No rows in '+title)
            unique(rows,('period','department','account'),title)
        drivers_rows=read('Forecast Drivers',lambda d,v,n:dict(key=DRIVERS[text(d).lower()],value=num(v),note=text(n)))
        unique(drivers_rows,('key',),'Forecast Drivers'); drivers={r['key']:r['value'] for r in drivers_rows}
        def item(p,issued,due,amt):
            a,b=iso(issued),iso(due)
            if b<a: raise ValueError('Due date precedes issue date')
            return dict(party=text(p),issue_date=a,due_date=b,outstanding=nonnegative(amt))
        ar=read('AR Aging',item); ap=read('AP Aging',item)
        cash=read('Cash Forecast Inputs',lambda p,o,c,s,py,cap,oth:dict(period=period(p),opening_cash=num(o),collections=nonnegative(c),supplier_payments=nonnegative(s),payroll=nonnegative(py),capex=nonnegative(cap),other_cash_flow=num(oth)))
        specs=read('Scenario Assumptions',lambda n,s,c,o,d:dict(name=text(n),sales=num(s),cogs=num(c),opex=num(o),collection_delay=num(d)))
        products=read('Product Profitability',lambda n,u,p,c:dict(product=text(n),units=nonnegative(u),price=nonnegative(p),cost=nonnegative(c)))
        for n,r,keys in [('cash',cash,('period',)),('scenarios',specs,('name',)),('products',products,('product',))]: unique(r,keys,n)
        return dict(company=company['Company'],currency='SAR',minimum_cash=minimum,departments=departments,accounts=accounts,actual=actual,budget=budget,drivers=drivers,driver_sources=drivers_rows,ar=ar,ap=ap,cash=cash,scenarios=specs,products=products)
    finally: wb.close()

def general_import(blob,filename,mapping,accounts,allowed,currency,kind):
    if len(blob)>MAX_BYTES: raise ValueError('Maximum upload is 4 MB')
    workbook=None
    try:
        if filename.lower().endswith('.xlsx'):
            workbook=xlsx(blob); rows=iter(values(workbook.worksheets[0]))
        elif filename.lower().endswith('.csv'):
            rows=iter(csv.reader(io.StringIO(blob.decode('utf-8-sig'),newline=''),strict=True))
        else: raise ValueError('Use CSV or XLSX')
        fields=('period','account','amount','currency','reference','entity','branch','department','project','cost_center','profit_center','product','customer','service')
        header=[str(c).strip() for c in next(rows,[])]; result=[]; refs=set(); balance={}
        for f in fields[:5]:
            if header.count(mapping.get(f,f))!=1: raise ValueError('Missing or duplicate column: '+f)
        for i,r in enumerate(rows,2):
            if i>MAX_ROWS+1: raise ValueError('Too many rows')
            if all(x in ('',None) for x in r): continue
            try:
                if len(r)!=len(header): raise ValueError('Cell count differs from header')
                raw={k:plain(v) for k,v in zip(header,r)}
                pick=lambda f:raw.get(mapping.get(f,f))
                p=period(pick('period')); a=text(pick('account')); amt=decimal(pick('amount')); curr=text(pick('currency')); rf=text(pick('reference'))
                if amt.as_tuple().exponent < -4: raise ValueError('Maximum 4 decimal places')
                if p not in allowed: raise ValueError('Unknown or locked period')
                if a not in accounts: raise ValueError('Unmapped account '+a)
                if curr!=currency: raise ValueError('Currency differs from company base; convert under an approved FX policy first')
                dims={f:text(pick(f)) if pick(f) not in ('',None) else '' for f in fields[5:]}
                key=(p,a,rf,tuple(dims.values()))
                if key in refs: raise ValueError('Duplicate line reference')
                refs.add(key); balance[(p,dims['entity'])]=balance.get((p,dims['entity']),Z)+amt
                result.append(dict(row_no=i,period=p,account=a,amount=str(amt*accounts[a]),currency=curr,reference=rf,raw=raw,**dims))
            except (ValueError,KeyError) as e: raise ValueError(f'Row {i}: {e}') from None
        if not result: raise ValueError('No data rows')
        if kind in ('trial_balance','general_ledger') and any(v!=0 for v in balance.values()): raise ValueError('Signed debit and credit amounts do not balance by entity and period')
        return result
    except (csv.Error,UnicodeDecodeError): raise ValueError('Malformed UTF-8 CSV') from None
    finally:
        if workbook: workbook.close()
