#!/usr/bin/env python3
"""
CAIDTEAM - Mini servidor local
Ejecuta: python server.py
Luego abre: http://localhost:8080/adquisicion_datos.html
"""
from http.server import HTTPServer, SimpleHTTPRequestHandler
import json, os
from io import BytesIO
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from datetime import datetime

def make_border(color='DDDDDD', style='thin'):
    s = Side(border_style=style, color=color)
    return Border(left=s, right=s, top=s, bottom=s)

def generar_xlsx(datos):
    wb = Workbook()
    ws = wb.active
    ws.title = "Datos CAIDTEAM"

    C_BG_TITLE = '0D1117'; C_HDR_BG = '00416A'; C_HDR_FG = 'FFFFFF'
    C_ACCENT   = '00E5A0'; C_ROW_A  = 'F0F7FF'; C_ROW_B  = 'FFFFFF'
    C_LOW_BG   = 'D6F5EA'; C_LOW_FG  = '007A50'
    C_MID_BG   = 'FFF3CD'; C_MID_FG  = '7A5000'
    C_HIGH_BG  = 'FFE0E0'; C_HIGH_FG = '990000'

    ws.merge_cells('A1:F1')
    ws['A1'] = 'CAIDTEAM — Reporte de Adquisición de Datos'
    ws['A1'].font      = Font(name='Calibri', bold=True, size=15, color=C_HDR_FG)
    ws['A1'].fill      = PatternFill('solid', fgColor=C_BG_TITLE)
    ws['A1'].alignment = Alignment(horizontal='center', vertical='center')
    ws.row_dimensions[1].height = 32

    ws.merge_cells('A2:F2')
    ws['A2'] = 'Generado: ' + datetime.now().strftime('%d-%m-%Y  %H:%M:%S')
    ws['A2'].font      = Font(name='Calibri', italic=True, size=10, color='888888')
    ws['A2'].fill      = PatternFill('solid', fgColor='161B22')
    ws['A2'].alignment = Alignment(horizontal='center', vertical='center')
    ws.row_dimensions[2].height = 18

    n_low  = sum(1 for d in datos if d['estado']['cls']=='low')
    n_mid  = sum(1 for d in datos if d['estado']['cls']=='mid')
    n_high = sum(1 for d in datos if d['estado']['cls']=='high')
    stat_data = [
        ('A3','Total muestras','B3',len(datos),'2D333B','E6EDF3'),
        ('C3','Estado BAJO',   'D3',n_low,     C_LOW_BG, C_LOW_FG),
        ('E3','Estado MEDIO',  'F3',n_mid,     C_MID_BG, C_MID_FG),
    ]
    ws.row_dimensions[3].height = 22
    for lc,lt,vc,vv,bg,fg in stat_data:
        ws[lc]=lt; ws[lc].font=Font(name='Calibri',bold=True,size=9,color=fg)
        ws[lc].fill=PatternFill('solid',fgColor=bg)
        ws[lc].alignment=Alignment(horizontal='right',vertical='center')
        ws[vc]=vv; ws[vc].font=Font(name='Calibri',bold=True,size=12,color=fg)
        ws[vc].fill=PatternFill('solid',fgColor=bg)
        ws[vc].alignment=Alignment(horizontal='center',vertical='center')

    ws.row_dimensions[4].height = 22
    ws.merge_cells('A4:D4')
    ws['A4']=''; ws['E4']='Estado ALTO'
    ws['E4'].font=Font(name='Calibri',bold=True,size=9,color=C_HIGH_FG)
    ws['E4'].fill=PatternFill('solid',fgColor=C_HIGH_BG)
    ws['E4'].alignment=Alignment(horizontal='right',vertical='center')
    ws['F4']=n_high
    ws['F4'].font=Font(name='Calibri',bold=True,size=12,color=C_HIGH_FG)
    ws['F4'].fill=PatternFill('solid',fgColor=C_HIGH_BG)
    ws['F4'].alignment=Alignment(horizontal='center',vertical='center')

    ws.row_dimensions[5].height = 6

    hdr_border = Border(
        bottom=Side(border_style='medium', color=C_ACCENT),
        top=Side(border_style='thin',color='444444'),
        left=Side(border_style='thin',color='444444'),
        right=Side(border_style='thin',color='444444'),
    )
    for ci, hdr in enumerate(['N°','Hora','Voltaje (V)','Frecuencia (Hz)','Tipo de señal','Estado'],1):
        c = ws.cell(row=6, column=ci, value=hdr)
        c.font=Font(name='Calibri',bold=True,size=11,color=C_HDR_FG)
        c.fill=PatternFill('solid',fgColor=C_HDR_BG)
        c.alignment=Alignment(horizontal='center',vertical='center')
        c.border=hdr_border
    ws.row_dimensions[6].height = 24

    st = {'low':(C_LOW_BG,C_LOW_FG),'mid':(C_MID_BG,C_MID_FG),'high':(C_HIGH_BG,C_HIGH_FG)}
    for i,d in enumerate(datos):
        r=7+i; bg=C_ROW_A if i%2==0 else C_ROW_B
        fill=PatternFill('solid',fgColor=bg); ws.row_dimensions[r].height=18
        tb=make_border()
        def cell(col,val,**kw):
            c=ws.cell(row=r,column=col,value=val)
            c.fill=fill; c.alignment=Alignment(horizontal='center',vertical='center')
            c.border=tb
            for k,v in kw.items(): setattr(c,k,v)
            return c
        cell(1,d['n'],font=Font(name='Calibri',color='888888',size=10))
        cell(2,d['hora'],font=Font(name='Courier New',size=10,color='555555'))
        c=cell(3,round(d['voltaje'],2),font=Font(name='Calibri',bold=True,size=11))
        c.number_format='0.00'
        c=cell(4,round(d['frecuencia'],1),font=Font(name='Calibri',size=10))
        c.number_format='0.0'
        cell(5,d['tipo'],font=Font(name='Calibri',size=10))
        cls=d['estado']['cls']; s_bg,s_fg=st[cls]
        ec=ws.cell(row=r,column=6,value=d['estado']['label'])
        ec.font=Font(name='Calibri',bold=True,size=10,color=s_fg)
        ec.fill=PatternFill('solid',fgColor=s_bg)
        ec.alignment=Alignment(horizontal='center',vertical='center')
        ec.border=make_border(s_fg,'thin')

    for i,w in enumerate([6,17,13,16,18,12],1):
        ws.column_dimensions[get_column_letter(i)].width=w
    ws.freeze_panes='A7'

    # ── HOJA 2: CLIMA ─────────────────────────────────────────
    weather_data = leer_weather_historial()
    if weather_data:
        ws2 = wb.create_sheet(title="Clima Ambiental")

        # Título
        ws2.merge_cells('A1:G1')
        ws2['A1'] = 'CAIDTEAM — Historial de Clima Ambiental (OpenWeatherMap)'
        ws2['A1'].font      = Font(name='Calibri', bold=True, size=13, color='FFFFFF')
        ws2['A1'].fill      = PatternFill('solid', fgColor='00416A')
        ws2['A1'].alignment = Alignment(horizontal='center', vertical='center')
        ws2.row_dimensions[1].height = 28

        # Subtítulo con ciudad
        ciudad = weather_data[-1].get('ciudad', 'N/A')
        ws2.merge_cells('A2:G2')
        ws2['A2'] = f'Ciudad: {ciudad}  |  Registros: {len(weather_data)}  |  Fuente: api.openweathermap.org'
        ws2['A2'].font      = Font(name='Calibri', italic=True, size=10, color='888888')
        ws2['A2'].fill      = PatternFill('solid', fgColor='161B22')
        ws2['A2'].alignment = Alignment(horizontal='center', vertical='center')
        ws2.row_dimensions[2].height = 16

        ws2.row_dimensions[3].height = 6

        # Headers
        w_hdrs = ['Fecha','Hora','Temperatura (°C)','Sensación (°C)','Humedad (%)','Viento (km/h)','Descripción']
        w_widths = [14, 10, 18, 16, 14, 16, 22]
        hdr_border2 = Border(
            bottom=Side(border_style='medium', color='00AAFF'),
            top=Side(border_style='thin', color='444444'),
            left=Side(border_style='thin', color='444444'),
            right=Side(border_style='thin', color='444444'),
        )
        for ci, hdr in enumerate(w_hdrs, 1):
            c = ws2.cell(row=4, column=ci, value=hdr)
            c.font      = Font(name='Calibri', bold=True, size=11, color='FFFFFF')
            c.fill      = PatternFill('solid', fgColor='00416A')
            c.alignment = Alignment(horizontal='center', vertical='center')
            c.border    = hdr_border2
        ws2.row_dimensions[4].height = 22

        # Data rows
        for i, w in enumerate(weather_data):
            r   = 5 + i
            bg  = 'EEF6FF' if i % 2 == 0 else 'FFFFFF'
            fill= PatternFill('solid', fgColor=bg)
            tb  = make_border('CCCCCC')
            ws2.row_dimensions[r].height = 17

            vals = [
                w.get('fecha', ''),
                w.get('hora', ''),
                w.get('temperatura', ''),
                w.get('sensacion', ''),
                w.get('humedad', ''),
                w.get('viento_kmh', ''),
                w.get('descripcion', ''),
            ]
            for ci, val in enumerate(vals, 1):
                c = ws2.cell(row=r, column=ci, value=val)
                c.fill      = fill
                c.alignment = Alignment(horizontal='center', vertical='center')
                c.border    = tb
                c.font      = Font(name='Calibri', size=10)
                # Temperatura en azul
                if ci == 3:
                    c.font = Font(name='Calibri', size=10, bold=True, color='00416A')

        for i, w in enumerate(w_widths, 1):
            ws2.column_dimensions[get_column_letter(i)].width = w
        ws2.freeze_panes = 'A5'

    buf=BytesIO(); wb.save(buf); return buf.getvalue()

