"""Informe tipo Word dentro del sistema (fase 2).

El editor del navegador (TipTap) guarda un documento JSON. Aquí se valida ese
JSON contra una lista blanca, se arma el borrador inicial de cada solicitud y
se convierte a HTML para la vista previa y el PDF.

Los «bloques de datos» (carátula, resultados, fotos, equipos, firmas) solo
guardan su tipo y su referencia; su contenido se dibuja siempre desde lo
registrado, así el informe no puede contradecir los resultados.
"""
import re
from pathlib import Path

from django.conf import settings
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from .informe_compresion import (
    ANEXOS, FORMATO_CARATULA, FORMATO_PROBETA, FRACTURAS, _negocio, _uri, lineas_resultados, notas_informe,
)
from .models import Equipo, FotoEnsayo, Proyecto, ResultadoEnsayo, SesionEnsayo
from .textos_informe import notas_items
from .unidades import fc_en_unidad, porcentaje_en_unidad

# --- Bloques de datos ---------------------------------------------------------

BLOQUE_CARATULA = 'caratula'
BLOQUE_RESULTADOS = 'resultados'
BLOQUE_FOTOS = 'fotos'
BLOQUE_EQUIPOS = 'equipos'
BLOQUE_FIRMAS = 'firmas'
BLOQUE_NOTAS = 'notas'
TIPOS_BLOQUE = {
    BLOQUE_CARATULA: 'Datos del cliente y del ensayo',
    BLOQUE_RESULTADOS: 'Resultados',
    BLOQUE_FOTOS: 'Registro fotográfico',
    BLOQUE_EQUIPOS: 'Equipos y condiciones ambientales',
    BLOQUE_NOTAS: 'Notas del laboratorio',
    BLOQUE_FIRMAS: 'Firmas',
}
# Bloques que llevan una línea de la solicitud como referencia.
BLOQUES_POR_LINEA = (BLOQUE_RESULTADOS, BLOQUE_FOTOS)
# Bloques que quien tiene PERMISO_EDITAR_DATOS puede convertir en texto
# editable. Fotos y firmas nunca: las imágenes y la firma salen del sistema.
BLOQUES_CONVERTIBLES = (BLOQUE_CARATULA, BLOQUE_RESULTADOS, BLOQUE_EQUIPOS, BLOQUE_NOTAS)
PERMISO_EDITAR_DATOS = 'informes.editar_datos'

ETIQUETAS_EQUIPO = {'prensa': 'Prensa', 'balanza': 'Balanza', 'vernier': 'Vernier',
                    'termohigrometro': 'Termohigrómetro', 'cuna': 'Cuña', 'escuadra': 'Escuadra'}

MODO_WEB = 'web'
MODO_PDF = 'pdf'


def _num(valor, decimales=2, miles=False):
    """Número como en el formato del laboratorio: coma decimal y espacio de miles («8 171,30»)."""
    if valor is None or valor == '':
        return '-'
    try:
        texto = f"{float(valor):,.{decimales}f}"
    except (TypeError, ValueError):
        return str(valor)
    texto = texto.replace(',', ' ' if miles else '').replace('.', ',')
    return texto


def clave_bloque(tipo, ref=''):
    return f"{tipo}:{ref}" if ref else tipo


def _bloque(tipo, ref=''):
    return {'type': 'bloqueDatos', 'attrs': {'tipo': tipo, 'ref': str(ref) if ref else ''}}


def _titulo(nivel, texto):
    return {'type': 'heading', 'attrs': {'level': nivel}, 'content': [{'type': 'text', 'text': texto}]}


def _parrafo(texto=''):
    nodo = {'type': 'paragraph'}
    if texto:
        nodo['content'] = [{'type': 'text', 'text': texto}]
    return nodo


def _hay_sesiones(lineas):
    return any(getattr(d, 'resultado', None) and d.resultado.sesion_id for d in lineas)


def documento_inicial(solicitud):
    """Borrador con la estructura del informe del laboratorio (VCF-LAB-FOR-064): la carátula con
    notas, anexos, QR y firma en la primera hoja, y después una hoja por ensayo (FOR-039)."""
    lineas = list(lineas_resultados(solicitud))
    contenido = [_bloque(BLOQUE_CARATULA), _bloque(BLOQUE_NOTAS), _bloque(BLOQUE_FIRMAS)]
    for d in lineas:
        contenido.append(_bloque(BLOQUE_RESULTADOS, d.pk))
    return {'type': 'doc', 'content': contenido}


