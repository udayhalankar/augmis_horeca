"""CSV and SpreadsheetML exports of the exact report dataset."""
import csv,io,re,zipfile
from datetime import date,datetime
from decimal import Decimal
from xml.sax.saxutils import escape
from app.core.security import fail

MAX_EXCEL_ROWS=1048575  # Worksheet rows less the column heading.
MIME_XLSX='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
NS='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PACKAGE='http://schemas.openxmlformats.org/package/2006/relationships'

def text_value(value):
    if value is None:return ''
    if isinstance(value,bool):return 'Yes' if value else 'No'
    if isinstance(value,(datetime,date)):return value.isoformat()
    return str(value)

def safe_csv(value):
    text=text_value(value)
    if isinstance(value,str) and (text.lstrip().startswith(('=','+','-','@')) or text.startswith(('\t','\r','\n'))):return "'"+text
    return text

def csv_bytes(definition,rows):
    stream=io.StringIO(newline='');writer=csv.writer(stream)
    writer.writerow([col.label for col in definition.columns])
    for row in rows:writer.writerow([safe_csv(row.get(col.key)) for col in definition.columns])
    return stream.getvalue().encode('utf-8-sig')

def column_name(index):
    result=''
    while index:
        index,mod=divmod(index-1,26);result=chr(65+mod)+result
    return result

def cell(value,reference,header=False):
    if isinstance(value,(int,float,Decimal)) and not isinstance(value,bool):
        # Excel stores only 15 significant digits; preserve larger exact values as text.
        number=Decimal(str(value))
        if number.is_finite() and len(number.as_tuple().digits)<=15:return f'<c r="{reference}"><v>{number}</v></c>'
    text=text_value(value)
    if len(text)>32767:fail(422,'excel_cell_limit','An exported field exceeds the Excel cell limit. Use CSV for this report.')
    text=re.sub('[\x00-\x08\x0b\x0c\x0e-\x1f]','',text)
    # Inline string cells are never formulas or external links.
    return f'<c r="{reference}" t="inlineStr"'+(' s="1"' if header else '')+f'><is><t xml:space="preserve">{escape(text)}</t></is></c>'

def worksheet(rows,autofilter=False):
    body=[];width=0
    for index,values in enumerate(rows,1):
        width=max(width,len(values))
        body.append(f'<row r="{index}">'+''.join(cell(value,column_name(i)+str(index),index==1) for i,value in enumerate(values,1))+'</row>')
    last=column_name(width)+str(max(1,len(rows)))
    return f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="{NS}"><dimension ref="A1:{last}"/><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><sheetFormatPr defaultRowHeight="15"/><cols><col min="1" max="{max(1,width)}" width="24" customWidth="1"/></cols><sheetData>'+''.join(body)+f'</sheetData>'+ (f'<autoFilter ref="A1:{last}"/>' if autofilter else '')+'</worksheet>'

def xlsx_bytes(definition,rows,metadata):
    if len(rows)>MAX_EXCEL_ROWS:fail(422,'excel_row_limit','This result exceeds the Excel worksheet limit. Export CSV for the full report.')
    output=io.BytesIO()
    data=[[col.label for col in definition.columns]]+[[row.get(col.key) for col in definition.columns] for row in rows]
    details=[['Report details','Value'],['Report',definition.title],['Company',metadata.get('company_name','')],['Date selection','All history' if metadata.get('all_history') else 'Selected period'],['Basis',definition.basis],['Generated at',metadata['generated_at']],['Company timezone',metadata['timezone']],['Period start',metadata['starts_on']],['Period end / balance as of',metadata['ends_on']],['Rows',len(rows)]]
    details += [[name.title()+' filter',value] for name,value in metadata.get('filter_labels',{}).items()]
    details += [[r['label']+(' · '+r['partition'] if r['partition'] else ''),r['value']] for r in metadata['totals']]
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as book:
        book.writestr('[Content_Types].xml','<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>')
        book.writestr('_rels/.rels',f'<Relationships xmlns="{PACKAGE}"><Relationship Id="rId1" Type="{REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        book.writestr('xl/workbook.xml',f'<workbook xmlns="{NS}" xmlns:r="{REL}"><sheets><sheet name="Report data" sheetId="1" r:id="rId1"/><sheet name="Report details" sheetId="2" r:id="rId2"/></sheets></workbook>')
        book.writestr('xl/_rels/workbook.xml.rels',f'<Relationships xmlns="{PACKAGE}"><Relationship Id="rId1" Type="{REL}/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="{REL}/worksheet" Target="worksheets/sheet2.xml"/><Relationship Id="rId3" Type="{REL}/styles" Target="styles.xml"/></Relationships>')
        book.writestr('xl/styles.xml',f'<styleSheet xmlns="{NS}"><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
        book.writestr('xl/worksheets/sheet1.xml',worksheet(data,True));book.writestr('xl/worksheets/sheet2.xml',worksheet(details))
    return output.getvalue()
