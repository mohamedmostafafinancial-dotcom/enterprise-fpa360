from datetime import date,timedelta
from collections import defaultdict
from .finance import *

DEFAULT_SCENARIOS=[dict(name=n,sales=s,cogs=c,opex=o,collection_delay=d) for n,s,c,o,d in [('Base Case',0,0,0,0),('Optimistic',.12,-.02,.02,-5),('Pessimistic',-.15,.05,.08,20),('Revenue Decline',-.10,0,0,0),('Cost Inflation',0,.10,.06,0),('Payroll Increase',0,0,.05,0),('Delayed Collections',0,0,0,30)]]

def analyze(data,start,end,filters=None,horizon=12):
    start,end=month(start),month(end)
    if end<start or end>plus_month(start,59): raise ValueError('Select up to 60 months in chronological order')
    filters=filters or {}; currency=data.get('currency','SAR'); policy=data.get('policy',{})
    scoped=lambda r: all(not val or r.get(k)==val for k,val in filters.items())
    restricted=any(filters.values())
    def pick(key,beg=start,fin=end): return [r for r in data.get(key,[]) if scoped(r) and beg<=r['period']<=fin]
    actual=pick('actual'); budget=pick('budget'); stored_forecast=pick('forecast')
    a,b,f=map(income,(actual,budget,stored_forecast)); a['ebitda_basis']='proxy' if a['ebitda'] is not None and not {'depreciation','amortization'}<={r['category'] for r in actual} else 'classified'; asof=date.fromisoformat(plus_month(end,1)+'-01')-timedelta(days=1)
    prior=income(pick('actual',plus_month(start,-12),plus_month(end,-12))); previous=income(pick('actual',plus_month(start,-1),plus_month(end,-1))) if start==end else None
    a['revenue_growth']=None if a['revenue'] is None or prior['revenue'] is None else rate(a['revenue']-prior['revenue'],prior['revenue'])
    metrics={k:variance(a[k],b[k],k in COSTS,policy.get('materiality_amount',5000),policy.get('materiality_percent',10)) for k in ('revenue','gross_profit','ebitda','opex','cogs','net_profit','capex')}
    forecast_compare={k:variance(a[k],f[k],k in COSTS) for k in metrics}
    plan_vs={k:dict(variance(a[k],prior[k],k in COSTS),previous_period=None if not previous else variance(a[k],previous[k],k in COSTS)) for k in metrics}
    a['forecast_accuracy']=None if a['revenue'] is None or f['revenue'] is None or a['revenue']<=0 else D(100)-rate(abs(a['revenue']-f['revenue']),a['revenue'])
    def snapshot(wanted): return totals([r for r in data.get('actual',[]) if scoped(r) and r['period']==wanted and r['category'] not in FLOWS],'category')
    ending=snapshot(end); opening=snapshot(plus_month(start,-1)); a['cash']=ending.get('cash')
    wc=working_capital(opening,ending,totals(actual,'category'),(asof-date.fromisoformat(start+'-01')).days+1)
    agings={k:aging(data.get(k,[]),asof) if not restricted else [] for k in ('ar','ap')}
    for k,label in [('ar','receivables'),('ap','payables')]: a[label]=ending.get(label)
    balances={k:sum((decimal(x['outstanding']) for x in rows),Z) if rows else None for k,rows in agings.items()}
    days_totals={k:{bucket:sum((decimal(x['outstanding']) for x in rows if x['bucket']==bucket),Z) for bucket in ['current','1-30','31-60','61-90','90+']} for k,rows in agings.items()}
    cash=direct_cash([r for r in data.get('cash',[]) if r['period']>end],data.get('minimum_cash',0)) if not restricted else []
    weekly=weekly_cash(a['cash'],data.get('cash_movements',[]),asof+timedelta(days=1),data.get('minimum_cash',0)) if not restricted and data.get('cash_movements') else []
    a['forecast_cash']=cash[-1]['closing'] if cash else weekly[-1]['closing'] if weekly else None
    wc_changes=[ending[k]-opening[k] if k in ending and k in opening else None for k in ('receivables','inventory','payables')]
    sums=totals(actual,'category'); da=sums['depreciation']+sums['amortization'] if {'depreciation','amortization'}<=sums.keys() else None
    indirect=indirect_cash(a['net_profit'],da,*wc_changes,decimal(policy['other_indirect_adjustments']) if 'other_indirect_adjustments' in policy else None)
    by_account={}; notes={r['account']:r for r in data.get('notes',[]) if r['period']==end}
    for source,rows in [('actual',actual),('budget',budget),('forecast',stored_forecast)]:
        for r in rows:
            row=by_account.setdefault(r['account'],{k:r.get(k) for k in ('account','label','category')}|{'actual':None,'budget':None,'forecast':None})
            row[source]=(row[source] or Z)+decimal(r['amount'])
    comparison=[]
    for code,row in sorted(by_account.items()):
        cost=row['category'] in COSTS
        comparison.append(dict(row,budget_variance=variance(row['actual'],row['budget'],cost,policy.get('materiality_amount',5000),policy.get('materiality_percent',10)),forecast_variance=variance(row['actual'],row['forecast'],cost),note=notes.get(code)))
    controls={}
    for source,rows in [('approved',budget),('actual',actual),('open_commitments',pick('commitments'))]:
        for r in rows:
            if r['category'] not in COSTS: continue
            key=(r['period'],r['account'],r['department'],r['project']); item=controls.setdefault(key,{'approved':Z,'actual':Z,'open_commitments':Z}); item[source]+=decimal(r['amount'])
    control_rows=[dict(period=k[0],account=k[1],department=k[2],project=k[3],**budget_control(**v)) for k,v in sorted(controls.items())]
    control_total=budget_control(*(sum((v[k] for v in controls.values()),Z) for k in ('approved','actual','open_commitments')))
    if not budget:
        for item in (*control_rows,control_total):
            item.update(approved=None,remaining=None,available=None,utilization=None)
    a['budget_utilization']=control_total['utilization']
    monthly=[]; p=start
    while p<=end:
        monthly.append(dict(period=p,actual=income([r for r in actual if r['period']==p]),budget=income([r for r in budget if r['period']==p]),forecast=income([r for r in stored_forecast if r['period']==p]))); p=plus_month(p,1)
    projections=forecast(actual,data.get('drivers',{}),horizon); rolling=[]
    for p in sorted({r['period'] for r in projections}):
        lines=[r for r in projections if r['period']==p]; aggregated=totals(lines,'category'); rolling.append(dict(period=p,**income(lines),receivables=aggregated.get('receivables'),payables=aggregated.get('payables')))
    org={}
    for key in ('department','project','branch','cost_center','profit_center','customer','product','service'):
        grouped=defaultdict(list)
        for r in actual:
            if r.get(key): grouped[r[key]].append(r)
        org[key]=[dict(dimension=k,**income(v)) for k,v in sorted(grouped.items())]
    scenarios_result=scenarios(actual,[*(data.get('scenarios') or DEFAULT_SCENARIOS),*data.get('saved_scenarios',[])],(asof-date.fromisoformat(start+'-01')).days+1)
    alerts=[]
    for item in cash or weekly:
        if item['funding_gap'] is not None and item['funding_gap']>0: alerts.append(dict(kind='cash_floor',period=item['period'],amount=item['funding_gap']))
        if item.get('rollforward_gap'): alerts.append(dict(kind='cash_rollforward',period=item['period'],amount=item['rollforward_gap']))
    for row in comparison:
        v=row['budget_variance']
        if v['material'] and v['classification']=='unfavorable': alerts.append(dict(kind='adverse_variance',account=row['account'],amount=v['delta']))
    for k,rows in agings.items():
        for row in rows:
            if row['days_overdue']>0: alerts.append(dict(kind='overdue_'+k,account=row['party'],amount=row['outstanding']))
    pp=profitability(data.get('products',[])) if not restricted else []
    return dict(model=MODEL,forecast_window='after selected actual period',period_start=start,period_end=end,currency=currency,actual=a,approved_budget=b,forecast=f,variance=metrics,forecast_variance=forecast_compare,period_variance=plan_vs,accounts=comparison,monthly=monthly,working_capital=wc,aging=agings,aging_totals=balances,aging_buckets=days_totals,cash=cash,weekly_cash=weekly,indirect_cash=indirect,scenarios=scenarios_result,products=pp,projections=rolling,projection_lines=projections,controls=control_rows,control_totals=control_total,source_rows=actual,organization=org,alerts=alerts,commentary=[dict(x,source='cash forecast' if x['kind'].startswith('cash') else 'aging schedule' if x['kind'].startswith('overdue') else 'actual versus approved budget') for x in alerts[:10]])
