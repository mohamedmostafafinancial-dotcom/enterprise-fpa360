import csv,io
from datetime import datetime,timezone
from openpyxl import Workbook
from openpyxl.styles import Font,PatternFill

REPORTS=[('management','Monthly Management Report','تقرير الإدارة الشهري','monthly'),('annual','Annual Financial Performance','الأداء المالي السنوي','monthly'),('budget','Budget vs Actual','الموازنة مقابل الفعلي','accounts'),('forecast','Rolling Forecast','التوقعات المتجددة','projections'),('department','Department Performance','أداء الإدارات','organization.department'),('cost-center','Cost Center Report','تقرير مراكز التكلفة','organization.cost_center'),('project','Project Profitability','ربحية المشاريع','organization.project'),('revenue','Revenue Analysis','تحليل الإيرادات','monthly'),('opex','Operating Expenses','المصروفات التشغيلية','accounts'),('cash','Cash Flow Forecast','توقع التدفقات النقدية','cash'),('working-capital','Working Capital','رأس المال العامل','working_capital'),('ar','Receivables Aging','أعمار الذمم المدينة','aging.ar'),('ap','Payables Aging','أعمار الذمم الدائنة','aging.ap'),('capex','CAPEX Monitoring','متابعة النفقات الرأسمالية','accounts'),('risk','Financial Risk','المخاطر المالية','alerts'),('scenarios','Scenario Comparison','مقارنة السيناريوهات','scenarios'),('executive','Executive Financial Summary','الملخص المالي التنفيذي','actual')]
AR={'period':'الفترة','revenue':'الإيرادات','cogs':'تكلفة المبيعات','gross_profit':'مجمل الربح','gross_margin':'هامش مجمل الربح','opex':'المصروفات التشغيلية','ebitda':'الربح قبل الفوائد والضرائب والإهلاك والاستهلاك','ebitda_basis':'أساس حساب EBITDA','net_profit':'صافي الربح','operating_profit':'الربح التشغيلي','actual':'فعلي','budget':'موازنة','forecast':'توقع','amount':'المبلغ','account':'الحساب','label':'الوصف','department':'الإدارة','category':'التصنيف','closing':'الرصيد الختامي','opening_cash':'الرصيد الافتتاحي','funding_gap':'فجوة التمويل','name':'الاسم','outstanding':'المبلغ المستحق','days_overdue':'أيام التأخر','dso':'أيام التحصيل','dpo':'أيام السداد','dio':'أيام المخزون','nwc':'صافي رأس المال العامل','ccc':'دورة التحويل النقدي','party':'الطرف','due_date':'تاريخ الاستحقاق','capex':'النفقات الرأسمالية','kind':'النوع','delta':'الفرق','percent':'النسبة','classification':'التقييم','dimension':'البعد','source_sheet':'ورقة المصدر','collections':'التحصيلات','supplier_payments':'دفعات الموردين','payroll':'الرواتب','other_cash_flow':'تدفقات نقدية أخرى','net':'صافي التدفقات','rollforward_gap':'فرق الترحيل','opening':'الرصيد الافتتاحي','inflows':'التدفقات الداخلة','outflows':'التدفقات الخارجة','row_no':'صف المصدر'}

def report_table(report,data,lang):
    matched=next((r for r in REPORTS if r[0]==report),None)
    if not matched: raise ValueError('Unknown report')
    title=matched[2 if lang=='ar' else 1]; rows=data
    for key in matched[3].split('.'): rows=rows[key]
    if report=='cash' and not rows: rows=data['weekly_cash']
    if report in ('opex','capex'): rows=[r for r in rows if r['category'] in (('opex','payroll') if report=='opex' else ('capex',))]
    if report=='revenue': rows=[dict(period=r['period'],actual=r['actual']['revenue'],budget=r['budget']['revenue'],forecast=r['forecast']['revenue']) for r in rows]
    if isinstance(rows,dict): rows=[rows]
    def flatten(r):
        out={}
        for k,v in r.items():
            if k=='raw' or isinstance(v,list): continue
            if isinstance(v,dict): out.update({k+'.'+key:value for key,value in v.items() if not isinstance(value,(dict,list))})
            else: out[k]=v
        return out
    rows=[flatten(r) for r in rows]; keys=list(dict.fromkeys(k for r in rows for k in r)); labels=[' / '.join(AR.get(v,v) for v in k.split('.')) if lang=='ar' else k.replace('_',' ').title() for k in keys]
    return title,labels,[[r.get(k) for k in keys] for r in rows]

