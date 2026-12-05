"""Cotización desde un correo (HU-LIMS-50).

El correo no crea la cotización: lee lo que el cliente pide (quién es, contacto, proyecto, ensayos y
cantidades), la persona lo revisa en una ventana y el sistema abre la pantalla de siempre de
«Nueva cotización» en el LIMS con esos datos ya puestos. El número de oferta se asigna recién al
guardar allí, así que abrir la ventana y cancelar no gasta numeración.

Los datos viajan al otro host (laboratorio.) en un enlace firmado (`token_cotizacion`), atado a la
persona que lo pidió, y al guardar la cotización queda vinculada a la conversación.
"""
import re

from django.core import signing

from .models import Contacto, Mensaje
from .sanitizar import sin_tildes

SALT = 'correo.cotizacion'
VIGENCIA_SEGUNDOS = 2 * 60 * 60  # da tiempo a iniciar sesión en el LIMS si hacía falta
MAX_ITEMS = 15

# Dominios de correo gratuitos: no identifican a una empresa.
DOMINIOS_PUBLICOS = {
    'gmail.com', 'hotmail.com', 'hotmail.es', 'outlook.com', 'outlook.es', 'live.com', 'yahoo.com', 'yahoo.es',
    'icloud.com', 'msn.com', 'protonmail.com', 'proton.me', 'aol.com', 'gmx.com',
}

# Palabras del correo → ensayo del catálogo. Primero se busca por código de facturación (tarifario
# VCF-ADM-FOR-006) y, si esa base no lo tiene, por un trozo del nombre. Si el texto puede ser más de
# un ensayo (p. ej. «proctor» sin decir cuál) se propone uno y queda en ámbar para revisar.
REGLAS_ENSAYO = [
    # (expresión en el texto sin tildes, código, trozo del nombre, ¿dudoso?)
    (r'proctor\s+modificado', 'ES010', 'proctor modificado', False),
    (r'proctor\s+est[a]ndar', 'ES009', 'proctor estandar', False),
    (r'\bproctor\b', 'ES010', 'proctor modificado', True),
    (r'\bc\.?\s?b\.?\s?r\b', 'ES011', 'cbr', False),
    (r'corte\s+directo', 'EE001', 'corte directo', False),
    (r'compresion\s+simple', 'EE012', 'compresion simple', False),
    (r'consolidaci[o]n', 'EE011', 'consolidacion', False),
    (r'triaxial', 'EE002', 'triaxial', True),
    (r'densidad\s+de\s+campo|cono\s+(?:de|y)\s+(?:la\s+)?arena', 'EDC002', 'cono y la arena', False),
    (r'esclerometr', 'EDC007', 'esclerometr', False),
    (r'diamantina|extracci[o]n\s+de\s+n[u]cleos|\bdiamantina\b', 'EDC008', 'diamantina', False),
    (r'cono\s+de\s+abrams|\bslump\b|asentamiento\s+del\s+concreto', 'EDC004', 'cono de abrams', False),
    (r'mortero', 'EC002', 'mortero', False),
    (r'ladrillo|unidades?\s+de\s+albanileria', 'EUA001', 'ladrillo', True),
    (r'rotura\s+de\s+probetas|probetas?\s+(?:de\s+)?concreto|compresi[o]n\s+de\s+(?:probetas|concreto|testigos)'
     r'|testigos?\s+de\s+concreto|\bprobetas\b', 'EC001', 'probetas cilindricas', False),
    (r'l[i]mites?\s+de\s+atterberg|l[i]mite\s+l[i]quido|l[i]mites?\s+de\s+consistencia', 'ES003', 'limite liquido', False),
    (r'granulometr', 'ES002', 'granulometrico por tamizado', True),
    (r'contenido\s+de\s+humedad', 'ES001', 'contenido de humedad', True),
    (r'clasificaci[o]n\s+sucs|\bsucs\b', 'ES005', 'sucs', False),
    (r'gravedad\s+espec[i]fica|peso\s+espec[i]fico', 'ES007', 'gravedad especifica de solidos', True),
    (r'estudio\s+de\s+(?:mec[a]nica\s+de\s+)?suelos|\bems\b', 'CN001', 'estudio de mecanica de suelos', True),
    (r'dise[n]o\s+de\s+mezcla', 'CN007', 'diseno de mezclas', True),
    (r'sales\s+solubles', 'EQ004', 'sales solubles', False),
    (r'sulfatos', 'EQ001', 'sulfatos', False),
    (r'cloruros', 'EQ002', 'cloruros', False),
    (r'calicatas?', 'TC001', 'calicatas', True),
]

