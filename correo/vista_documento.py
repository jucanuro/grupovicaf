"""Vista previa en HTML de documentos de Office (Excel, Word, PowerPoint) para el correo.

No usa LibreOffice: lee el contenido con openpyxl (xlsx), xlrd (xls) y con la estructura
XML del archivo (docx, pptx, que son zips). Solo extrae texto y tablas; el formato fino
(imágenes, gráficos, colores de celda) no se reproduce. Todo el texto se escapa, así que
el HTML resultante no ejecuta nada: se sirve con CSP `default-src 'none'; sandbox`.

Límites para que un archivo grande no bloquee el servidor.
"""
import datetime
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
        # Hojas de cálculo: ocupan el ancho de la ventana con las proporciones de columna del Excel;
        # en el celular la tabla guarda un ancho mínimo legible y se desliza de lado.
        '.hojas{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 12px}'
        '.hojas a{padding:3px 10px;border:1px solid #d1d5db;border-radius:999px;color:#1f2937;text-decoration:none;font-size:13px}'
        '.hoja{overflow-x:auto;-webkit-overflow-scrolling:touch;margin:0 0 20px}'
        'table.celdas{width:100%;table-layout:fixed;margin:0;font-size:13px;line-height:1.35}'
        'table.celdas td{min-width:0;border-color:#eceff3;padding:4px 6px;overflow-wrap:anywhere;white-space:pre-wrap}'
        'table.celdas td.b{border-color:#9ca3af}'
        '@media (max-width:640px){body{padding:10px}table.celdas{font-size:12px}table.celdas td{padding:3px 4px}}'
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


def _texto_celda(valor, formato=''):
    if valor is None:
        return ''
    if isinstance(valor, bool):
        return 'VERDADERO' if valor else 'FALSO'
    if isinstance(valor, datetime.datetime):
        if valor.time() == datetime.time(0, 0):
            return valor.strftime('%d/%m/%Y')
        return valor.strftime('%d/%m/%Y %H:%M')
    if isinstance(valor, datetime.date):
        return valor.strftime('%d/%m/%Y')
    if isinstance(valor, datetime.time):
        return valor.strftime('%H:%M')
    if isinstance(valor, (int, float)):
        if '%' in (formato or ''):
            return f'{valor * 100:.{_decimales(formato)}f}%'
        if isinstance(valor, float):
            if valor.is_integer():
                return str(int(valor))
            decimales = _decimales(formato)
            if decimales:
                return f'{valor:.{decimales}f}'
            return f'{valor:.6f}'.rstrip('0').rstrip('.')
    return str(valor)


def _decimales(formato):
    m = re.search(r'0\.(0+)', formato or '')
    return len(m.group(1)) if m else 0


# Ancho de columna de Excel (en caracteres) a píxeles, como lo dibuja Excel con Calibri 11.
def _px_columna(ancho):
    return max(int((ancho or 8.43) * 7 + 5), 12)


def _tabla_hoja(filas, columnas, celda, combinadas, anchos):
    """Tabla HTML de una hoja con celdas combinadas y las proporciones de columna del archivo.

    filas/columnas: índices (del archivo) que se muestran, en orden.
    celda(f, c) -> (texto, css, borde, desborda): desborda = el texto puede seguir sobre las celdas vacías
    de la derecha, como en Excel (sin «Ajustar texto» y alineado a la izquierda).
    combinadas: rangos (f1, c1, f2, c2) inclusivos. anchos: {columna: px}.
    """
    tramos, tapadas, origen = {}, set(), {}
    for f1, c1, f2, c2 in combinadas:
        en_filas = [f for f in filas if f1 <= f <= f2]
        en_cols = [c for c in columnas if c1 <= c <= c2]
        if not en_filas or not en_cols:
            continue
        # Si la primera fila o columna está oculta, la combinada empieza en la primera visible
        # pero conserva el contenido y el formato de su celda de origen, como en Excel.
        ancla = (en_filas[0], en_cols[0])
        if ancla != (f1, c1):
            origen[ancla] = (f1, c1)
        if len(en_filas) * len(en_cols) > 1:
            tramos[ancla] = (len(en_filas), len(en_cols))
        for f in en_filas:
            for c in en_cols:
                if (f, c) != ancla:
                    tapadas.add((f, c))
    total = sum(anchos[c] for c in columnas) or 1
    # Ancho mínimo: suficiente para leer en el celular sin que la hoja quede diminuta.
    minimo = max(320, min(int(total * 0.65), 1000))
    html = [f'<table class="celdas" style="min-width:{minimo}px"><colgroup>']
    html.extend(f'<col style="width:{anchos[c] * 100 / total:.2f}%">' for c in columnas)
    html.append('</colgroup>')
    for f in filas:
        html.append('<tr>')
        fila = [(c, celda(*origen.get((f, c), (f, c)))) for c in columnas]
        saltar = 0
        for i, (c, (texto, css, borde, desborda)) in enumerate(fila):
            if saltar:
                saltar -= 1
                continue
            if (f, c) in tapadas:
                continue
            atributos = ''
            rs, cs = tramos.get((f, c), (1, 1))
            if texto and desborda and (rs, cs) == (1, 1):
                # Como Excel: el texto ocupa las celdas vacías de al lado (sin borde ni combinación).
                for c2, (texto2, css2, borde2, _) in fila[i + 1:]:
                    if texto2 or borde2 or 'background' in css2 or (f, c2) in tapadas or (f, c2) in tramos:
                        break
                    saltar += 1
                cs = 1 + saltar
            if rs > 1:
                atributos += f' rowspan="{rs}"'
            if cs > 1:
                atributos += f' colspan="{cs}"'
            if borde:
                atributos += ' class="b"'
            if css:
                atributos += f' style="{css}"'
            html.append(f'<td{atributos}>{escape(texto)}</td>')
        html.append('</tr>')
    html.append('</table>')
    return ''.join(html)


