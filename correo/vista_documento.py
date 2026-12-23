"""Vista previa en HTML de documentos de Office (Excel, Word, PowerPoint) para el correo.

No usa LibreOffice: lee el contenido con openpyxl (xlsx), xlrd (xls) y con la estructura
XML del archivo (docx, pptx, que son zips). Las hojas de cálculo se ven como en Excel
(cuadrícula, pestañas de hojas, colores, bordes, combinadas y el estilo de las tablas
dinámicas), con el valor guardado de cada celda (no se calculan fórmulas); de Word y
PowerPoint solo se extrae texto y tablas. Todo el texto se escapa y la página no lleva
scripts: se sirve con CSP `default-src 'none'; style-src 'unsafe-inline'; sandbox`.

Límites para que un archivo grande no bloquee el servidor.
"""
import datetime
import io
import os
import re
import zipfile
import xml.etree.ElementTree as ET
from html import escape

MAX_FILAS = 2000
MAX_COLUMNAS = 60
MAX_CELDAS = 60_000  # por hoja: con muchas columnas se muestran menos filas
MAX_PARRAFOS = 2000
MAX_DIAPOSITIVAS = 60

EXTENSIONES = {'xlsx', 'xlsm', 'xls', 'docx', 'pptx'}

_NS_W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
_NS_A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'


def es_documento_previo(nombre):
    """¿Sabemos armar una vista previa de este archivo?"""
    extension = os.path.splitext(nombre or '')[1].lstrip('.').lower()
    return extension in EXTENSIONES



# ------------------------------------------------------------------ página

_CSS_BASE = (
    'html,body{margin:0}'
    'body{padding:16px;font:14px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;color:#1f2937;background:#fff}'
    'h2{font-size:15px;margin:18px 0 8px;color:#374151}'
    'p{margin:0 0 8px;white-space:pre-wrap}'
    'table{border-collapse:collapse;margin:0 0 16px;font-size:13px}'
    'td{border:1px solid #d1d5db;padding:3px 6px;vertical-align:top;min-width:40px}'
    '.nota{color:#6b7280;font-size:12px;margin-bottom:12px}'
    'hr{border:0;border-top:1px dashed #d1d5db;margin:18px 0}'
    '@media (max-width:640px){body{padding:10px}}'
)