_UNIDADES = r'(?:und\.?|unid\.?|unidades|probetas|testigos|cilindros|muestras|ensayos|puntos|calicatas|ladrillos|especimenes|briquetas)'


def _llano(texto):
    return sin_tildes(texto or '').lower()


def _texto_y_ultimo(hilo):
    from .seguimiento import texto_del_hilo
    texto, ultimo, _ = texto_del_hilo(hilo)
    return texto, ultimo


# ------------------------------------------------------------------ cliente


def _dominio(correo):
    correo = (correo or '').strip().lower()
    return correo.rsplit('@', 1)[1] if '@' in correo else ''


def _sin_forma_societaria(nombre):
    llano = _llano(nombre)
    llano = re.sub(r'[.,]', ' ', llano)
    llano = re.sub(r'\b(s\s?a\s?c|s\s?a\s?a|s\s?a|s\s?r\s?l|e\s?i\s?r\s?l|sociedad anonima cerrada|y asociados)\b', ' ', llano)
    return re.sub(r'\s+', ' ', llano).strip()


def identificar_cliente(hilo, texto, ultimo):
    """(cliente o None, cómo se encontró, otros candidatos). Del dato más seguro al menos seguro."""
    from clientes.models import Cliente
    from servicios.models import Cotizacion

    remitente = (ultimo.de if ultimo else '').strip().lower()
    llano = _llano(texto)

    if remitente:
        contacto = Contacto.objects.filter(correo__iexact=remitente, cliente__isnull=False).select_related('cliente').first()
        if contacto:
            return contacto.cliente, 'por el contacto guardado del remitente', []
        cliente = Cliente.objects.filter(correo_contacto__iexact=remitente).first()
        if cliente:
            return cliente, 'por el correo del remitente', []
        anterior = (Cotizacion.objects.filter(correo_contacto__iexact=remitente, cliente__isnull=False)
                    .select_related('cliente').order_by('-fecha_generacion', '-pk').first())
        if anterior:
            return anterior.cliente, 'por una cotización anterior a este remitente', []

    for ruc in re.findall(r'\b((?:10|15|17|20)\d{9})\b', texto or ''):
        cliente = Cliente.objects.filter(ruc=ruc).first()
        if cliente:
            return cliente, 'por el RUC escrito en el correo', []

    contacto = hilo.participantes.filter(cliente__isnull=False).select_related('cliente').first()
    if contacto:
        return contacto.cliente, 'por un participante de la conversación', []

    dominio = _dominio(remitente)
    if dominio and dominio not in DOMINIOS_PUBLICOS and not dominio.endswith('grupovicaf.com'):
        ids = set(Cliente.objects.filter(correo_contacto__iendswith='@' + dominio).values_list('pk', flat=True))
        ids |= set(Contacto.objects.filter(correo__iendswith='@' + dominio, cliente__isnull=False)
                   .values_list('cliente_id', flat=True))
        ids |= set(Cotizacion.objects.filter(correo_contacto__iendswith='@' + dominio)
                   .values_list('cliente_id', flat=True))
        raiz = dominio.split('.')[0]
        if len(raiz) >= 4:
            ids |= set(Cliente.objects.filter(sitio_web__icontains=dominio).values_list('pk', flat=True))
        candidatos = list(Cliente.objects.filter(pk__in=ids).order_by('razon_social'))
        if len(candidatos) == 1:
            return candidatos[0], f'por el dominio @{dominio}', []
        if candidatos:
            return None, f'varios clientes usan @{dominio}', candidatos[:5]

    # Razón social escrita en el correo (asunto, firma o adjunto).
    if llano:
        hallados = []
        for c in Cliente.objects.only('pk', 'razon_social', 'ruc', 'persona_contacto', 'correo_contacto',
                                       'celular_contacto'):
            nombre = _sin_forma_societaria(c.razon_social)
            if len(nombre) >= 6 and re.search(r'\b' + re.escape(nombre) + r'\b', llano):
                hallados.append(c)
        if len(hallados) == 1:
            return hallados[0], 'por el nombre de la empresa en el correo', []
        if hallados:
            return None, 'el correo nombra a más de un cliente', hallados[:5]
    return None, '', []


# ------------------------------------------------------------------ ensayos y cantidades


def _servicio(codigo, trozo, catalogo):
    por_codigo = catalogo['por_codigo'].get(codigo.upper())
    if por_codigo:
        return por_codigo
    for s in catalogo['lista']:
        if trozo in s['llano']:
            return s
    return None


