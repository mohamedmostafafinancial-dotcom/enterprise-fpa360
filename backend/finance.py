from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from collections import defaultdict
from datetime import date,timedelta
from calendar import monthrange
import re

D=Decimal
Z=D(0)
CENTS=D('.01')
MODEL='fpa-1.0'
COSTS={'cogs','opex','payroll','depreciation','amortization','interest','tax','capex'}
FLOWS={'revenue','cogs','opex','payroll','depreciation','amortization','interest','tax','capex','credit_sales','credit_purchases','operating_cash','investing_cash','financing_cash'}

def decimal(v):
    try:
        if isinstance(v,bool): raise ValueError()
        n=D(str(v))
        if not n.is_finite() or abs(n)>=D('1000000000000000'): raise ValueError()
        return n
    except (ValueError,InvalidOperation): raise ValueError('Invalid financial number') from None

def money(v):
    return decimal(v).quantize(CENTS, rounding=ROUND_HALF_UP)

def month(s):
    if isinstance(s,date): s=s.isoformat()[:7]
    if not isinstance(s,str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}',s): raise ValueError('Use YYYY-MM for period')
    date.fromisoformat(s+'-01')
    return s

def plus_month(m,n):
    d=date.fromisoformat(month(m)+'-01'); a=d.year*12+d.month-1+n
    return f'{a//12:04d}-{a%12+1:02d}'

def rate(v,b,scale=100):
    return None if v is None or b is None or b<=0 else money(v*scale/b)

def income(rows):
    sums=defaultdict(D)
    for r in rows: sums[r['category']]+=decimal(r['amount'])
    if not any(key in sums for key in ('revenue','cogs','opex','payroll')): return {k:None for k in ('revenue','cogs','gross_profit','gross_margin','opex','ebitda','ebitda_margin','operating_profit','net_profit','net_margin','capex')}
    rev=sums['revenue']; gp=rev-sums['cogs']; opex=sums['opex']+sums['payroll']; ebitda=gp-opex
    # Missing D&A or below-the-line inputs cannot be silently assumed to be zero.
    op=ebitda-sums['depreciation']-sums['amortization'] if {'depreciation','amortization'}<=sums.keys() else None
    net=op-sums['interest']-sums['tax'] if op is not None and {'interest','tax'}<=sums.keys() else None
    return dict(revenue=rev,cogs=sums['cogs'],gross_profit=gp,gross_margin=rate(gp,rev),opex=opex,ebitda=ebitda,ebitda_margin=rate(ebitda,rev),operating_profit=op,net_profit=net,net_margin=rate(net,rev),capex=sums.get('capex'))

def variance(a,b,cost=False,limit=5000,pct_limit=10):
    if a is None or b is None: return dict(delta=None,percent=None,classification='unavailable',material=False)
    delta=a-b; pct=rate(delta,abs(b)); positive=-delta if cost else delta
    return dict(delta=delta,percent=pct,classification='favorable' if positive>0 else 'unfavorable' if positive<0 else 'neutral',material=delta!=0 and (abs(delta)>=decimal(limit) or (pct is not None and abs(pct)>=decimal(pct_limit))))

def totals(rows,key):
    result=defaultdict(D)
    for r in rows: result[r[key]]+=decimal(r['amount'])
    return dict(result)

def budget_control(approved,actual,open_commitments):
    return {'approved':approved,'actual':actual,'open_commitments':open_commitments,'remaining':approved-actual,'available':approved-actual-open_commitments,'utilization':rate(actual,approved)}

def aging(rows,asof):
    result=[]
    for row in rows:
        if date.fromisoformat(row['issue_date'])>asof: continue
        days=(asof-date.fromisoformat(row['due_date'])).days
        name='current' if days<=0 else '1-30' if days<=30 else '31-60' if days<=60 else '61-90' if days<=90 else '90+'
        result.append(dict(row,days_overdue=days,bucket=name))
    return result

def working_capital(opening,closing,flows,days):
    def average(k): return (opening[k]+closing[k])/2 if k in opening and k in closing else None
    dso=rate(average('receivables'),flows.get('credit_sales'),days)
    dpo=rate(average('payables'),flows.get('credit_purchases'),days)
    dio=rate(average('inventory'),flows.get('cogs'),days)
    assets=('cash','receivables','inventory','other_current_assets'); liabilities=('payables','other_current_liabilities')
    nwc=sum(closing[k] for k in assets)-sum(closing[k] for k in liabilities) if set(assets+liabilities)<=closing.keys() else None
    return dict(dso=dso,dpo=dpo,dio=dio,ccc=None if None in (dso,dpo,dio) else dso+dio-dpo,nwc=nwc)

def direct_cash(rows,minimum):
    result=[]; last=None; previous=None
    for row in sorted(rows,key=lambda r:r['period']):
        opening=decimal(row['opening_cash']); net=decimal(row['collections'])-decimal(row['supplier_payments'])-decimal(row['payroll'])-decimal(row['capex'])+decimal(row['other_cash_flow']); ending=opening+net
        gap=opening-last if last is not None and plus_month(previous,1)==row['period'] else None
        result.append(dict(row,net=net,closing=ending,rollforward_gap=gap,funding_gap=max(Z,decimal(minimum)-ending)))
        last=ending; previous=row['period']
    return result