def bloques_disponibles(solicitud, lineas=None):
    """Bloques que se pueden insertar desde el menú, en orden."""
    lineas = list(lineas_resultados(solicitud)) if lineas is None else lineas
    lista = [{'tipo': BLOQUE_CARATULA, 'ref': '', 'titulo': TIPOS_BLOQUE[BLOQUE_CARATULA]}]
    for d in lineas:
        for tipo in BLOQUES_POR_LINEA:
            lista.append({
                'tipo': tipo, 'ref': str(d.pk),
                'titulo': f"{TIPOS_BLOQUE[tipo]} · {d.muestra.codigo_laboratorio}",
            })
    if _hay_sesiones(lineas):
        lista.append({'tipo': BLOQUE_EQUIPOS, 'ref': '', 'titulo': TIPOS_BLOQUE[BLOQUE_EQUIPOS]})
    lista.append({'tipo': BLOQUE_NOTAS, 'ref': '', 'titulo': TIPOS_BLOQUE[BLOQUE_NOTAS]})
    lista.append({'tipo': BLOQUE_FIRMAS, 'ref': '', 'titulo': TIPOS_BLOQUE[BLOQUE_FIRMAS]})
    return lista


def bloques_editados(doc):
    """{clave: contenido} de los bloques que se convirtieron en texto editable."""
    editados = {}

    def recorrer(nodo):
        if nodo.get('type') == 'bloqueEditado':
            attrs = nodo.get('attrs') or {}
            editados[clave_bloque(attrs.get('tipo', ''), attrs.get('ref', ''))] = nodo.get('content') or []
            return
        for hijo in nodo.get('content') or []:
            recorrer(hijo)

    recorrer(doc or {})
    return editados


def bloques_usados(doc):
    """Claves de los bloques de datos que hay en el documento (también los
    convertidos en texto editable, que cuentan como presentes)."""
    claves = []

    def recorrer(nodo):
        if nodo.get('type') in ('bloqueDatos', 'bloqueEditado'):
            attrs = nodo.get('attrs') or {}
            claves.append(clave_bloque(attrs.get('tipo', ''), attrs.get('ref', '')))
        for hijo in nodo.get('content') or []:
            recorrer(hijo)

    recorrer(doc)
    return claves


def bloques_faltantes(doc, solicitud, lineas=None):
    """Bloques obligatorios que no están: carátula, resultados de cada línea y firmas."""
    lineas = list(lineas_resultados(solicitud)) if lineas is None else lineas
    usados = set(bloques_usados(doc))
    faltan = []
    if BLOQUE_CARATULA not in usados:
        faltan.append(TIPOS_BLOQUE[BLOQUE_CARATULA])
    for d in lineas:
        if clave_bloque(BLOQUE_RESULTADOS, d.pk) not in usados:
            faltan.append(f"Resultados de {d.muestra.codigo_laboratorio}")
    if BLOQUE_FIRMAS not in usados:
        faltan.append(TIPOS_BLOQUE[BLOQUE_FIRMAS])
    return faltan


# --- Validación del JSON que llega del navegador ------------------------------

class DocumentoInvalido(ValueError):
    pass


NODOS_PERMITIDOS = {
    'doc', 'paragraph', 'heading', 'text', 'bulletList', 'orderedList', 'listItem',
    'table', 'tableRow', 'tableHeader', 'tableCell', 'hardBreak', 'horizontalRule', 'bloqueDatos',
    'bloqueEditado',
}
MARCAS_PERMITIDAS = {'bold', 'italic', 'underline', 'strike'}
ALINEACIONES = {'left', 'center', 'right', 'justify'}
MAX_NODOS = 20000
MAX_PROFUNDIDAD = 40
MAX_TEXTO = 20000


def _entero(valor, minimo, maximo, defecto):
    try:
        valor = int(valor)
    except (TypeError, ValueError):
        return defecto
    return min(max(valor, minimo), maximo)