def _cantidad_cerca(llano, inicio, fin):
    """Número que acompaña al ensayo en la misma línea: «12 probetas de…», «Proctor modificado: 3»."""
    linea_ini = llano.rfind('\n', 0, inicio) + 1
    linea_fin = llano.find('\n', fin)
    linea_fin = len(llano) if linea_fin == -1 else linea_fin
    antes = llano[max(linea_ini, inicio - 50):inicio]
    despues = llano[fin:min(linea_fin, fin + 50)]
    m = re.search(r'(?<![\d.,/-])(\d{1,3})(?![\d.,])\s*' + _UNIDADES + r'?\s*(?:de\s+|del\s+|para\s+)?(?:\w+\s+){0,3}$', antes)
    if m and not re.search(r'\d{1,3}\s*(?:kg|mpa|%|cm|mm|m\b|dias|d\b|horas|h\b)', antes[m.start():]):
        return int(m.group(1))
    m = re.match(r'[\s:|\-–(x×]*(?:cantidad\s*[:\-]?\s*)?(\d{1,3})\b(?!\s*(?:kg|mpa|%|cm|mm|m\b|/|\.\d|,\d|dias|horas))', despues)
    if m:
        return int(m.group(1))
    m = re.search(r'(?<![\d.,/-])(\d{1,3})(?![\d.,])\s*' + _UNIDADES, despues)
    if m:
        return int(m.group(1))
    return None


def proponer_items(texto):
    """Ensayos del catálogo que el correo pide, con su cantidad. Cada uno dice si hay que revisarlo."""
    from servicios.models import Servicio

    llano = _llano(texto)
    if not llano:
        return []
    lista = [{'pk': s.pk, 'codigo': s.codigo_facturacion, 'nombre': s.nombre, 'llano': _llano(s.nombre)}
             for s in Servicio.objects.only('pk', 'codigo_facturacion', 'nombre').order_by('codigo_facturacion')]
    catalogo = {'lista': lista, 'por_codigo': {s['codigo'].upper(): s for s in lista}}

    items, vistos, ocupado = [], set(), []
    for patron, codigo, trozo, dudoso in REGLAS_ENSAYO:
        for m in re.finditer(patron, llano):
            if any(a <= m.start() < b for a, b in ocupado):
                continue  # «proctor modificado» ya se leyó; no contar también «proctor»
            servicio = _servicio(codigo, trozo, catalogo)
            ocupado.append((m.start(), m.end()))
            if servicio is None or servicio['pk'] in vistos:
                continue
            vistos.add(servicio['pk'])
            cantidad = _cantidad_cerca(llano, m.start(), m.end())
            items.append({
                'servicio_id': servicio['pk'], 'nombre': servicio['nombre'], 'codigo': servicio['codigo'],
                'cantidad': cantidad or 1, 'cantidad_leida': cantidad is not None,
                'dudoso': dudoso, 'texto': texto_original(texto, m.start(), m.end()),
            })
            break
    # Nombres del catálogo escritos tal cual (p. ej. «Equivalente de arena», «Azul de metileno»).
    for s in lista:
        if s['pk'] in vistos or len(items) >= MAX_ITEMS:
            continue
        nucleo = re.sub(r'\(.*?\)', ' ', s['llano']).split(' / ')[0]
        nucleo = re.sub(r'\s+', ' ', nucleo).strip(' -,.')
        if len(nucleo) < 10 or len(nucleo.split()) < 2:
            continue
        m = re.search(r'\b' + re.escape(nucleo) + r'\b', llano)
        if m and not any(a <= m.start() < b for a, b in ocupado):
            vistos.add(s['pk'])
            ocupado.append((m.start(), m.end()))
            cantidad = _cantidad_cerca(llano, m.start(), m.end())
            items.append({
                'servicio_id': s['pk'], 'nombre': s['nombre'], 'codigo': s['codigo'], 'cantidad': cantidad or 1,
                'cantidad_leida': cantidad is not None, 'dudoso': False, 'texto': texto_original(texto, m.start(), m.end()),
            })
    return items[:MAX_ITEMS]


def texto_original(texto, inicio, fin):
    """El trozo del correo donde se leyó el ensayo (sin_tildes no cambia el largo del texto)."""
    return re.sub(r'\s+', ' ', (texto or '')[inicio:fin]).strip()[:80]


# ------------------------------------------------------------------ propuesta completa