def weekly_cash(opening,movements,start,minimum,weeks=13):
    result=[]; ending=opening
    for i in range(weeks):
        begin=start+timedelta(days=i*7); end=begin+timedelta(days=6)
        selected=[r for r in movements if begin<=date.fromisoformat(str(r['movement_date']))<=end]
        inflows=sum((decimal(x['amount']) for x in selected if decimal(x['amount'])>0),Z)
        outflows=-sum((decimal(x['amount']) for x in selected if decimal(x['amount'])<0),Z)
        new=ending+inflows-outflows if ending is not None else None
        result.append(dict(period=begin.isoformat(),end=end.isoformat(),opening=ending,inflows=inflows,outflows=outflows,closing=new,funding_gap=None if new is None else max(Z,decimal(minimum)-new))); ending=new
    return result

def indirect_cash(net_profit,da,delta_receivables,delta_inventory,delta_payables,other_adjustments):
    if None in (net_profit,da,delta_receivables,delta_inventory,delta_payables,other_adjustments): return None
    return net_profit+da-delta_receivables-delta_inventory+delta_payables+other_adjustments

def profitability(products):
    out=[]
    for r in products:
        units=decimal(r['units']); price=decimal(r['price']); cost=decimal(r['cost']); rev=money(units*price); cogs=money(units*cost)
        out.append(dict(r,revenue=rev,cost_total=cogs,contribution=rev-cogs,margin=rate(rev-cogs,rev)))
    return sorted(out,key=lambda r:r['contribution'],reverse=True)

def allocate(amount,drivers):
    total=sum(drivers.values(),Z)
    if total<=0 or any(w<0 for w in drivers.values()): raise ValueError('Cost driver weights must be nonnegative and total above zero')
    exact={k:money(amount*v/total) for k,v in drivers.items()}; largest=sorted(drivers,key=lambda k:(-drivers[k],k))[0]
    exact[largest]+=money(amount)-sum(exact.values(),Z)
    return exact

def break_even(fixed,price,variable):
    if price<=variable: return None
    return (fixed/(price-variable)).to_integral_value(rounding='ROUND_CEILING')

def scenarios(actual,specs,days=90):
    totals=income(actual)
    if totals['revenue'] is None: return []
    out=[]
    for spec in specs:
        sales=money(totals['revenue']*(1+decimal(spec['sales']))); cogs=money(totals['cogs']*(1+decimal(spec['cogs']))); opex=money(totals['opex']*(1+decimal(spec['opex']))); gross=sales-cogs; ebitda=gross-opex
        interest=decimal(spec.get('interest_delta',0)); capex=decimal(spec.get('capex_delta',0)); net=None if totals['net_profit'] is None else totals['net_profit']+ebitda-totals['ebitda']-interest; delay=decimal(spec['collection_delay']); impact=money(sales*delay/days); cash_impact=-impact-interest-capex
        out.append(dict(spec,revenue=sales,cogs_total=cogs,opex_total=opex,gross_profit=gross,ebitda=ebitda,net_profit=net,incremental_receivables=impact,cash_impact=cash_impact,funding_impact=max(Z,-cash_impact)))
    return out

def forecast(actual,drivers,horizon):
    if horizon not in (1,3,12,18,24): raise ValueError('Use a supported horizon')
    if not actual: return []
    last=max(r['period'] for r in actual); base=[r for r in actual if r['period']==last]; out=[]
    for n in range(1,horizon+1):
        rev=sum((decimal(r['amount'])*(1+decimal(drivers.get('service_growth',0) if 'service' in r.get('label','').lower() else drivers.get('sales_growth',0)))**n for r in base if r['category']=='revenue'),Z)
        product=sum((decimal(r['amount'])*(1+decimal(drivers.get('sales_growth',0)))**n for r in base if r['category']=='revenue' and 'service' not in r.get('label','').lower()),Z)
        for r in base:
            value=decimal(r['amount']); cat=r['category']; label=r.get('label','').lower()
            if cat not in FLOWS: continue
            if cat=='revenue': value*=(1+decimal(drivers.get('service_growth',0) if 'service' in label else drivers.get('sales_growth',0)))**n
            elif cat=='cogs' and 'cogs_ratio' in drivers:
                cogs_total=sum((decimal(x['amount']) for x in base if x['category']=='cogs'),Z)
                value=product*decimal(drivers['cogs_ratio'])*value/cogs_total if cogs_total else Z
            elif cat=='payroll' or 'salar' in label: value*=(1+decimal(drivers.get('payroll_growth',0)))**n
            elif 'rent' in label and 'rent' in drivers: value=decimal(drivers['rent'])
            elif 'marketing' in label and 'marketing' in drivers: value=product*decimal(drivers['marketing'])
            elif 'transport' in label and 'transport' in drivers: value=product*decimal(drivers['transport'])
            elif cat in COSTS: value*=(1+decimal(drivers.get('cost_inflation',0)))**n
            out.append(dict(r,period=plus_month(last,n),amount=money(value)))
        if 'collection_days' in drivers: out.append(dict(period=plus_month(last,n),account='DRIVER-AR',label='Projected receivables (sales proxy)',category='receivables',department='',project='',amount=money(rev*decimal(drivers['collection_days'])/30)))
        if 'payment_days' in drivers and 'cogs_ratio' in drivers: out.append(dict(period=plus_month(last,n),account='DRIVER-AP',label='Projected payables (COGS proxy)',category='payables',department='',project='',amount=money(product*decimal(drivers['cogs_ratio'])*decimal(drivers['payment_days'])/30)))
    return out