def _pagina(titulo, cuerpo, estilos=_CSS_BASE, clase_html=''):
    clase = f' class="{clase_html}"' if clase_html else ''
    return (
        f'<!doctype html><html lang="es"{clase}><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{escape(titulo or "")}</title>'
        f'<style>{estilos}</style></head><body>{cuerpo}</body></html>'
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
        miles = '#,##0' in (formato or '')
        if isinstance(valor, float) and not valor.is_integer():
            decimales = _decimales(formato)
            if decimales or miles:
                return f'{valor:{"," if miles else ""}.{decimales}f}'
            return f'{valor:.6f}'.rstrip('0').rstrip('.')
        entero = int(valor)
        if miles:
            decimales = _decimales(formato)
            return f'{entero:,.{decimales}f}' if decimales else f'{entero:,}'
        return str(entero)
    return str(valor)


def _decimales(formato):
    m = re.search(r'0\.(0+)', formato or '')
    return len(m.group(1)) if m else 0


# ------------------------------------------------------------------ hojas de cálculo con aspecto de Excel
#
# Cada hoja es una cuadrícula como la de Excel (letras de columna, números de fila, líneas de cuadrícula)
# y las hojas se eligen con pestañas abajo. La página no lleva JavaScript (se sirve con sandbox y sin
# scripts): las pestañas son radios con <label>, y el CSS muestra la hoja del radio marcado.

# Ancho de columna de Excel (en caracteres) a píxeles, como lo dibuja Excel con Calibri 11.
def _px_columna(ancho):
    return max(int((ancho or 8.43) * 7 + 5), 12)


def _px_fila(puntos):
    return max(int(round(float(puntos) * 4 / 3)), 4)


def _letra_columna(n):
    letras = ''
    while n:
        n, resto = divmod(n - 1, 26)
        letras = chr(65 + resto) + letras
    return letras


class _Estilos:
    """Junta el CSS repetido de las celdas en clases (s0, s1…): la página pesa mucho menos."""

    def __init__(self):
        self.clases = {}

    def clase(self, css):
        if not css:
            return ''
        if css not in self.clases:
            self.clases[css] = f's{len(self.clases)}'
        return self.clases[css]

    def css(self):
        reglas = []
        for css, nombre in self.clases.items():
            if 'background' in css:  # Excel no dibuja la cuadrícula sobre una celda con relleno
                css += ';box-shadow:none'
            reglas.append(f'.xl .{nombre}{{{css}}}')
        return ''.join(reglas)


class Celda:
    """Lo que se dibuja de una celda: texto, CSS (ya sin texto libre), si el texto puede seguir sobre las
    celdas vacías de la derecha (como Excel sin «Ajustar texto») y una marca de tabla dinámica:
    'abre' (botón ⊟ delante del elemento) o 'filtro' (flecha del filtro en el encabezado)."""
    __slots__ = ('texto', 'css', 'desborda', 'marca')

    def __init__(self, texto='', css='', desborda=False, marca=''):
        self.texto, self.css, self.desborda, self.marca = texto, css, desborda, marca


_VACIA = Celda()


def _fondo(css):
    m = re.search(r'background:([^;]+)', css or '')
    return m.group(1) if m else ''


def _ampliar(indices, ultimo, minimo, extra, oculto=lambda i: False):
    """Agrega índices vacíos al final, como la cuadrícula de Excel que sigue más allá de los datos."""
    i = ultimo
    agregados = 0
    while (len(indices) < minimo or agregados < extra) and agregados < 80:
        i += 1
        if oculto(i):
            continue
        indices.append(i)
        agregados += 1
    return indices


def _tabla_hoja(filas, columnas, celda, combinadas, anchos, estilos, altos=None, cuadricula=True):
    """Cuadrícula HTML de una hoja: encabezados A, B, C… y 1, 2, 3…, celdas combinadas y anchos en píxeles.

    filas/columnas: índices (del archivo, base 1) que se muestran, en orden.
    celda(f, c) -> Celda. combinadas: rangos (f1, c1, f2, c2) inclusivos. anchos: {columna: px}.
    altos: {fila: px} de las filas con alto propio.
    """
    altos = altos or {}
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
    ancho_num = 22 + 8 * len(str(filas[-1] if filas else 1))
    total = ancho_num + sum(anchos[c] for c in columnas)
    clase_tabla = 'xl' if cuadricula else 'xl sin-rejilla'
    html = [f'<table class="{clase_tabla}" style="width:{total}px"><colgroup><col style="width:{ancho_num}px">']
    html.extend(f'<col style="width:{anchos[c]}px">' for c in columnas)
    html.append('</colgroup><thead><tr><th class="esq" aria-hidden="true"></th>')
    html.extend(f'<th scope="col">{_letra_columna(c)}</th>' for c in columnas)
    html.append('</tr></thead><tbody>')
    for f in filas:
        alto = altos.get(f)
        html.append(f'<tr style="height:{alto}px">' if alto else '<tr>')
        html.append(f'<th scope="row">{f}</th>')
        fila = [(c, celda(*origen.get((f, c), (f, c)))) for c in columnas]
        saltar = 0
        for i, (c, cel) in enumerate(fila):
            if saltar:
                saltar -= 1
                continue
            if (f, c) in tapadas:
                continue
            atributos = ''
            rs, cs = tramos.get((f, c), (1, 1))
            if cel.texto and cel.desborda and (rs, cs) == (1, 1) and 'border' not in cel.css:
                # Como Excel: el texto sigue sobre las celdas vacías de la derecha con el mismo relleno.
                # Solo hasta donde llega el texto (ancho aproximado de Calibri 11), para no borrar la cuadrícula.
                fondo = _fondo(cel.css)
                falta = len(cel.texto.split('\n')[0]) * 7.5 + 6 - anchos[c]
                for c2, cel2 in fila[i + 1:]:
                    if falta <= 0 or (cel2.texto or cel2.marca or 'border' in cel2.css or _fondo(cel2.css) != fondo
                                      or (f, c2) in tapadas or (f, c2) in tramos):
                        break
                    saltar += 1
                    falta -= anchos[c2]
                cs = 1 + saltar
            if rs > 1:
                atributos += f' rowspan="{rs}"'
            if cs > 1:
                atributos += f' colspan="{cs}"'
            clase = estilos.clase(cel.css)
            if clase:
                atributos += f' class="{clase}"'
            contenido = escape(cel.texto)
            if cel.marca == 'abre':
                contenido = '<i class="m-abre" aria-hidden="true"></i>' + contenido
            elif cel.marca == 'filtro':
                contenido = '<i class="m-filtro" aria-hidden="true"></i>' + contenido
            html.append(f'<td{atributos}>{contenido}</td>')
        html.append('</tr>')
    html.append('</tbody></table>')
    return ''.join(html)


# Colores de la interfaz (encabezados y pestañas); las celdas quedan siempre sobre blanco, como en Excel.
_CSS_LIBRO = (
    'html,body{height:100%;margin:0}'
    'body{background:#fff;color:#000;font:11pt/1.2 Calibri,Carlito,"Segoe UI",Arial,sans-serif;overflow:hidden}'
    '.sel{position:absolute;opacity:0;width:1px;height:1px;margin:0;pointer-events:none}'
    '.libro{position:fixed;top:0;left:0;right:0;bottom:36px}'
    '.panel{display:none;position:absolute;inset:0;overflow:auto;-webkit-overflow-scrolling:touch;'
    'overscroll-behavior:contain;background:#fff}'
    '.vacia{padding:24px;color:#6b7280;font:14px system-ui,sans-serif}'
    'table.xl{border-collapse:collapse;table-layout:fixed;background:#fff}'
    '.xl th{background:#f3f3f3;color:#444;font:12px/1 "Segoe UI",system-ui,sans-serif;font-weight:400;padding:0;'
    'text-align:center;box-shadow:inset -1px -1px 0 #d4d4d4;overflow:hidden;white-space:nowrap}'
    '.xl thead th{position:sticky;top:0;z-index:2;height:22px}'
    '.xl tbody th{position:sticky;left:0;z-index:1}'
    '.xl thead th.esq{left:0;z-index:3}'
    '.xl tbody tr{height:20px}'
    '.xl td{background:#fff;padding:0 3px;white-space:pre;overflow:hidden;vertical-align:bottom;'
    'box-shadow:inset -1px -1px 0 #e2e2e2}'
    '.xl.sin-rejilla td{box-shadow:none}'
    '.m-abre{display:inline-block;width:9px;height:9px;margin:0 3px 0 1px;border:1px solid #7f7f7f;'
    'background:linear-gradient(#444,#444) center/5px 1px no-repeat,#fff;vertical-align:middle}'
    '.m-filtro{float:right;width:15px;height:15px;margin:1px 0 0 4px;border:1px solid #a6a6a6;border-radius:2px;'
    'background:#fff linear-gradient(135deg,transparent 50%,#444 50%) center/0 0;position:relative}'
    '.m-filtro::after{content:"";position:absolute;left:3px;top:5px;border:4px solid transparent;'
    'border-top:5px solid #444;border-bottom:0}'
    '.pestanas{position:fixed;left:0;right:0;bottom:0;height:36px;display:flex;align-items:stretch;'
    'background:#f3f3f3;border-top:1px solid #d4d4d4;overflow-x:auto;overflow-y:hidden;white-space:nowrap;'
    'font:13px "Segoe UI",system-ui,sans-serif;padding-left:6px;scrollbar-width:thin}'
    '.pestanas label{display:flex;align-items:center;padding:0 16px;color:#444;cursor:pointer;'
    'border-right:1px solid #d4d4d4;flex:none;-webkit-user-select:none;user-select:none}'
    '.pestanas label:hover{background:#e8e8e8}'
    '.estado{margin-left:auto;padding:0 12px 0 16px;align-self:center;color:#6b6b6b;font-size:12px;flex:none}'
    '@media (max-width:640px){.libro{bottom:42px}.pestanas{height:42px}.estado{display:none}}'
)
_CSS_LIBRO_OSCURO = (
    'body,.panel{background:#1f1f1f}'
    '.xl th{background:#2b2b2b;color:#c8c8c8;box-shadow:inset -1px -1px 0 #444}'
    '.pestanas{background:#2b2b2b;border-top-color:#444}'
    '.pestanas label{color:#c8c8c8;border-right-color:#444}'
    '.pestanas label:hover{background:#383838}'
    '.estado{color:#9a9a9a}'
)


def _css_oscuro(reglas, prefijo):
    """Antepone `prefijo` a cada selector de las reglas (sin anidar @media)."""
    salida = []
    for selectores, cuerpo in re.findall(r'([^{}]+)\{([^{}]*)\}', reglas):
        salida.append(','.join(f'{prefijo} {s.strip()}' for s in selectores.split(',')) + '{' + cuerpo + '}')
    return ''.join(salida)


def _pagina_libro(titulo, hojas, activa=0, tema=None):
    """hojas: [(nombre, html, aviso)]. Una sola hoja visible a la vez; pestañas abajo como en Excel.

    tema: 'oscuro', 'claro' o None (sigue al sistema). Solo cambia encabezados y pestañas.
    """
    estilos_celdas = ''.join(h[3] for h in hojas if len(h) > 3)
    activa = activa if 0 <= activa < len(hojas) else 0
    radios, paneles, pestanas, reglas_sel, reglas_act = [], [], [], [], []
    for i, hoja in enumerate(hojas, 1):
        nombre, contenido, aviso = hoja[0], hoja[1], hoja[2]
        marcado = ' checked' if i - 1 == activa else ''
        radios.append(f'<input class="sel" type="radio" name="hoja" id="h{i}"{marcado}>')
        paneles.append(f'<section class="panel" id="p{i}" aria-label="{escape(nombre)}">{contenido}</section>')
        titulo_aviso = f' title="{escape(aviso)}"' if aviso else ''
        pestanas.append(f'<label for="h{i}"{titulo_aviso}>{escape(nombre)}</label>')
        reglas_sel.append(f'#h{i}:checked~.libro #p{i}')
        reglas_act.append(f'#h{i}:checked~.pestanas label[for=h{i}]')
    foco = ','.join(f'#h{i}:focus-visible~.pestanas label[for=h{i}]' for i in range(1, len(hojas) + 1))
    avisos = [f'{h[0]}: {h[2]}' for h in hojas if h[2]]
    estado = 'Solo lectura · valores guardados en el archivo'
    if avisos:
        estado += ' · ' + '; '.join(avisos)
    estilos = (
        _CSS_LIBRO
        + ','.join(reglas_sel) + '{display:block}'
        + ','.join(reglas_act) + '{background:#fff;color:#107c41;font-weight:600;box-shadow:inset 0 -3px 0 #107c41}'
        + (foco + '{outline:2px solid #107c41;outline-offset:-4px}' if foco else '')
    )
    oscuro = _CSS_LIBRO_OSCURO + ','.join(reglas_act) + '{background:#1f1f1f;color:#5fd38d;box-shadow:inset 0 -3px 0 #5fd38d}'
    if tema == 'oscuro':
        estilos += _css_oscuro(oscuro, 'html.oscuro')
        clase = 'oscuro'
    elif tema == 'claro':
        clase = ''
    else:
        estilos += '@media (prefers-color-scheme:dark){' + oscuro + '}'
        clase = ''
    estilos += estilos_celdas
    cuerpo = (
        ''.join(radios)
        + f'<main class="libro">{"".join(paneles)}</main>'
        + f'<nav class="pestanas" aria-label="Hojas del libro">{"".join(pestanas)}'
        + f'<span class="estado">{escape(estado)}</span></nav>'
    )
    return _pagina(titulo, cuerpo, estilos, clase)


_COLOR = re.compile(r'[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8}')
_ALINEACION = {'center': 'center', 'centerContinuous': 'center', 'right': 'right', 'justify': 'justify',
               'left': 'left', 'distributed': 'justify', 'fill': 'left'}
_BORDES = {
    'thin': '1px solid', 'medium': '2px solid', 'thick': '3px solid', 'double': '3px double',
    'hair': '1px dotted', 'dotted': '1px dotted', 'dashed': '1px dashed', 'dashDot': '1px dashed',
    'dashDotDot': '1px dotted', 'mediumDashed': '2px dashed', 'mediumDashDot': '2px dashed',
    'mediumDashDotDot': '2px dashed', 'slantDashDot': '2px dashed',
}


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
    """Aclara (tinte > 0) u oscurece (tinte < 0) un color como Excel: sobre la luminosidad en HLS."""
    import colorsys
    r, g, b = (int(valor[i:i + 2], 16) / 255 for i in (0, 2, 4))
    h, luz, sat = colorsys.rgb_to_hls(r, g, b)
    luz = luz * (1 + tinte) if tinte < 0 else luz * (1 - tinte) + tinte
    canales = colorsys.hls_to_rgb(h, max(0.0, min(1.0, luz)), sat)
    return ''.join(f'{max(0, min(255, round(c * 255))):02X}' for c in canales)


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
    """CSS de una celda de openpyxl: fuente, relleno, alineación, sangría, ajuste de texto y bordes."""
    css = []
    fuente = c.font
    if fuente is not None:
        if fuente.b:
            css.append('font-weight:700')
        if fuente.i:
            css.append('font-style:italic')
        decoracion = []
        if fuente.u and fuente.u != 'none':
            decoracion.append('underline')
        if fuente.strike:
            decoracion.append('line-through')
        if decoracion:
            css.append('text-decoration:' + ' '.join(decoracion))
        color = _color_xlsx(fuente.color, tema)
        if color and color != '#000000':
            css.append(f'color:{color}')
        if fuente.sz:
            tamano = min(max(float(fuente.sz), 6), 40)
            if tamano != 11:
                css.append(f'font-size:{tamano:g}pt')
    relleno = c.fill
    if relleno is not None and relleno.fill_type == 'solid':
        color = _color_xlsx(relleno.fgColor, tema)
        if color and color != '#FFFFFF':
            css.append(f'background:{color}')
    alineacion = c.alignment
    horizontal = None
    if alineacion is not None:
        horizontal = alineacion.horizontal
        if horizontal in _ALINEACION:
            css.append(f'text-align:{_ALINEACION[horizontal]}')
        elif horizontal in (None, 'general') and isinstance(c.value, (int, float)) and not isinstance(c.value, bool):
            css.append('text-align:right')  # Excel alinea los números a la derecha
        elif horizontal in (None, 'general') and isinstance(c.value, bool):
            css.append('text-align:center')
        elif horizontal in (None, 'general') and isinstance(c.value, (datetime.date, datetime.time)):
            css.append('text-align:right')
        if alineacion.vertical == 'center':
            css.append('vertical-align:middle')
        elif alineacion.vertical == 'top':
            css.append('vertical-align:top')
        if alineacion.indent:
            sangria = 3 + int(min(alineacion.indent, 15)) * 9
            lado = 'right' if horizontal == 'right' else 'left'
            css.append(f'padding-{lado}:{sangria}px')
        if alineacion.wrap_text:
            css.append('white-space:pre-wrap;overflow-wrap:anywhere')
        giro = alineacion.textRotation or 0
        if 1 <= giro <= 90 or giro == 255:  # texto girado hacia arriba (o apilado)
            css.append('writing-mode:vertical-rl;transform:rotate(180deg)')
        elif 91 <= giro <= 180:  # girado hacia abajo
            css.append('writing-mode:vertical-rl')
    borde = c.border
    if borde is not None:
        for lado in ('left', 'right', 'top', 'bottom'):
            linea = getattr(borde, lado, None)
            estilo = _BORDES.get(getattr(linea, 'style', None) or '')
            if estilo:
                color = _color_xlsx(linea.color, tema) or '#000000'
                css.append(f'border-{lado}:{estilo} {color}')
    return ';'.join(css)


def _acento_estilo(nombre, tema):
    """Familia ('Light', 'Medium', 'Dark') y color de acento de un estilo de tabla o de tabla dinámica."""
    m = re.match(r'(?:Pivot|Table)Style(Light|Medium|Dark)(\d+)$', nombre or '')
    if not m:
        return None, ''
    indice = (int(m.group(2)) - 1) % 7  # 0 = gris/negro, 1-6 = énfasis 1-6 del tema
    color = tema[3 + indice] if indice else '000000'
    return m.group(1), color


def _formato_tablas(hoja, tema):
    """CSS que Excel pinta por el estilo de las tablas y tablas dinámicas (no está guardado en cada celda).

    Devuelve {(fila, col): (css, marca)}. En las tablas dinámicas sigue las filas del archivo (rowItems):
    encabezado con filtros, subtotales por nivel con relleno y ⊟, total general en negrita.
    """
    from openpyxl.utils.cell import range_boundaries
    formato = {}

    def poner(f, c, css, marca=''):
        previo = formato.get((f, c), ('', ''))
        formato[(f, c)] = (';'.join(x for x in (previo[0], css) if x), marca or previo[1])

    for tabla in getattr(hoja, 'tables', {}).values():
        try:
            c1, f1, c2, f2 = range_boundaries(tabla.ref)
            info = tabla.tableStyleInfo
            familia, acento = _acento_estilo(info.name if info else '', tema)
            if not familia:
                continue
            cabeceras = 1 if tabla.headerRowCount is None else int(tabla.headerRowCount)
            totales = int(tabla.totalsRowCount or 0)
            claro = '#' + _aplicar_tinte(acento, 0.8)
            for c in range(c1, c2 + 1):
                for f in range(f1, f1 + cabeceras):
                    if familia == 'Light':
                        poner(f, c, f'font-weight:700;border-bottom:1px solid #{acento}',
                              'filtro' if tabla.autoFilter is not None else '')
                    else:
                        poner(f, c, f'background:#{acento};color:#FFFFFF;font-weight:700',
                              'filtro' if tabla.autoFilter is not None else '')
                if info.showRowStripes:
                    for f in range(f1 + cabeceras, f2 - totales + 1):
                        if (f - f1 - cabeceras) % 2 == 0:
                            poner(f, c, f'background:{claro}')
                for f in range(f2 - totales + 1, f2 + 1):
                    poner(f, c, f'font-weight:700;border-top:3px double #{acento}')
        except Exception:
            continue

    for dinamica in getattr(hoja, '_pivots', []):
        try:
            c1, f1, c2, f2 = range_boundaries(dinamica.location.ref)
            info = dinamica.pivotTableStyleInfo
            familia, acento = _acento_estilo(info.name if info else '', tema)
            if not familia:
                continue
            ubic = dinamica.location
            primera_dato = f1 + int(ubic.firstDataRow or 0)
            cols_etiqueta = max(int(ubic.firstDataCol or 0), 1)
            niveles = len(dinamica.rowFields or [])
            medio = '#' + _aplicar_tinte(acento, 0.4)
            claro = '#' + _aplicar_tinte(acento, 0.8)
            oscuro = _aplicar_tinte(acento, -0.25)
            # Encabezado: fila de los nombres de campo (con su filtro) y la de las columnas si hay.
            for f in range(f1, primera_dato):
                ultima = f == primera_dato - 1
                for c in range(c1, c2 + 1):
                    if familia == 'Light':
                        css = f'font-weight:700;border-bottom:1px solid #{acento}' if ultima else 'font-weight:700'
                        css += f';background:{claro}'
                    else:
                        css = f'background:#{oscuro};color:#FFFFFF'
                    marca = ''
                    if (ultima and c < c1 + cols_etiqueta and dinamica.showHeaders is not False
                            and getattr(hoja._cells.get((f, c)), 'value', None) not in (None, '')):
                        marca = 'filtro'
                    poner(f, c, css, marca)
            compacta = cols_etiqueta == 1 and niveles > 1
            for i, item in enumerate(dinamica.rowItems or []):
                f = primera_dato + i
                if f > f2:
                    break
                tipo = item.t or 'data'
                if tipo == 'blank':
                    continue
                nivel = int(item.r or 0) + max(len(item.x or []), 1) - 1
                # Columna donde está el rótulo del elemento (en forma tabular/esquema, una por campo).
                inicio = c1
                for c in range(c1, c1 + cols_etiqueta):
                    if getattr(hoja._cells.get((f, c)), 'value', None) not in (None, ''):
                        inicio = c
                        break
                if tipo == 'grand':
                    css = (f'font-weight:700;border-top:1px solid #{acento};background:{claro}'
                           if familia == 'Light' else f'font-weight:700;background:{medio}')
                    for c in range(c1, c2 + 1):
                        poner(f, c, css)
                    continue
                if compacta and nivel:
                    poner(f, c1, f'padding-left:{3 + 12 * nivel}px')
                if nivel >= niveles - 1:
                    continue  # último nivel: filas de detalle sin relleno
                if familia == 'Light':
                    css = f'font-weight:700;border-bottom:1px solid {medio}' if nivel == 0 else ''
                elif nivel == 0:
                    css = f'background:{medio};color:#FFFFFF' if familia == 'Dark' else f'background:{medio}'
                elif nivel == 1:
                    css = f'background:{claro};border-bottom:1px solid #{acento}'
                else:
                    css = ''
                for c in range(inicio, c2 + 1):
                    if css:
                        poner(f, c, css)
                if tipo == 'data' and dinamica.showDrill is not False:
                    poner(f, inicio, '', 'abre')
        except Exception:
            continue
    return formato


def _hoja_xlsx(hoja, tema, estilos):
    """Hoja de openpyxl (modo completo) con celdas combinadas, anchos, altos, ocultas y estilos.

    Devuelve (html, aviso) o (None, '') si la hoja está vacía.
    """
    ult_fila = ult_col = 0
    for (f, c), cel in hoja._cells.items():
        if cel.value is not None and str(cel.value).strip() != '':
            ult_fila, ult_col = max(ult_fila, f), max(ult_col, c)
    if not ult_fila:
        return None, ''
    combinadas = [(r.min_row, r.min_col, r.max_row, r.max_col) for r in hoja.merged_cells.ranges]
    for f1, c1, f2, c2 in combinadas:  # una celda combinada con texto llega hasta su borde
        if (f1, c1) in hoja._cells and hoja._cells[(f1, c1)].value not in (None, ''):
            ult_fila, ult_col = max(ult_fila, f2), max(ult_col, c2)
    formato_tablas = _formato_tablas(hoja, tema)
    for f, c in formato_tablas:  # el estilo de una tabla dinámica cubre también sus celdas vacías
        ult_fila, ult_col = max(ult_fila, f), max(ult_col, c)
    ocultas_col, anchos_col = set(), {}
    defecto = hoja.sheet_format.defaultColWidth or (
        (hoja.sheet_format.baseColWidth or 8) + 0.43 if hoja.sheet_format.baseColWidth else 8.43)
    for dim in hoja.column_dimensions.values():
        if not dim.min or not dim.max:
            continue
        for c in range(dim.min, min(dim.max, ult_col + 40) + 1):
            if dim.hidden:
                ocultas_col.add(c)
            if dim.customWidth or dim.width:
                anchos_col[c] = dim.width
    filas_ocultas = {f for f, d in hoja.row_dimensions.items() if d.hidden}
    columnas = [c for c in range(1, ult_col + 1) if c not in ocultas_col][:MAX_COLUMNAS]
    max_filas = min(MAX_FILAS, max(MAX_CELDAS // max(len(columnas), 1), 50))
    filas_todas = [f for f in range(1, ult_fila + 1) if f not in filas_ocultas]
    filas = filas_todas[:max_filas]
    aviso = ''
    if len(filas_todas) > len(filas):
        aviso = f'se muestran las primeras {len(filas)} de {len(filas_todas)} filas'
    if len(columnas) == MAX_COLUMNAS and ult_col > columnas[-1]:
        aviso = (aviso + ', ' if aviso else 'se muestran ') + f'las primeras {MAX_COLUMNAS} columnas'
    if not aviso:  # la cuadrícula sigue un poco más allá de los datos, como en Excel
        _ampliar(columnas, ult_col, 26, 3, lambda c: c in ocultas_col)
        _ampliar(filas, ult_fila, 50, 5, lambda f: f in filas_ocultas)
    anchos = {c: _px_columna(anchos_col.get(c, defecto)) for c in columnas}
    alto_defecto = hoja.sheet_format.defaultRowHeight
    altos = {}
    for f in filas:
        dim = hoja.row_dimensions.get(f) if f in hoja.row_dimensions else None
        if dim is not None and dim.ht:
            altos[f] = _px_fila(dim.ht)
        elif alto_defecto and abs(float(alto_defecto) - 15) > 0.5:
            altos[f] = _px_fila(alto_defecto)

    def celda(f, c):
        cel = hoja._cells.get((f, c))
        extra, marca = formato_tablas.get((f, c), ('', ''))
        if cel is None:
            return Celda('', extra, False, marca) if (extra or marca) else _VACIA
        css = ';'.join(x for x in (extra, _estilo_xlsx(cel, tema)) if x)
        alin = cel.alignment
        desborda = isinstance(cel.value, str) and not (alin is not None and (
            alin.wrap_text or alin.horizontal not in (None, 'general', 'left') or alin.textRotation))
        return Celda(_texto_celda(cel.value, cel.number_format), css, desborda, marca)

    cuadricula = getattr(hoja.sheet_view, 'showGridLines', None) is not False
    return _tabla_hoja(filas, columnas, celda, combinadas, anchos, estilos, altos, cuadricula), aviso


# Sobre este peso openpyxl en modo completo usaría demasiada memoria: se lee en modo de solo lectura (sin formato).
LIMITE_XLSX_CON_FORMATO = 4 * 1024 * 1024


def _hojas_xlsx(datos):
    """[(nombre, html, aviso, css)] de las hojas visibles y el índice de la hoja activa."""
    from openpyxl import load_workbook
    con_formato = len(datos) <= LIMITE_XLSX_CON_FORMATO
    libro = load_workbook(io.BytesIO(datos), read_only=not con_formato, data_only=True)
    tema = _tema_xlsx(libro) if con_formato else _TEMA_OFFICE
    estilos = _Estilos()
    hojas, activa = [], 0
    try:
        indice_activa = libro.index(libro.active) if libro.active is not None else 0
    except Exception:
        indice_activa = 0
    for indice, hoja in enumerate(libro.worksheets):
        if getattr(hoja, 'sheet_state', 'visible') != 'visible':
            continue
        if indice == indice_activa:
            activa = len(hojas)
        if con_formato:
            contenido, aviso = _hoja_xlsx(hoja, tema, estilos)
        else:
            filas = [[_texto_celda(v) for v in fila[:MAX_COLUMNAS]]
                     for _, fila in zip(range(MAX_FILAS), hoja.iter_rows(values_only=True))]
            contenido, aviso = _hoja_simple(filas, estilos), ''
        hojas.append([hoja.title, contenido or '<p class="vacia">Hoja vacía.</p>', aviso])
    libro.close()
    if hojas:
        hojas[0].append(estilos.css())
    return hojas, activa


def _hoja_simple(filas, estilos):
    """Hoja sin formato: todas las filas con el mismo número de columnas, sin las vacías del final."""
    ult_col = max((max((i + 1 for i, v in enumerate(fila) if v.strip()), default=0) for fila in filas), default=0)
    while filas and not any(v.strip() for v in filas[-1]):
        filas.pop()
    if not ult_col or not filas:
        return None
    rejilla = [(fila + [''] * ult_col)[:ult_col] for fila in filas]

    def celda(f, c):
        texto = rejilla[f - 1][c - 1] if f <= len(rejilla) and c <= ult_col else ''
        return Celda(texto, '', bool(texto)) if texto else _VACIA

    columnas = _ampliar(list(range(1, ult_col + 1)), ult_col, 26, 3)
    filas_idx = _ampliar(list(range(1, len(rejilla) + 1)), len(rejilla), 50, 5)
    return _tabla_hoja(filas_idx, columnas, celda, [], {c: _px_columna(None) for c in columnas}, estilos)


def _hojas_xls(datos):
    import xlrd
    try:
        libro = xlrd.open_workbook(file_contents=datos, formatting_info=True)
        con_formato = True
    except Exception:  # algunos .xls no traen formato legible: se muestra solo el contenido
        libro = xlrd.open_workbook(file_contents=datos)
        con_formato = False
    estilos = _Estilos()
    hojas = []
    for hoja in libro.sheets():
        if getattr(hoja, 'visibility', 0) != 0:
            continue
        contenido, aviso = _hoja_xls(libro, hoja, con_formato, estilos)
        hojas.append([hoja.name, contenido or '<p class="vacia">Hoja vacía.</p>', aviso])
    if hojas:
        hojas[0].append(estilos.css())
    return hojas, 0


_BORDES_XLS = {1: '1px solid', 2: '2px solid', 3: '1px dashed', 4: '1px dotted', 5: '3px solid', 6: '3px double',
               7: '1px dotted', 8: '2px dashed', 9: '1px dashed', 10: '2px dashed', 11: '1px dotted',
               12: '2px dashed', 13: '2px dashed'}


def _hoja_xls(libro, hoja, con_formato, estilos):
    import xlrd
    ult_fila = ult_col = 0
    for f in range(hoja.nrows):
        for c, v in enumerate(hoja.row_values(f)):
            if str(v).strip() != '':
                ult_fila, ult_col = max(ult_fila, f + 1), max(ult_col, c + 1)
    if not ult_fila:
        return None, ''
    # xlrd: rangos (f1, f2, c1, c2) con el final excluido y base 0; aquí todo pasa a base 1 inclusiva.
    combinadas = [(f1 + 1, c1 + 1, f2, c2) for f1, f2, c1, c2 in (hoja.merged_cells if con_formato else [])]

    def col_oculta(c):
        return con_formato and c - 1 in hoja.colinfo_map and hoja.colinfo_map[c - 1].hidden

    def fila_oculta(f):
        return con_formato and f - 1 in hoja.rowinfo_map and hoja.rowinfo_map[f - 1].hidden

    columnas = [c for c in range(1, ult_col + 1) if not col_oculta(c)][:MAX_COLUMNAS]
    max_filas = min(MAX_FILAS, max(MAX_CELDAS // max(len(columnas), 1), 50))
    filas_todas = [f for f in range(1, ult_fila + 1) if not fila_oculta(f)]
    filas = filas_todas[:max_filas]
    aviso = f'se muestran las primeras {len(filas)} de {len(filas_todas)} filas' if len(filas_todas) > len(filas) else ''
    if not aviso:
        _ampliar(columnas, ult_col, 26, 3, col_oculta)
        _ampliar(filas, ult_fila, 50, 5, fila_oculta)
    anchos = {c: _px_columna(hoja.colinfo_map[c - 1].width / 256 if con_formato and c - 1 in hoja.colinfo_map else None)
              for c in columnas}
    altos = {}
    if con_formato:
        for f in filas:
            info = hoja.rowinfo_map.get(f - 1)
            if info is not None and getattr(info, 'height', 0) and abs(info.height / 20 - 15) > 0.5:
                altos[f] = _px_fila(info.height / 20)

    def color(indice):
        rgb = libro.colour_map.get(indice) if con_formato else None
        return '#%02X%02X%02X' % tuple(int(x) for x in rgb) if rgb else ''

    def celda(f, c):
        if f > hoja.nrows or c > hoja.row_len(f - 1):
            return _VACIA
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
        numero = cel.ctype in (xlrd.XL_CELL_NUMBER, xlrd.XL_CELL_DATE)
        if not con_formato:
            return Celda(texto, 'text-align:right' if numero else '', cel.ctype == xlrd.XL_CELL_TEXT)
        css, desborda = [], False
        try:
            xf = libro.xf_list[cel.xf_index]
            fuente = libro.font_list[xf.font_index]
            if fuente.bold:
                css.append('font-weight:700')
            if fuente.italic:
                css.append('font-style:italic')
            if fuente.underline_type:
                css.append('text-decoration:underline')
            color_texto = color(fuente.colour_index)
            if color_texto and color_texto != '#000000':
                css.append(f'color:{color_texto}')
            if fuente.height and abs(fuente.height / 20 - 11) > 0.1:
                css.append(f'font-size:{min(max(fuente.height / 20, 6), 40):g}pt')
            alin = {1: 'left', 2: 'center', 3: 'right', 5: 'justify', 6: 'center'}.get(xf.alignment.hor_align)
            if alin:
                css.append(f'text-align:{alin}')
            elif numero:
                css.append('text-align:right')
            if xf.alignment.vert_align == 1:
                css.append('vertical-align:middle')
            elif xf.alignment.vert_align == 0:
                css.append('vertical-align:top')
            if xf.alignment.indent_level:
                css.append(f'padding-left:{3 + min(xf.alignment.indent_level, 15) * 9}px')
            if xf.alignment.text_wrapped:
                css.append('white-space:pre-wrap;overflow-wrap:anywhere')
            if xf.background.fill_pattern == 1:
                fondo = color(xf.background.pattern_colour_index)
                if fondo and fondo != '#FFFFFF':
                    css.append(f'background:{fondo}')
            b = xf.border
            for lado in ('left', 'right', 'top', 'bottom'):
                estilo = _BORDES_XLS.get(getattr(b, f'{lado}_line_style', 0))
                if estilo:
                    css.append(f'border-{lado}:{estilo} {color(getattr(b, f"{lado}_colour_index", 8)) or "#000000"}')
            desborda = (cel.ctype == xlrd.XL_CELL_TEXT and not xf.alignment.text_wrapped
                        and xf.alignment.hor_align in (0, 1) and not xf.alignment.rotation)
        except Exception:
            pass
        return Celda(texto, ';'.join(css), desborda)

    return _tabla_hoja(filas, columnas, celda, combinadas, anchos, estilos, altos), aviso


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


def html_de(datos, nombre, tema=None):
    """HTML de la vista previa, o None si el formato no se puede leer.

    tema ('oscuro'/'claro'/None) solo cambia la cuadrícula y las pestañas de una hoja de cálculo;
    las celdas se ven siempre sobre blanco, como en Excel.
    """
    extension = os.path.splitext(nombre or '')[1].lstrip('.').lower()
    try:
        if extension in ('xlsx', 'xlsm', 'xls'):
            hojas, activa = _hojas_xls(datos) if extension == 'xls' else _hojas_xlsx(datos)
            if not hojas:
                return _pagina(nombre, '<p class="nota">El libro no tiene hojas visibles.</p>')
            return _pagina_libro(nombre, hojas, activa, tema)
        if extension == 'docx':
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
    html = re.sub(r'<(style|title|thead)\b.*?</\1>', ' ', html, flags=re.S | re.I)
    # Hojas de cálculo: sin los números de fila ni el aviso de la barra de pestañas.
    html = re.sub(r'<th scope="row">.*?</th>|<span class="estado">.*?</span>', ' ', html, flags=re.S)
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
