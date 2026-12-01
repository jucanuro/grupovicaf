"""Vista previa en HTML de documentos de Office (Excel, Word, PowerPoint) para el correo.

No usa LibreOffice: lee el contenido con openpyxl (xlsx), xlrd (xls) y con la estructura
XML del archivo (docx, pptx, que son zips). Solo extrae texto y tablas; el formato fino
(imágenes, gráficos, colores de celda) no se reproduce. Todo el texto se escapa, así que
el HTML resultante no ejecuta nada: se sirve con CSP `default-src 'none'; sandbox`.

Límites para que un archivo grande no bloquee el servidor.
"""
import io
from datetime import date, datetime, time
import os
import re
import zipfile
import xml.etree.ElementTree as ET
from html import escape

MAX_FILAS = 600
MAX_COLUMNAS = 60
MAX_PARRAFOS = 2000
MAX_DIAPOSITIVAS = 60

EXTENSIONES = {'xlsx', 'xlsm', 'xls', 'docx', 'pptx'}

_NS_W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
_NS_A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'


def es_documento_previo(nombre):
    """¿Sabemos armar una vista previa de este archivo?"""
    extension = os.path.splitext(nombre or '')[1].lstrip('.').lower()
    return extension in EXTENSIONES


def _pagina(titulo, cuerpo):
    return (
        '<!doctype html><html lang="es"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<style>'
        'body{margin:0;padding:16px;font:14px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;color:#1f2937;background:#fff}'
        'h2{font-size:15px;margin:18px 0 8px;color:#374151}'
        'p{margin:0 0 8px;white-space:pre-wrap}'
        'table{border-collapse:collapse;margin:0 0 16px;font-size:13px}'
        'td{border:1px solid #d1d5db;padding:3px 6px;vertical-align:top;min-width:40px}'
        '.hoja{overflow:auto;margin:0 0 16px}table.xl{table-layout:fixed;font-family:Calibri,Arial,sans-serif;font-size:11px;color:#000}'
        'table.xl td{border:1px solid #e5e7eb;padding:1px 3px;line-height:1.25;background:#fff}'
        '.nota{color:#6b7280;font-size:12px;margin-bottom:12px}'
        'hr{border:0;border-top:1px dashed #d1d5db;margin:18px 0}'
        '</style></head><body>'
        f'{cuerpo}</body></html>'
    )


def _tabla(filas):
    html = ['<table>']
    for fila in filas:
        celdas = ''.join(f'<td>{escape(celda)}</td>' for celda in fila)
        html.append(f'<tr>{celdas}</tr>')
    html.append('</table>')
    return ''.join(html)


def _texto_celda(valor):
    if valor is None:
        return ''
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor)


def _rgb(color):
    """Color de openpyxl (ARGB o RGB) como #RRGGBB, o None si es un color de tema."""
    try:
        valor = color.rgb if color is not None else None
    except Exception:
        return None
    if isinstance(valor, str) and re.fullmatch(r'[0-9A-Fa-f]{8}|[0-9A-Fa-f]{6}', valor):
        return '#' + valor[-6:]
    return None


def _borde_css(lado):
    if lado is None or not lado.style:
        return ''
    grosor = {'thin': '1px', 'hair': '1px', 'dotted': '1px', 'dashed': '1px', 'medium': '2px',
              'thick': '3px', 'double': '3px'}.get(lado.style, '1px')
    color = _rgb(lado.color) or '#1f2937'
    estilo = 'double' if lado.style == 'double' else 'solid'
    return f'{grosor} {estilo} {color}'