def _asunto_limpio(asunto):
    return re.sub(r'^\s*((re|rv|fw|fwd|reenviar|respuesta)\s*:\s*)+', '', asunto or '', flags=re.I).strip()


def proponer_cotizacion(hilo):
    """Todo lo que el sistema propone para la cotización, con lo encontrado y lo que falta."""
    texto, ultimo = _texto_y_ultimo(hilo)
    recibido = hilo.mensajes.filter(estado_envio=Mensaje.RECIBIDO).order_by('-fecha').first() or ultimo
    cliente, como, candidatos = identificar_cliente(hilo, texto, recibido)
    llano = _llano(texto)

    m = re.search(r'\b(SOL[-\s]?\d[\w-]*)', sin_tildes(texto or ''), flags=re.I)
    referencia = re.sub(r'\s+', '-', m.group(1).upper()) if m else ''
    m = re.search(r'(?:proyecto|obra)[ \t]*[:\-][ \t]*([^\n\r;]{3,120})', texto or '', flags=re.I)
    proyecto = m.group(1).strip().rstrip('.') if m else ''
    m = re.search(r'(?:\+?51[\s-]?)?(9\d{2}[\s-]?\d{3}[\s-]?\d{3})\b', texto or '')
    telefono = re.sub(r'[\s-]', '', m.group(1)) if m else ''

    nombre = (recibido.de_nombre or '').strip() if recibido else ''
    correo = (recibido.de or '').strip() if recibido else ''
    if cliente and not correo:
        correo = cliente.correo_contacto or ''
    if cliente and not telefono:
        telefono = cliente.celular_contacto or ''

    items = proponer_items(texto)
    datos = {
        'cliente': cliente, 'cliente_como': como, 'candidatos': candidatos,
        'persona_contacto': nombre, 'correo_contacto': correo, 'telefono_contacto': telefono,
        'asunto_servicio': _asunto_limpio(hilo.asunto or (recibido.asunto if recibido else ''))[:200],
        'proyecto_asociado': proyecto[:200], 'referencia': referencia[:40], 'items': items,
    }
    campos = ['cliente', 'persona_contacto', 'correo_contacto', 'telefono_contacto', 'asunto_servicio',
              'proyecto_asociado', 'referencia']
    datos['por_revisar'] = [c for c in campos if not datos.get(c)]
    if not items:
        datos['por_revisar'].append('items')
    datos['sin_lectura'] = not llano
    return datos


# ------------------------------------------------------------------ enlace firmado hacia el LIMS


def token_cotizacion(usuario, hilo, datos):
    """Lo revisado en la ventana, firmado para abrir «Nueva cotización» en el LIMS."""
    carga = {
        'u': usuario.pk, 'h': hilo.pk, 'a': (hilo.asunto or '')[:120],
        'c': datos.get('cliente_id'), 'pc': datos.get('persona_contacto', '')[:150],
        'cc': datos.get('correo_contacto', '')[:150], 'tc': datos.get('telefono_contacto', '')[:20],
        'as': datos.get('asunto_servicio', '')[:200], 'pr': datos.get('proyecto_asociado', '')[:200],
        'rf': datos.get('referencia', '')[:40],
        'i': [[int(s), int(q)] for s, q in datos.get('items', [])][:MAX_ITEMS],
        'ok': sorted(datos.get('encontrados', []))[:20],
    }
    return signing.dumps(carga, salt=SALT, compress=True)


def leer_token(token, usuario):
    """La carga del enlace, o None si es de otra persona, está vencido o fue alterado."""
    try:
        carga = signing.loads(token or '', salt=SALT, max_age=VIGENCIA_SEGUNDOS)
    except signing.BadSignature:
        return None
    if not isinstance(carga, dict) or carga.get('u') != getattr(usuario, 'pk', None):
        return None
    return carga


def vincular_cotizacion(carga, cotizacion, usuario):
    """Al guardar la cotización, queda vinculada a la conversación de la que salió."""
    from .mensajeria import registrar_evento
    from .models import EventoMensaje, Hilo, VinculoHilo

    hilo = Hilo.objects.filter(pk=carga.get('h')).first()
    if hilo is None or not cotizacion.numero_oferta:
        return None
    vinculo, creado = VinculoHilo.objects.get_or_create(
        hilo=hilo, tipo=VinculoHilo.COTIZACION, objeto_id=cotizacion.pk,
        defaults={'codigo': cotizacion.numero_oferta, 'creado_por': usuario},
    )
    if creado:
        registrar_evento(hilo, EventoMensaje.VINCULO, usuario, a=cotizacion.numero_oferta)
    return vinculo