def _envolver_hojas(hojas):
    """hojas: [(nombre, html)]. Con varias hojas, enlaces arriba para saltar a cada una."""
    partes = []
    if len(hojas) > 1:
        enlaces = ''.join(f'<a href="#hoja-{i}">{escape(nombre)}</a>' for i, (nombre, _) in enumerate(hojas, 1))
        partes.append(f'<nav class="hojas" aria-label="Hojas">{enlaces}</nav>')
    for i, (nombre, contenido) in enumerate(hojas, 1):
        partes.append(f'<h2 id="hoja-{i}">{escape(nombre)}</h2><div class="hoja">{contenido}</div>')
    return ''.join(partes)


_COLOR = re.compile(r'[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8}')
_ALINEACION = {'center': 'center', 'centerContinuous': 'center', 'right': 'right', 'justify': 'justify'}


# Colores del tema de Office en el orden en que los numera Excel (lt1, dk1, lt2, dk2, accent1-6, hlink, folHlink).
_TEMA_ORDEN = ('lt1', 'dk1', 'lt2', 'dk2', 'accent1', 'accent2', 'accent3', 'accent4', 'accent5', 'accent6',
               'hlink', 'folHlink')
_TEMA_OFFICE = ('FFFFFF', '000000', 'E7E6E6', '44546A', '4472C4', 'ED7D31', 'A5A5A5', 'FFC000', '5B9BD5', '70AD47',
                '0563C1', '954F72')


def _tema_xlsx(libro):
    """Paleta del tema del libro (los colores «de tema» de las celdas), o la de Office si no se puede leer."""
    paleta = list(_TEMA_OFFICE)
    try:
        xml = libro.loaded_theme.decode('utf-8', 'ignore') if libro.loaded_theme else ''
    except Exception:
        xml = ''
    for i, nombre in enumerate(_TEMA_ORDEN):
        m = re.search(rf'<a:{nombre}>.*?(?:srgbClr val|lastClr)="([0-9A-Fa-f]{{6}})"', xml, flags=re.S)
        if m:
            paleta[i] = m.group(1).upper()
    return paleta


def _aplicar_tinte(valor, tinte):
    canales = [int(valor[i:i + 2], 16) for i in (0, 2, 4)]
    if tinte < 0:
        canales = [round(c * (1 + tinte)) for c in canales]
    else:
        canales = [round(c + (255 - c) * tinte) for c in canales]
    return ''.join(f'{max(0, min(255, c)):02X}' for c in canales)


def _color_xlsx(color, tema=_TEMA_OFFICE):
    """'#RRGGBB' de un color de openpyxl, o '' si no se puede leer (nunca texto libre)."""
    try:
        if color is None:
            return ''
        if color.type == 'rgb':
            valor = color.rgb
        elif color.type == 'indexed':
            from openpyxl.styles.colors import COLOR_INDEX
            valor = COLOR_INDEX[color.indexed] if 0 <= color.indexed < len(COLOR_INDEX) else ''
        elif color.type == 'theme':
            valor = tema[color.theme] if 0 <= color.theme < len(tema) else ''
        else:
            return ''
        if not isinstance(valor, str) or not _COLOR.fullmatch(valor):
            return ''
        valor = valor[-6:].upper()
        if color.tint:
            valor = _aplicar_tinte(valor, float(color.tint))
    except Exception:
        return ''
    return '#' + valor


