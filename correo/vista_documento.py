"""Vista previa en HTML de documentos de Office (Excel, Word, PowerPoint) para el correo.

No usa LibreOffice: lee el contenido con openpyxl (xlsx), xlrd (xls) y con la estructura
XML del archivo (docx, pptx, que son zips). Solo extrae texto y tablas; el formato fino
(imágenes, gráficos, colores de celda) no se reproduce. Todo el texto se escapa, así que
el HTML resultante no ejecuta nada: se sirve con CSP `default-src 'none'; sandbox`.

Límites para que un archivo grande no bloquee el servidor.
"""
import io
import os
import re
import zipfile
import xml.etree.ElementTree as ET
from html import escape

MAX_FILAS = 300
MAX_COLUMNAS = 40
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


def _html_xlsx(datos):
    from openpyxl import load_workbook
    libro = load_workbook(io.BytesIO(datos), read_only=True, data_only=True)
    partes = []
    for hoja in libro.worksheets:
        filas = []
        for i, fila in enumerate(hoja.iter_rows(values_only=True)):
            if i >= MAX_FILAS:
                break
            valores = [_texto_celda(v) for v in fila[:MAX_COLUMNAS]]
            while valores and valores[-1] == '':
                valores.pop()
            filas.append(valores)
        filas = [f for f in filas if f]
        partes.append(f'<h2>{escape(hoja.title)}</h2>')
        partes.append(_tabla(filas) if filas else '<p class="nota">Hoja vacía.</p>')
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
    nota = '<p class="nota">Vista previa de texto y tablas. Descarga el archivo para ver el formato original.</p>'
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
