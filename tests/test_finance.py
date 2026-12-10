import io,unittest
from datetime import date
from decimal import Decimal as D
from openpyxl import Workbook
from backend.finance import *
from backend.imports import general_import,read_pack
from backend.analytics import analyze
from backend.reports import report_table,safe

A=lambda category,amount,**kw:dict(category=category,amount=amount,**kw)
class Finance(unittest.TestCase):
 def test_income_known(self):
  out=income([A('revenue',300),A('cogs',120),A('opex',40),A('payroll',20),A('depreciation',10),A('amortization',5),A('interest',7),A('tax',8)])
  self.assertEqual((out['gross_profit'],out['gross_margin'],out['ebitda'],out['operating_profit'],out['net_profit']),(180,60,120,105,90))
 def test_incomplete_below_line(self): self.assertIsNone(income([A('revenue',100)])['net_profit'])
 def test_missing_actuals(self): self.assertIsNone(income([])['revenue'])
 def test_negative_or_zero_ratio(self): self.assertEqual([rate(D(3),D(0)),rate(D(3),D(-1))],[None,None])
 def test_signs(self): self.assertEqual(variance(D(120),D(100),True)['classification'],'unfavorable')
 def test_positive_revenue(self): self.assertEqual(variance(D(120),D(100))['classification'],'favorable')
 def test_material_percent(self): self.assertTrue(variance(D(75),D(100),limit=100)['material'])
 def test_material_zero(self): self.assertFalse(variance(D(10),D(10),limit=0)['material'])
 def test_zero_baseline(self): self.assertIsNone(variance(D(5),D(0))['percent'])
 def test_budget(self): self.assertEqual(budget_control(D(100),D(48),D(12))['available'],40)
 def test_budget_utilization(self): self.assertEqual(budget_control(D(100),D(48),D(12))['utilization'],48)
 def test_working_capital(self):
  opening=dict(receivables=D(10),payables=D(25),inventory=D(10)); closing=dict(cash=D(50),receivables=D(20),payables=D(35),inventory=D(30),other_current_assets=D(2),other_current_liabilities=D(4)); flows=dict(credit_sales=D(60),credit_purchases=D(60),cogs=D(80)); r=working_capital(opening,closing,flows,30)
  self.assertEqual(tuple(r.values()),(D('7.50'),D('15.00'),D('7.50'),D('0.00'),D(63)))
 def test_aging_overdue_boundary(self):
  rows=[dict(issue_date='2026-01-01',due_date='2026-01-31'),dict(issue_date='2027-01-01',due_date='2027-01-31')]; self.assertEqual([r['bucket'] for r in aging(rows,date(2026,3,3))],['31-60'])
 def test_indirect(self): self.assertEqual(indirect_cash(100,20,10,5,15,0),120)
 def test_indirect_missing(self): self.assertIsNone(indirect_cash(100,20,10,None,15,0))
 def test_direct(self):
  common=dict(collections=30,supplier_payments=20,payroll=50,capex=5,other_cash_flow=-5); r=direct_cash([dict(period='2026-01',opening_cash=100,**common),dict(period='2026-02',opening_cash=40,**common)],65)
  self.assertEqual([r[0]['closing'],r[0]['funding_gap'],r[1]['rollforward_gap']],[50,15,-10])
 def test_weekly(self):
  rows=weekly_cash(D(60),[dict(movement_date='2026-04-01',amount=-50)],date(2026,3,31),D(20)); self.assertEqual((len(rows),rows[0]['closing'],rows[1]['funding_gap']),(13,10,10))
 def test_profits(self): self.assertEqual(profitability([dict(product='Q',units=3,cost=10,price=40)])[0]['contribution'],90)
 def test_allocate_preserves_total(self): self.assertEqual(sum(allocate(D('10'),{'a':D(1),'b':D(1),'c':D(1)}).values()),10)
 def test_bad_allocator(self):
  with self.assertRaises(ValueError): allocate(D(10),{'a':D(0)})
 def test_break_even(self): self.assertEqual(break_even(D(100),D(12),D(5)),15)
 def test_scenario_untouched(self):
  rows=[A('revenue',100),A('cogs',60),A('opex',5)]; spec=dict(name='test',sales='.1',cogs='.5',opex=0,collection_delay=9); r=scenarios(rows,[spec])[0]
  self.assertEqual((r['revenue'],r['ebitda'],r['cash_impact'],rows[0]['amount']),(110,15,-11,100))
 def test_forecast_known(self):
  rows=[A('revenue',100,period='2026-12',account='R',label='Product'),A('cogs',60,period='2026-12',account='C',label='Cost')]; r=forecast(rows,dict(sales_growth='.1',cogs_ratio='.5'),3)
  self.assertEqual((r[0]['period'],r[0]['amount'],r[1]['amount'],r[4]['amount']),('2027-01',110,55,D('133.1')))
 def test_invalid_horizon(self):
  with self.assertRaises(ValueError): forecast([],{},2)
 def test_bad_number(self):
  for val in [True,'NaN','inf','no']:
   with self.subTest(val=val),self.assertRaises(ValueError): decimal(val)
 def test_missing_filtered_source(self):
  r=analyze({'actual':[A('revenue',10,period='2026-01',account='R',department='B')]},'2026-01','2026-01',{'department':'A'},1); self.assertIsNone(r['actual']['revenue'])
 def test_snapshot_distinct_from_flows(self):
  rows=[A('cash',100,period='2026-01',account='A'),A('cash',20,period='2026-02',account='A')]; r=analyze({'actual':rows},'2026-01','2026-02',{},1); self.assertEqual(r['actual']['cash'],20)
 def test_formula_injection_guard(self): self.assertEqual(safe(' =SUM(A1)'),"' =SUM(A1)")