def _estilo_xlsx(c, tema=_TEMA_OFFICE):
    css = []
    fuente = c.font
    if fuente is not None:
        if fuente.b:
            css.append('font-weight:600')
        if fuente.i:
            css.append('font-style:italic')
        color = _color_xlsx(fuente.color, tema)
        if color and color != '#000000':
            css.append(f'color:{color}')
        if fuente.sz and (fuente.sz >= 13 or fuente.sz <= 8):
            css.append(f'font-size:{min(max(float(fuente.sz) * 1.2, 10), 24):.0f}px')
    relleno = c.fill
    if relleno is not None and relleno.fill_type == 'solid':
        color = _color_xlsx(relleno.fgColor, tema)
        if color and color != '#FFFFFF':
            css.append(f'background:{color}')
    alineacion = c.alignment
    if alineacion is not None:
        if alineacion.horizontal in _ALINEACION:
            css.append(f'text-align:{_ALINEACION[alineacion.horizontal]}')
        if alineacion.vertical == 'center':
            css.append('vertical-align:middle')
        elif alineacion.vertical == 'bottom':
            css.append('vertical-align:bottom')
        giro = alineacion.textRotation or 0
        if 1 <= giro <= 90 or giro == 255:  # texto girado hacia arriba (o apilado)
            css.append('writing-mode:vertical-rl;transform:rotate(180deg)')
        elif 91 <= giro <= 180:  # girado hacia abajo
            css.append('writing-mode:vertical-rl')
    borde = c.border
    con_borde = bool(borde is not None and any(
        getattr(getattr(borde, lado, None), 'style', None) for lado in ('left', 'right', 'top', 'bottom')))
    return ';'.join(css), con_borde


def _hoja_xlsx(hoja, tema):
    """Hoja de openpyxl (modo completo) con celdas combinadas, anchos, ocultas y estilos básicos."""
    ult_fila = ult_col = 0
    for (f, c), cel in hoja._cells.items():
        if cel.value is not None and str(cel.value).strip() != '':
            ult_fila, ult_col = max(ult_fila, f), max(ult_col, c)
    if not ult_fila:
        return None
    combinadas = [(r.min_row, r.min_col, r.max_row, r.max_col) for r in hoja.merged_cells.ranges]
    for f1, c1, f2, c2 in combinadas:  # una celda combinada con texto llega hasta su borde
        if (f1, c1) in hoja._cells and hoja._cells[(f1, c1)].value not in (None, ''):
            ult_fila, ult_col = max(ult_fila, f2), max(ult_col, c2)
    ocultas_col, anchos_col = set(), {}
    defecto = hoja.sheet_format.defaultColWidth or 8.43
    for dim in hoja.column_dimensions.values():
        if not dim.min or not dim.max:
            continue
        for c in range(dim.min, min(dim.max, ult_col) + 1):
            if dim.hidden:
                ocultas_col.add(c)
            if dim.customWidth or dim.width:
                anchos_col[c] = dim.width
    columnas = [c for c in range(1, ult_col + 1) if c not in ocultas_col][:MAX_COLUMNAS]
    filas = [f for f in range(1, ult_fila + 1)
             if not (f in hoja.row_dimensions and hoja.row_dimensions[f].hidden)][:MAX_FILAS]
    anchos = {c: _px_columna(anchos_col.get(c, defecto)) for c in columnas}

    def celda(f, c):
        cel = hoja._cells.get((f, c))
        if cel is None:
            return '', '', False, False
        css, borde = _estilo_xlsx(cel, tema)
        alin = cel.alignment
        desborda = isinstance(cel.value, str) and not (alin is not None and (
            alin.wrap_text or alin.horizontal not in (None, 'general', 'left') or alin.textRotation))
        return _texto_celda(cel.value, cel.number_format), css, borde, desborda

    return _tabla_hoja(filas, columnas, celda, combinadas, anchos)


# Sobre este peso openpyxl en modo completo usaría demasiada memoria: se lee en modo de solo lectura (sin formato).
LIMITE_XLSX_CON_FORMATO = 4 * 1024 * 1024


def _html_xlsx(datos):
    from openpyxl import load_workbook
    con_formato = len(datos) <= LIMITE_XLSX_CON_FORMATO
    libro = load_workbook(io.BytesIO(datos), read_only=not con_formato, data_only=True)
    tema = _tema_xlsx(libro) if con_formato else _TEMA_OFFICE
    hojas = []
    for hoja in libro.worksheets:
        if getattr(hoja, 'sheet_state', 'visible') != 'visible':
            continue
        if con_formato:
            contenido = _hoja_xlsx(hoja, tema)
        else:
            contenido = _hoja_simple(
                [[_texto_celda(v) for v in fila[:MAX_COLUMNAS]]
                 for _, fila in zip(range(MAX_FILAS), hoja.iter_rows(values_only=True))])
        hojas.append((hoja.title, contenido or '<p class="nota">Hoja vacía.</p>'))
    libro.close()
    return _envolver_hojas(hojas) or '<p class="nota">El libro no tiene hojas visibles.</p>'