def validar_contenido(doc):
    """Devuelve una copia limpia del documento o lanza DocumentoInvalido.

    Solo pasan los nodos, marcas y atributos que el renderizador conoce; el
    resto se descarta. Así el HTML del PDF nunca lleva nada que no hayamos
    escrito nosotros.
    """
    if not isinstance(doc, dict) or doc.get('type') != 'doc':
        raise DocumentoInvalido("El documento no tiene el formato del editor.")
    contador = [0]

    def limpiar(nodo, profundidad):
        if not isinstance(nodo, dict):
            return None
        tipo = nodo.get('type')
        if tipo not in NODOS_PERMITIDOS:
            return None
        contador[0] += 1
        if contador[0] > MAX_NODOS or profundidad > MAX_PROFUNDIDAD:
            raise DocumentoInvalido("El documento es demasiado grande.")
        limpio = {'type': tipo}
        attrs = nodo.get('attrs') if isinstance(nodo.get('attrs'), dict) else {}
        if tipo == 'text':
            texto = nodo.get('text')
            if not isinstance(texto, str) or not texto:
                return None
            limpio['text'] = texto[:MAX_TEXTO]
            marcas = [
                {'type': m['type']} for m in (nodo.get('marks') or [])
                if isinstance(m, dict) and m.get('type') in MARCAS_PERMITIDAS
            ]
            if marcas:
                limpio['marks'] = marcas
            return limpio
        if tipo == 'heading':
            limpio['attrs'] = {'level': _entero(attrs.get('level'), 1, 3, 2)}
        if tipo in ('paragraph', 'heading') and attrs.get('textAlign') in ALINEACIONES:
            limpio.setdefault('attrs', {})['textAlign'] = attrs['textAlign']
        if tipo == 'orderedList':
            limpio['attrs'] = {'start': _entero(attrs.get('start'), 1, 9999, 1)}
        if tipo in ('tableCell', 'tableHeader'):
            limpio['attrs'] = {
                'colspan': _entero(attrs.get('colspan'), 1, 20, 1),
                'rowspan': _entero(attrs.get('rowspan'), 1, 50, 1),
            }
        if tipo == 'bloqueDatos':
            bloque = attrs.get('tipo')
            if bloque not in TIPOS_BLOQUE:
                return None
            ref = str(attrs.get('ref') or '')
            if bloque in BLOQUES_POR_LINEA and not ref.isdigit():
                return None
            limpio['attrs'] = {'tipo': bloque, 'ref': ref if bloque in BLOQUES_POR_LINEA else ''}
            return limpio
        if tipo == 'bloqueEditado':
            bloque = attrs.get('tipo')
            ref = str(attrs.get('ref') or '')
            if bloque not in BLOQUES_CONVERTIBLES or profundidad != 1:
                return None
            if bloque in BLOQUES_POR_LINEA and not ref.isdigit():
                return None
            limpio['attrs'] = {'tipo': bloque, 'ref': ref if bloque in BLOQUES_POR_LINEA else ''}
        hijos = []
        for hijo in nodo.get('content') or []:
            h = limpiar(hijo, profundidad + 1)
            if h is not None:
                hijos.append(h)
        if hijos:
            limpio['content'] = hijos
        elif tipo == 'bloqueEditado':
            return None
        return limpio

    return limpiar(doc, 0)


# --- Datos de los bloques -----------------------------------------------------

def _fc_linea(muestra, ensayo, unidad):
    """f'c y % de f'c en la unidad en que el cliente dio el f'c (CA-57.4)."""
    valor, texto_unidad = fc_en_unidad(muestra.fc_diseno, unidad)
    porcentaje = None
    if ensayo is not None:
        porcentaje = porcentaje_en_unidad(ensayo.resistencia_kgcm2, ensayo.resistencia_mpa, muestra.fc_diseno, unidad)
    return {
        'fc_valor': valor, 'fc_unidad': texto_unidad,
        'porcentaje_informe': porcentaje if porcentaje is not None else (ensayo.porcentaje if ensayo else None),
    }