class Import(unittest.TestCase):
 def load(self,s,kind='trial_balance',mapping=None): return general_import(s.encode(),'test.csv',mapping or {},{'1000':1,'4000':-1},{'2026-12'},'SAR',kind)
 def test_signed_balance(self):
  r=self.load('period,account,amount,currency,reference\n2026-12,1000,120,SAR,A\n2026-12,4000,-120,SAR,B\n'); self.assertEqual(r[1]['amount'],'120'); self.assertEqual(r[1]['raw']['amount'],'-120')
 def test_unbalanced(self):
  with self.assertRaisesRegex(ValueError,'do not balance'): self.load('period,account,amount,currency,reference\n2026-12,1000,120,SAR,A\n')
 def test_unmapped(self):
  with self.assertRaisesRegex(ValueError,'Unmapped'): self.load('period,account,amount,currency,reference\n2026-12,5000,120,SAR,A\n')
 def test_currency(self):
  with self.assertRaisesRegex(ValueError,'Currency'): self.load('period,account,amount,currency,reference\n2026-12,1000,120,USD,A\n')
 def test_period(self):
  with self.assertRaisesRegex(ValueError,'locked'): self.load('period,account,amount,currency,reference\n2026-11,1000,120,SAR,A\n')
 def test_mapping(self): self.assertEqual(self.load('Month,account,amount,currency,reference\n2026-12,1000,120,SAR,A\n','balance_sheet',{'period':'Month'})[0]['period'],'2026-12')
 def test_duplicates(self):
  with self.assertRaisesRegex(ValueError,'Duplicate line'): self.load('period,account,amount,currency,reference\n2026-12,1000,120,SAR,A\n2026-12,1000,120,SAR,A\n')
 def test_workbook_no_formula(self):
  wb=Workbook(); ws=wb.active; ws.append(['period','account','amount','currency','reference']); ws.append(['2026-12','1000','=1+1','SAR','a']); buf=io.BytesIO(); wb.save(buf)
  with self.assertRaisesRegex(ValueError,'Formula'): general_import(buf.getvalue(),'sample.xlsx',{}, {'1000':1},{'2026-12'},'SAR','balance_sheet')
