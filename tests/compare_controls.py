"""Compare frozen output after the application has generated it. No control values are passed to the application."""
from openpyxl import load_workbook
from decimal import Decimal
from pathlib import Path
import sys,json

source=Path(sys.argv[1]); result=json.loads(Path(sys.argv[2]).read_text()); months=('January','February','March'); fields={'Revenue':'revenue','COGS':'cogs','Gross Profit':'gross_profit','Operating Expenses':'opex','EBITDA Proxy':'ebitda'}
computed={f'{name} {key}':item['actual'][field] for name,item in zip(months,result['monthly']) for key,field in fields.items()}
computed.update({'Total AR':result['aging_totals']['ar'],'Total AP':result['aging_totals']['ap'],'Minimum Cash Policy':result['minimum_cash']})
workbook=load_workbook(source,read_only=True,data_only=True)
controls=list(workbook['CONTROL TOTALS'].values)[1:]; workbook.close()
fail=0
print('Figure | Expected SAR | Calculated SAR | Result')
print('---|---:|---:|---')
for label,expected,note in controls:
    observed=computed.get(label); ok=observed is not None and Decimal(observed)==Decimal(str(expected)); fail+=not ok
    print(f'{label} | {expected:,} | {Decimal(observed):,} | {"PASS" if ok else "FAIL"}' if observed is not None else f'{label} | {expected:,} | unavailable | FAIL')
print(f'\n{len(controls)-fail}/{len(controls)} agreed.')
raise SystemExit(bool(fail))