def datos_informe(solicitud, modo=MODO_WEB, informe=None, firmante=None, lineas=None):
    """Lo que dibujan los bloques, leído siempre de la base."""
    cotizacion = solicitud.cotizacion
    cliente = cotizacion.cliente
    recepcion = solicitud.recepcion
    proyecto = Proyecto.objects.filter(cotizacion=cotizacion).only('nombre_proyecto').first()
    lineas = list(lineas_resultados(solicitud)) if lineas is None else lineas

    por_linea = {}
    sesiones = {}
    fechas = set()
    for d in lineas:
        e = getattr(d, 'resultado', None)
        fotos = []
        if e is not None:
            orden = {c: i for i, (c, _) in enumerate(FotoEnsayo.tipos_de(e.plantilla))}
            for f in sorted(e.fotos.all(), key=lambda f: (orden.get(f.tipo, 99), f.pk)):
                src = _uri(f.imagen) if modo == MODO_PDF else reverse('proyectos:foto_compresion', args=[f.pk])
                fotos.append({'src': src, 'etiqueta': f.get_tipo_display(), 'ancho': f.ancho, 'alto': f.alto})
            if e.fecha_ensayo:
                fechas.add(e.fecha_ensayo)
            if e.sesion_id:
                sesiones[e.sesion_id] = e.sesion
        sesion = e.sesion if e is not None and e.sesion_id else None
        por_linea[str(d.pk)] = {
            'detalle': d,
            'muestra': d.muestra,
            'ensayo': e,
            'es_compresion': bool(e and e.plantilla == ResultadoEnsayo.PLANTILLA_COMPRESION),
            'pide_incertidumbre': solicitud.pide_incertidumbre,
            'fotos': fotos,
            'sesion': sesion,
            'equipos': sesion.equipos_usados() if sesion else [],
            'fractura': dict(FRACTURAS).get(e.tipo_fractura) if e is not None and e.tipo_fractura else '',
            'ejecutor': (e.tecnico.nombre_completo if e is not None and e.tecnico_id else ''),
            **_fc_linea(d.muestra, e, solicitud.unidad_fc),
        }
        # Registro fotográfico del formato: lectura del equipo, antes y después del ensayo.
        fotos_por_tipo = {}
        if e is not None:
            for f in e.fotos.all():
                src = _uri(f.imagen) if modo == MODO_PDF else reverse('proyectos:foto_compresion', args=[f.pk])
                fotos_por_tipo.setdefault(f.tipo, {'src': src, 'etiqueta': f.get_tipo_display()})
        if e is not None:
            # Todo ensayo lleva el FOR-009 completo: si los cálculos no se guardaron (ensayos que no son
            # compresión), se calculan aquí con las medidas registradas; si faltan datos, quedan en «-».
            calc = e
            if e.resistencia_kgcm2 is None:
                try:
                    calc = e.calcular()
                except Exception:  # DatosInsuficientes u otros datos incompletos
                    calc = None
            edad = e.edad_dias
            if edad is None and e.edad_horas is None and e.fecha_ensayo and d.muestra.fecha_fabricacion:
                edad = (e.fecha_ensayo - d.muestra.fecha_fabricacion).days
            por_linea[str(d.pk)]['edad'] = edad
            por_linea[str(d.pk)]['edad_horas'] = e.edad_horas  # HU-LIMS-50: menos de 3 días se informa en horas
            por_linea[str(d.pk)]['v'] = {
                'masa': _num(e.masa_g, 0, True), 'd1': _num(e.d1), 'd2': _num(e.d2),
                'l1': _num(e.l1), 'l2': _num(e.l2), 'l3': _num(e.l3),
                'diametro': _num(getattr(calc, 'diametro_prom', None)), 'longitud': _num(getattr(calc, 'longitud_prom', None)),
                'area': _num(getattr(calc, 'area', None), 2, True), 'ld': _num(getattr(calc, 'relacion_ld', None)),
                'factor': _num(getattr(calc, 'factor', None)), 'carga': _num(e.carga_kn),
                'mpa': _num(getattr(calc, 'resistencia_mpa', None), 1), 'kgcm2': _num(getattr(calc, 'resistencia_kgcm2', None), 1),
                'porcentaje': _num(porcentaje_en_unidad(
                    getattr(calc, 'resistencia_kgcm2', None), getattr(calc, 'resistencia_mpa', None),
                    d.muestra.fc_diseno, solicitud.unidad_fc), 0),
                'densidad': _num(getattr(calc, 'densidad', None), 0, True),
            }
        if sesion is not None:
            por_linea[str(d.pk)]['amb'] = {
                # HU-LIMS-51: T y HR corregidas con el certificado del termohigrómetro.
                't_ini': _num(sesion.t_inicial_informe), 't_fin': _num(sesion.t_final_informe),
                'hr_ini': _num(sesion.hr_inicial_informe), 'hr_fin': _num(sesion.hr_final_informe),
            }
            # Equipamiento del formato FOR-039, en su orden: Prensa, Balanza, Vernier, Termohigrómetro, Cuña, Escuadra.
            nombres = dict(Equipo.TIPOS)
            por_linea[str(d.pk)]['equipos_formato'] = [
                (nombres.get(tipo, campo), getattr(sesion, campo).codigo if getattr(sesion, campo, None) else '-')
                for campo, tipo in SesionEnsayo.EQUIPOS
            ]
        por_linea[str(d.pk)].update({
            'foto_carga': fotos_por_tipo.get(FotoEnsayo.TIPO_CARGA),
            'fotos_antes': [fotos_por_tipo[t] for t in (FotoEnsayo.TIPO_ANTES, FotoEnsayo.TIPO_ANTES_PIZARRA) if t in fotos_por_tipo],
            'fotos_despues': [fotos_por_tipo[t] for t in (FotoEnsayo.TIPO_DESPUES, FotoEnsayo.TIPO_DESPUES_PIZARRA) if t in fotos_por_tipo],
        })

    total_lineas = len(por_linea)
    for n, linea in enumerate(por_linea.values(), 1):
        linea['n'] = n
        linea['pagina'] = f"{n:02d} de {total_lineas:02d}"

    etiquetas = ETIQUETAS_EQUIPO
    metodos = {}
    for d in lineas:
        clave = (d.descripcion_ensayo or d.norma, d.norma)
        metodos[clave] = metodos.get(clave, 0) + 1
    negocio = _negocio()
    direccion = (
        f"{negocio.direccion_calle} - {negocio.direccion_localidad}" if negocio else "Jr. Los Topacios 440 - Cajamarca"
    )
    equipos = []
    for s in sorted(sesiones.values(), key=lambda s: (s.fecha, s.pk)):
        equipos.append({
            'sesion': s,
            'tecnico': s.tecnico.nombre_completo if s.tecnico_id else '',
            'equipos': s.equipos_usados(),
            'comprobacion': s.comprobacion_items(),
        })

    firma = None
    if firmante is not None:
        firma = {
            'nombre': firmante.get_nombre_formal(),
            'cargo': firmante.rol.nombre if firmante.rol_id else 'Jefe de Laboratorio',
            'imagen': (
                (_uri(firmante.firma_electronica) if modo == MODO_PDF else '')
                if firmante.firma_electronica else ''
            ),
        }
    ahora = timezone.localdate()
    calle = re.sub(r'(?<!N°) (\d+)$', r' N° \1', negocio.direccion_calle) if negocio else ''
    emision = timezone.localtime(informe.fecha_emision).date() if informe else None
    notas_formateadas = notas_informe(direccion, solicitud.pide_incertidumbre)
    return {
        'formato_caratula': FORMATO_CARATULA,
        'formato_probeta': FORMATO_PROBETA,
        'fecha_emision': emision,
        'fecha_solicitud': solicitud.fecha_solicitud,
        'negocio': {
            # Como en el informe en papel: «Jr. Los Topacios N° 440 - Cajamarca - Perú».
            'direccion': (f"{calle} - {negocio.direccion_localidad} - Perú" if negocio
                          else "Jr. Los Topacios N° 440 - Cajamarca - Perú"),
            'telefono': (negocio.telefono if negocio else '+51 964 326 364'),
            'correo': (negocio.correo if negocio else 'informes@grupovicaf.com'),
            'localidad': (negocio.direccion_localidad if negocio else 'Cajamarca'),
        },
        'acreditacion': (getattr(negocio, 'acreditacion_codigo', '') or 'LE-230') if negocio else 'LE-230',
        'logo': '',
        'inacal': '',
        'items': [
            {'n': v['n'], 'lab': v['muestra'].codigo_laboratorio, 'cliente': v['muestra'].codigo_cliente or '-',
             'fc': v['muestra'].fc_diseno, 'fabricacion': v['muestra'].fecha_fabricacion,
             'material': v['muestra'].material or '-', 'tipo': v['muestra'].tipo_probeta or '-'}
            for v in por_linea.values()
        ],
        'fracturas': FRACTURAS,
        'solicitud': solicitud,
        'informe': informe,
        'cliente': {
            'razon_social': cliente.razon_social,
            'ruc': cliente.ruc,
            'direccion': cliente.direccion or '-',
            'contacto': cotizacion.persona_contacto or cliente.persona_contacto or '-',
            'correo': cotizacion.correo_contacto or cliente.correo_contacto or '-',
            'celular': getattr(cliente, 'celular_contacto', '') or '-',
            'cargo': getattr(cliente, 'cargo_contacto', '') or '-',
            'web': getattr(cliente, 'sitio_web', '') or '-',
        },
        'proyecto': (proyecto.nombre_proyecto if proyecto else '') or cotizacion.proyecto_asociado or '-',
        'ubicacion': getattr(recepcion, 'ubicacion_informe', '') or '-',
        'recepcion': timezone.localtime(recepcion.fecha_recepcion).date() if recepcion.fecha_recepcion else None,
        'fechas_ensayo': sorted(fechas),
        'lineas': por_linea,
        'equipos': equipos,
        'firma': firma,
        'metodos': [{'nombre': n, 'norma': norma, 'cantidad': c} for (n, norma), c in metodos.items()],
        'hay_compresion': any(v['es_compresion'] for v in por_linea.values()),
        # Sección 6 del formato: dos columnas de notas; la 7 (anexos) lleva solo la última línea.
        'notas_izq': notas_formateadas[:6],
        'notas_der': list(ANEXOS[:4]) + notas_formateadas[6:],
        'anexos_final': list(ANEXOS[4:]),
        'img': {},
        'notas_items': notas_items(
            vicaf_muestreo=solicitud.vicaf_muestreo, curado=solicitud.curado,
            contramuestra=solicitud.nota_contramuestra, extraccion=solicitud.nota_extraccion,
            codigo_extraccion=solicitud.codigo_extraccion,
            fecha_recepcion=(timezone.localtime(recepcion.fecha_recepcion).date()
                             if recepcion.fecha_recepcion else None),
            fecha_ensayo=max(fechas) if fechas else None,
        ),
        'reemplazo': {'codigo': solicitud.reemplaza_codigo or '-', 'motivo': solicitud.reemplaza_motivo or '-'},
        'unidad_fc': solicitud.unidad_fc,
        'notas': notas_formateadas,
        'pide_incertidumbre': solicitud.pide_incertidumbre,
        'anexos': ANEXOS,
        'qr': '',
        'modo': modo,
    }