def safe(v):
    if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')): return "'"+v
    return v

def export(report,data,fmt,lang,filters):
    title,headers,rows=report_table(report,data,lang)
    ar=lang=='ar'
    meta=[(title,),('الفترة' if ar else 'Period',data['period_start'],data['period_end']),('العملة' if ar else 'Currency',data['currency']),('حالة البيانات' if ar else 'Data status',data['status']),('عوامل التصفية' if ar else 'Filters',', '.join(f'{k}={v}' for k,v in filters.items() if v) or '—'),('وقت الإنشاء' if ar else 'Generated at',datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')),('النموذج' if ar else 'Model',data['model'])]
    if fmt=='csv':
        dest=io.StringIO(newline=''); writer=csv.writer(dest); writer.writerows([[safe(x) for x in r] for r in [*meta,[],headers,*rows]]); return dest.getvalue().encode('utf-8-sig'),'text/csv; charset=utf-8'
    if fmt=='xlsx':
        wb=Workbook(); ws=wb.active; ws.title='Report'; ws.sheet_view.rightToLeft=ar
        for r in [*meta,[],headers,*rows]: ws.append([safe(v) for v in r])
        ws.freeze_panes='A10'
        for cell in ws[9]: cell.font=Font(color='FFFFFF',bold=True); cell.fill=PatternFill('solid',fgColor='153F39')
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width=min(42,max(16,max((len(str(c.value or '')) for c in col),default=0)+2))
        dest=io.BytesIO(); wb.save(dest); return dest.getvalue(),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    if fmt=='pdf':
        from fpdf import FPDF
        from pathlib import Path
        font=Path(__file__).resolve().parents[1]/'data'/'NotoSansArabic-Regular.ttf'
        pdf=FPDF('L',unit='mm',format='A4'); pdf.set_auto_page_break(True,12); pdf.add_page(); pdf.add_font('Arabic',fname=str(font)); pdf.add_font('Latin',fname=str(font.with_name('DejaVuSans.ttf'))); pdf.set_font('Arabic',size=10); pdf.set_fallback_fonts(['Latin']); pdf.set_text_shaping(True)
        def put(x,y,w,h,message,al='L',direction='ltr',fill=False):
            pdf.set_xy(x,y); pdf.set_text_shaping(True,direction=direction)
            pdf.cell(w,h,str(message),align=al,fill=fill)
        left,right=12,285; label_x=right-63 if ar else left; value_x=left if ar else left+66
        pdf.set_text_color(20,61,51); pdf.set_font_size(19)
        put(left,12,273,14,title,'R' if ar else 'L','rtl' if ar else 'ltr'); pdf.set_font_size(10)
        for index,line in enumerate(meta[1:]):
            y=31+index*7; put(label_x,y,62,6,line[0],'R' if ar else 'L','rtl' if ar else 'ltr')
            value='  /  '.join(map(str,line[1:])); put(value_x,y,206,6,value,'R' if ar else 'L')
        y=79
        if not rows: put(left,y,273,8,'لا توجد بيانات' if ar else 'No data','R' if ar else 'L','rtl' if ar else 'ltr')
        for i,row in enumerate(rows):
            shown=[(str(k),str(v)) for k,v in zip(headers,row) if v is not None]
            height=11+7*((len(shown)+1)//2)
            if y+height>190: pdf.add_page(); y=14
            pdf.set_fill_color(224,239,230); pdf.set_font_size(10)
            put(left,y,273,7,('البند' if ar else 'Row'),'R' if ar else 'L','rtl' if ar else 'ltr',True)
            put(right-25 if not ar else left,y,23,7,i+1,'R' if not ar else 'L')
            for j,(k,v) in enumerate(shown):
                x=(right-133 if ar else left) if j%2==0 else (left if ar else left+139); y2=y+8+7*(j//2)
                pdf.set_font_size(9)
                kl=k[:43]+'…' if len(k)>43 else k
                vv=v[:40]+'…' if len(v)>40 else v
                direction='rtl' if any('\u0600'<=ch<='\u06ff' for ch in vv) else 'ltr'
                if ar:
                    put(x+57,y2,76,6,kl,'R','rtl'); put(x,y2,56,6,vv,'R',direction)
                else:
                    put(x,y2,68,6,kl); put(x+69,y2,64,6,vv,'L',direction)
            y+=height
        return bytes(pdf.output()),'application/pdf'
    raise ValueError('Unsupported export format')