def _hoja_simple(filas):
    """Hoja sin formato: todas las filas con el mismo número de columnas, sin las vacías del final."""
    ult_col = max((max((i + 1 for i, v in enumerate(fila) if v.strip()), default=0) for fila in filas), default=0)
    while filas and not any(v.strip() for v in filas[-1]):
        filas.pop()
    if not ult_col or not filas:
        return None
    columnas = list(range(ult_col))
    rejilla = [(fila + [''] * ult_col)[:ult_col] for fila in filas]
    return _tabla_hoja(list(range(len(rejilla))), columnas,
                       lambda f, c: (rejilla[f][c], '', False, False), [], {c: _px_columna(None) for c in columnas})


def _html_xls(datos):
    import xlrd
    try:
        libro = xlrd.open_workbook(file_contents=datos, formatting_info=True)
        con_formato = True
    except Exception:  # algunos .xls no traen formato legible: se muestra solo el contenido
        libro = xlrd.open_workbook(file_contents=datos)
        con_formato = False
    hojas = []
    for hoja in libro.sheets():
        if getattr(hoja, 'visibility', 0) != 0:
            continue
        hojas.append((hoja.name, _hoja_xls(libro, hoja, con_formato) or '<p class="nota">Hoja vacía.</p>'))
    return _envolver_hojas(hojas) or '<p class="nota">El libro no tiene hojas visibles.</p>'


def _hoja_xls(libro, hoja, con_formato):
    import xlrd
    ult_fila = ult_col = 0
    for f in range(hoja.nrows):
        for c, v in enumerate(hoja.row_values(f)):
            if str(v).strip() != '':
                ult_fila, ult_col = max(ult_fila, f + 1), max(ult_col, c + 1)
    if not ult_fila:
        return None
    # xlrd: rangos (f1, f2, c1, c2) con el final excluido y base 0; aquí todo pasa a base 1 inclusiva.
    combinadas = [(f1 + 1, c1 + 1, f2, c2) for f1, f2, c1, c2 in (hoja.merged_cells if con_formato else [])]
    columnas = [c for c in range(1, ult_col + 1)
                if not (con_formato and c - 1 in hoja.colinfo_map and hoja.colinfo_map[c - 1].hidden)][:MAX_COLUMNAS]
    filas = [f for f in range(1, ult_fila + 1)
             if not (con_formato and f - 1 in hoja.rowinfo_map and hoja.rowinfo_map[f - 1].hidden)][:MAX_FILAS]
    anchos = {c: _px_columna(hoja.colinfo_map[c - 1].width / 256 if con_formato and c - 1 in hoja.colinfo_map else None)
              for c in columnas}

    def celda(f, c):
        if f > hoja.nrows or c > hoja.row_len(f - 1):
            return '', '', False, False
        cel = hoja.cell(f - 1, c - 1)
        valor = cel.value
        if cel.ctype == xlrd.XL_CELL_DATE:
            try:
                valor = xlrd.xldate_as_datetime(valor, libro.datemode)
            except Exception:
                pass
        elif cel.ctype == xlrd.XL_CELL_BOOLEAN:
            valor = bool(valor)
        texto = _texto_celda(valor)
        if not con_formato:
            return texto, '', False, False
        css, borde, desborda = [], False, False
        try:
            xf = libro.xf_list[cel.xf_index]
            if libro.font_list[xf.font_index].bold:
                css.append('font-weight:600')
            alin = {2: 'center', 3: 'right', 5: 'justify', 6: 'center'}.get(xf.alignment.hor_align)
            if alin:
                css.append(f'text-align:{alin}')
            if xf.alignment.vert_align == 1:
                css.append('vertical-align:middle')
            if xf.background.fill_pattern == 1:
                rgb = libro.colour_map.get(xf.background.pattern_colour_index)
                if rgb and tuple(rgb) != (255, 255, 255):
                    css.append('background:#%02X%02X%02X' % tuple(int(x) for x in rgb))
            b = xf.border
            borde = bool(b.left_line_style or b.right_line_style or b.top_line_style or b.bottom_line_style)
            desborda = (cel.ctype == xlrd.XL_CELL_TEXT and not xf.alignment.text_wrapped
                        and xf.alignment.hor_align in (0, 1) and not xf.alignment.rotation)
        except Exception:
            pass
        return texto, ';'.join(css), borde, desborda

    return _tabla_hoja(filas, columnas, celda, combinadas, anchos)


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