def leer_excel():
    path = "owon_ag051_queries.xlsx"
    if not os.path.exists(path):
        return []
    wb = load_workbook(path)
    ws = wb.active
    datos = []
    for i, row in enumerate(ws.iter_rows(min_row=2, values_only=True)):
        if not row or row[0] is None:
            continue
        frecuencia = row[6]
        voltaje = row[7]
        if frecuencia is None or voltaje is None:
            continue
        try:
            frecuencia = float(frecuencia)
            voltaje = float(voltaje)
        except:
            continue
        datos.append({
            "n": i + 1,
            "hora": str(row[0]),
            "voltaje": voltaje,
            "frecuencia": frecuencia,
            "tipo": str(row[12]) if row[12] else "UNKNOWN"
        })
    return datos

def leer_weather():
    """Lee el último registro de weather.json"""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'weather.json')
    try:
        with open(path, 'r', encoding='utf-8') as f:
            historial = json.load(f)
        if historial:
            return historial[-1]   # último registro
    except:
        pass
    return None

def leer_weather_historial():
    """Lee todo el historial de weather.json"""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'weather.json')
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except:
        return []

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=os.path.dirname(os.path.abspath(__file__)), **kwargs)

    def do_GET(self):
        if self.path == '/data':
            datos = leer_excel()
            self._json(datos)

        elif self.path == '/weather':
            # Clima actual (último registro)
            dato = leer_weather()
            self._json(dato if dato else {})

        elif self.path == '/weather/historial':
            # Historial completo de clima
            historial = leer_weather_historial()
            self._json(historial)

        else:
            super().do_GET()

    def do_POST(self):
        if self.path == '/export':
            length = int(self.headers['Content-Length'])
            body   = json.loads(self.rfile.read(length))
            xlsx   = generar_xlsx(body['datos'])
            fname  = f"CAIDTEAM_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.xlsx"
            self.send_response(200)
            self.send_header('Content-Type','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            self.send_header('Content-Disposition',f'attachment; filename="{fname}"')
            self.send_header('Content-Length', str(len(xlsx)))
            self.send_header('Access-Control-Allow-Origin','*')
            self.end_headers()
            self.wfile.write(xlsx)
        else:
            self.send_error(404)

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin','*')
        self.send_header('Access-Control-Allow-Methods','GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers','Content-Type')
        self.end_headers()

    def _json(self, data):
        body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        print(f"[CAIDTEAM] {self.address_string()} - {fmt%args}")

if __name__ == '__main__':
    port = 8080
    print(f"\n{'='*50}")
    print(f"  CAIDTEAM Server — http://localhost:{port}/adquisicion_datos.html")
    print(f"  Endpoints:")
    print(f"    GET /data             → datos del generador OWON")
    print(f"    GET /weather          → clima actual")
    print(f"    GET /weather/historial → historial de clima")
    print(f"    POST /export          → generar Excel")
    print(f"  Presiona Ctrl+C para detener")
    print(f"{'='*50}\n")
    HTTPServer(('', port), Handler).serve_forever()