def _valor_celda(celda):
    valor = celda.value
    if valor is None:
        return ''
    formato = (celda.number_format or '').lower()
    if isinstance(valor, bool):
        return 'VERDADERO' if valor else 'FALSO'
    if isinstance(valor, (datetime, date)):
        return valor.strftime('%d/%m/%Y') if not isinstance(valor, datetime) or valor.time() == time(0, 0) else valor.strftime('%d/%m/%Y %H:%M')
    if isinstance(valor, float):
        if valor.is_integer() and '.' not in formato:
            return str(int(valor))
        if '%' in formato:
            decimales_pct = len(formato.split('.')[1].split('%')[0]) if '.' in formato else 0
            return f'{valor * 100:.{decimales_pct}f}%'
        decimales = len(formato.split('.')[1].rstrip(';"_)')) if '.' in formato and '0' in formato else 2
        return f'{valor:,.{min(decimales, 6)}f}'
    return str(valor)


def _estilo_celda(celda, ancho_px, alto_px):
    partes = []
    fondo = None
    if celda.fill is not None and celda.fill.fill_type == 'solid':
        fondo = _rgb(celda.fill.fgColor)
    if fondo:
        partes.append(f'background:{fondo}')
    fuente = celda.font
    if fuente is not None:
        if fuente.b:
            partes.append('font-weight:700')
        if fuente.i:
            partes.append('font-style:italic')
        if fuente.u:
            partes.append('text-decoration:underline')
        if fuente.sz:
            partes.append(f'font-size:{min(max(float(fuente.sz) * 1.33, 8), 28):.0f}px')
        color = _rgb(fuente.color)
        if color:
            partes.append(f'color:{color}')
    alineacion = celda.alignment
    if alineacion is not None:
        if alineacion.horizontal in ('center', 'centerContinuous'):
            partes.append('text-align:center')
        elif alineacion.horizontal == 'right':
            partes.append('text-align:right')
        elif alineacion.horizontal == 'justify':
            partes.append('text-align:justify')
        else:
            partes.append('text-align:left')
        partes.append({'top': 'vertical-align:top', 'center': 'vertical-align:middle',
                       'bottom': 'vertical-align:bottom'}.get(alineacion.vertical or 'bottom', 'vertical-align:bottom'))
        if alineacion.wrap_text:
            partes.append('white-space:pre-wrap;overflow-wrap:anywhere')
        else:
            partes.append('white-space:nowrap;overflow:hidden')
    borde = celda.border
    if borde is not None:
        for lado, prop in (('left', 'border-left'), ('right', 'border-right'), ('top', 'border-top'), ('bottom', 'border-bottom')):
            css = _borde_css(getattr(borde, lado, None))
            if css:
                partes.append(f'{prop}:{css}')
    partes.append(f'width:{ancho_px}px;min-width:{ancho_px}px;max-width:{ancho_px}px')
    if alto_px:
        partes.append(f'height:{alto_px}px')
    return ';'.join(partes)