def render_bloque(tipo, ref, datos):
    contexto = {'datos': datos, 'tipo': tipo, 'titulo': TIPOS_BLOQUE.get(tipo, '')}
    if tipo in BLOQUES_POR_LINEA:
        linea = datos['lineas'].get(str(ref))
        if linea is None:
            return '<div class="bloque bloque--vacio">Esta línea ya no pertenece a la solicitud.</div>'
        contexto['linea'] = linea
    return render_to_string(f'proyectos/informe_bloques/{tipo}.html', contexto)


def html_de_bloques(solicitud, datos=None):
    """{clave: html} de todos los bloques disponibles (para el editor)."""
    lineas = list(lineas_resultados(solicitud))
    datos = datos or datos_informe(solicitud, MODO_WEB, lineas=lineas)
    return {
        clave_bloque(b['tipo'], b['ref']): render_bloque(b['tipo'], b['ref'], datos)
        for b in bloques_disponibles(solicitud, lineas)
    }


# --- JSON → HTML ----------------------------------------------------------------

ETIQUETAS_MARCA = {'bold': 'strong', 'italic': 'em', 'underline': 'u', 'strike': 's'}


def render_documento(doc, datos):
    """HTML del documento ya validado. Todo texto se escapa."""
    partes = []

    def estilo(attrs):
        alineacion = (attrs or {}).get('textAlign')
        return f' style="text-align:{alineacion}"' if alineacion in ALINEACIONES else ''

    def hijos(nodo):
        for h in nodo.get('content') or []:
            dibujar(h)

    def dibujar(nodo):
        tipo = nodo.get('type')
        attrs = nodo.get('attrs') or {}
        if tipo == 'text':
            texto = escape(nodo.get('text', ''))
            for m in nodo.get('marks') or []:
                etiqueta = ETIQUETAS_MARCA.get(m.get('type'))
                if etiqueta:
                    texto = f'<{etiqueta}>{texto}</{etiqueta}>'
            partes.append(texto)
        elif tipo == 'doc':
            hijos(nodo)
        elif tipo == 'paragraph':
            partes.append(f'<p{estilo(attrs)}>')
            hijos(nodo)
            partes.append('</p>')
        elif tipo == 'heading':
            nivel = _entero(attrs.get('level'), 1, 3, 2)
            partes.append(f'<h{nivel}{estilo(attrs)}>')
            hijos(nodo)
            partes.append(f'</h{nivel}>')
        elif tipo == 'bulletList':
            partes.append('<ul>')
            hijos(nodo)
            partes.append('</ul>')
        elif tipo == 'orderedList':
            inicio = _entero(attrs.get('start'), 1, 9999, 1)
            partes.append(f'<ol start="{inicio}">' if inicio != 1 else '<ol>')
            hijos(nodo)
            partes.append('</ol>')
        elif tipo == 'listItem':
            partes.append('<li>')
            hijos(nodo)
            partes.append('</li>')
        elif tipo == 'table':
            partes.append('<table class="tabla-libre"><tbody>')
            hijos(nodo)
            partes.append('</tbody></table>')
        elif tipo == 'tableRow':
            partes.append('<tr>')
            hijos(nodo)
            partes.append('</tr>')
        elif tipo in ('tableCell', 'tableHeader'):
            etiqueta = 'th' if tipo == 'tableHeader' else 'td'
            colspan = _entero(attrs.get('colspan'), 1, 20, 1)
            rowspan = _entero(attrs.get('rowspan'), 1, 50, 1)
            extra = (f' colspan="{colspan}"' if colspan > 1 else '') + (f' rowspan="{rowspan}"' if rowspan > 1 else '')
            partes.append(f'<{etiqueta}{extra}>')
            hijos(nodo)
            partes.append(f'</{etiqueta}>')
        elif tipo == 'hardBreak':
            partes.append('<br>')
        elif tipo == 'horizontalRule':
            partes.append('<hr>')
        elif tipo == 'bloqueDatos':
            partes.append(render_bloque(attrs.get('tipo'), attrs.get('ref', ''), datos))
        elif tipo == 'bloqueEditado':
            partes.append('<div class="bloque bloque-editado">')
            hijos(nodo)
            partes.append('</div>')

    dibujar(doc)
    return ''.join(partes)