def _html_xlsx(datos):
    """Hoja de cálculo como tabla con su formato: columnas, filas, celdas combinadas, colores, bordes y negritas."""
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter
    libro = load_workbook(io.BytesIO(datos), data_only=True)
    partes = []
    for hoja in libro.worksheets:
        filas_max = min(hoja.max_row or 0, MAX_FILAS)
        cols_max = min(hoja.max_column or 0, MAX_COLUMNAS)
        if not filas_max or not cols_max:
            partes.append(f'<h2>{escape(hoja.title)}</h2><p class="nota">Hoja vacía.</p>')
            continue
        anchos = {}
        for c in range(1, cols_max + 1):
            letra = get_column_letter(c)
            ancho = hoja.column_dimensions[letra].width if letra in hoja.column_dimensions else None
            anchos[c] = int(round((ancho or 8.43) * 7 + 6))
        combinadas = {}
        cubiertas = set()
        for rango in hoja.merged_cells.ranges:
            r1, c1, r2, c2 = rango.min_row, rango.min_col, rango.max_row, rango.max_col
            if r1 > filas_max or c1 > cols_max:
                continue
            combinadas[(r1, c1)] = (min(r2, filas_max) - r1 + 1, min(c2, cols_max) - c1 + 1)
            for r in range(r1, min(r2, filas_max) + 1):
                for c in range(c1, min(c2, cols_max) + 1):
                    if (r, c) != (r1, c1):
                        cubiertas.add((r, c))
        cuerpo = []
        for r in range(1, filas_max + 1):
            alto_pt = hoja.row_dimensions[r].height if r in hoja.row_dimensions else None
            alto_px = int(round(alto_pt * 4 / 3)) if alto_pt else 0
            celdas = []
            for c in range(1, cols_max + 1):
                if (r, c) in cubiertas:
                    continue
                celda = hoja.cell(row=r, column=c)
                tiene_formato = (celda.value is not None or (celda.fill is not None and celda.fill.fill_type == 'solid')
                                 or any(getattr(celda.border, lado, None) is not None and getattr(celda.border, lado).style
                                        for lado in ('left', 'right', 'top', 'bottom')))
                if not tiene_formato and (r, c) not in combinadas:
                    celdas.append('<td></td>')
                    continue
                extra = ''
                if (r, c) in combinadas:
                    filas_span, cols_span = combinadas[(r, c)]
                    if filas_span > 1:
                        extra += f' rowspan="{filas_span}"'
                    if cols_span > 1:
                        extra += f' colspan="{cols_span}"'
                ancho = sum(anchos[k] for k in range(c, c + (combinadas.get((r, c), (1, 1))[1])))
                estilo = _estilo_celda(celda, ancho, alto_px)
                celdas.append(f'<td{extra} style="{estilo}">{escape(_valor_celda(celda))}</td>')
            cuerpo.append(f'<tr>{"".join(celdas)}</tr>')
        colgroup = ''.join(f'<col style="width:{anchos[c]}px">' for c in range(1, cols_max + 1))
        partes.append(f'<h2>{escape(hoja.title)}</h2>')
        partes.append(f'<div class="hoja"><table class="xl"><colgroup>{colgroup}</colgroup>{"".join(cuerpo)}</table></div>')
    libro.close()
    return ''.join(partes)


def _html_xls(datos):
    import xlrd
    libro = xlrd.open_workbook(file_contents=datos)
    partes = []
    for hoja in libro.sheets():
        filas = []
        for r in range(min(hoja.nrows, MAX_FILAS)):
            valores = [_texto_celda(v) for v in hoja.row_values(r)[:MAX_COLUMNAS]]
            while valores and valores[-1] == '':
                valores.pop()
            if valores:
                filas.append(valores)
        partes.append(f'<h2>{escape(hoja.name)}</h2>')
        partes.append(_tabla(filas) if filas else '<p class="nota">Hoja vacía.</p>')
    return ''.join(partes)


def _texto_xml(raiz, etiqueta_parrafo, etiqueta_texto):
    """Texto de cada párrafo del XML, en orden."""
    parrafos = []
    for p in raiz.iter(etiqueta_parrafo):
        trozos = [t.text or '' for t in p.iter(etiqueta_texto)]
        texto = ''.join(trozos).strip()
        if texto:
            parrafos.append(texto)
    return parrafos


def _html_docx(datos):
    with zipfile.ZipFile(io.BytesIO(datos)) as zf:
        raiz = ET.fromstring(zf.read('word/document.xml'))
    cuerpo = []
    for hijo in raiz.iter(f'{_NS_W}body'):
        for nodo in hijo:
            if nodo.tag == f'{_NS_W}p':
                texto = ''.join(t.text or '' for t in nodo.iter(f'{_NS_W}t')).strip()
                if texto:
                    cuerpo.append(f'<p>{escape(texto)}</p>')
            elif nodo.tag == f'{_NS_W}tbl':
                filas = []
                for tr in nodo.iter(f'{_NS_W}tr'):
                    celdas = [''.join(t.text or '' for t in tc.iter(f'{_NS_W}t')).strip()
                              for tc in tr.iter(f'{_NS_W}tc')]
                    filas.append(celdas[:MAX_COLUMNAS])
                cuerpo.append(_tabla(filas[:MAX_FILAS]))
            if len(cuerpo) >= MAX_PARRAFOS:
                break
    return ''.join(cuerpo) or '<p class="nota">El documento no tiene texto.</p>'


def _html_pptx(datos):
    with zipfile.ZipFile(io.BytesIO(datos)) as zf:
        nombres = [n for n in zf.namelist() if re.match(r'ppt/slides/slide\d+\.xml$', n)]
        nombres.sort(key=lambda n: int(re.search(r'(\d+)', os.path.basename(n)).group(1)))
        partes = []
        for numero, nombre in enumerate(nombres[:MAX_DIAPOSITIVAS], start=1):
            raiz = ET.fromstring(zf.read(nombre))
            parrafos = _texto_xml(raiz, f'{_NS_A}p', f'{_NS_A}t')
            partes.append(f'<h2>Diapositiva {numero}</h2>')
            partes.append(''.join(f'<p>{escape(t)}</p>' for t in parrafos) or '<p class="nota">Sin texto.</p>')
            partes.append('<hr>')
    return ''.join(partes) or '<p class="nota">La presentación no tiene diapositivas con texto.</p>'


def html_de(datos, nombre):
    """HTML de la vista previa, o None si el formato no se puede leer."""
    extension = os.path.splitext(nombre or '')[1].lstrip('.').lower()
    try:
        if extension in ('xlsx', 'xlsm'):
            cuerpo = _html_xlsx(datos)
        elif extension == 'xls':
            cuerpo = _html_xls(datos)
        elif extension == 'docx':
            cuerpo = _html_docx(datos)
        elif extension == 'pptx':
            cuerpo = _html_pptx(datos)
        else:
            return None
    except Exception:  # archivo dañado o protegido con clave: se ofrece solo la descarga
        return None
    nota = '<p class="nota">Vista previa del documento. Si algo no se ve igual, descarga el archivo original.</p>'
    return _pagina(nombre, nota + cuerpo)


# ------------------------------------------------------------------ texto para buscar dentro de los adjuntos

LIMITE_TEXTO_ARCHIVO = 20 * 1024 * 1024
MAX_CARACTERES = 150_000


def _texto_de_html(html):
    html = re.sub(r'<style.*?</style>', ' ', html, flags=re.S | re.I)
    html = re.sub(r'</(?:p|tr|h2|li)>', '\n', html, flags=re.I)
    html = re.sub(r'</t[dh]>', ' | ', html, flags=re.I)
    from html import unescape
    texto = unescape(re.sub(r'<[^>]+>', ' ', html))
    return re.sub(r'[ \t]+', ' ', re.sub(r'\n\s*\n+', '\n', texto)).strip()


def texto_de(datos, nombre, mime=''):
    """Texto plano de un adjunto (Excel, Word, PowerPoint, PDF, txt/csv) para indexarlo; '' si no se puede leer."""
    if not datos or len(datos) > LIMITE_TEXTO_ARCHIVO:
        return ''
    extension = os.path.splitext(nombre or '')[1].lstrip('.').lower()
    try:
        if extension in EXTENSIONES:
            html = html_de(datos, nombre)
            return _texto_de_html(html)[:MAX_CARACTERES] if html else ''
        if extension == 'pdf' or (mime or '').lower() == 'application/pdf':
            from pypdf import PdfReader
            lector = PdfReader(io.BytesIO(datos))
            partes = []
            largo = 0
            for pagina in lector.pages[:60]:
                texto = pagina.extract_text() or ''
                partes.append(texto)
                largo += len(texto)
                if largo >= MAX_CARACTERES:
                    break
            return re.sub(r'[ \t]+', ' ', '\n'.join(partes)).strip()[:MAX_CARACTERES]
        if extension in ('txt', 'csv', 'log', 'md'):
            return datos.decode('utf-8', errors='ignore')[:MAX_CARACTERES]
    except Exception:  # archivo dañado, con clave o formato raro: simplemente no se indexa su contenido
        return ''
    return ''