def html_informe(borrador, modo=MODO_WEB, informe=None, firmante=None):
    """Página completa del informe (vista previa o PDF)."""
    solicitud = borrador.solicitud
    datos = datos_informe(solicitud, modo, informe=informe, firmante=firmante)
    estaticos = Path(settings.BASE_DIR) / 'static' / 'img'

    def imagen(nombre):
        ruta = estaticos / nombre
        if not ruta.exists():
            return ''
        return ruta.as_uri() if modo == MODO_PDF else settings.STATIC_URL + 'img/' + nombre
    datos['img'] = {
        'inacal': imagen('informe/inacal_le230.png'),
        'marca': imagen('informe/marca_agua.png'),
        'fracturas': [imagen(f'informe/fractura_{n}.png') for n in range(1, 7)],
    }
    if modo == MODO_PDF:
        datos['logo'] = (estaticos / 'LogoF.png').as_uri()
        # El sello de INACAL se usa si se coloca en static/img/inacal.png; si no, va un recuadro de texto.
        datos['inacal'] = (estaticos / 'inacal.png').as_uri() if (estaticos / 'inacal.png').exists() else ''
        # El QR de validación debe estar siempre: si el archivo faltara en el disco, se vuelve a dibujar.
        if informe is not None and (not informe.qr_code or not informe.qr_code.storage.exists(informe.qr_code.name)):
            informe.generar_qr_validacion()
            informe.save(update_fields=['qr_code'])
        datos['qr'] = _uri(informe.qr_code) if informe and informe.qr_code else ''
    else:
        datos['logo'] = settings.STATIC_URL + 'img/LogoF.png'
        datos['inacal'] = settings.STATIC_URL + 'img/inacal.png' if (estaticos / 'inacal.png').exists() else ''
    cuerpo = render_documento(validar_contenido(borrador.contenido), datos)
    return render_to_string('proyectos/informe_editor_pdf.html', {
        'cuerpo': cuerpo,
        'datos': datos,
        'informe': informe,
        'negocio': _negocio(),
        'modo': modo,
    })


def generar_pdf_borrador(html):
    from weasyprint import HTML
    return HTML(string=html, base_url=str(settings.BASE_DIR)).write_pdf()
