"""Seguimiento del trabajo que llega por correo: estados, vencimientos, requerimientos y plantillas.

Todo lo que el sistema «propone» (datos de un requerimiento, variables de una plantilla) sale de
heurísticas sencillas sobre el texto del correo y de sus adjuntos; una persona siempre revisa y
confirma antes de que se guarde algo.
"""
import re
from datetime import date, datetime, timedelta

from django.utils import timezone

from .models import Asignacion, Hilo, Mensaje, PlantillaRespuesta, RequerimientoEnsayo, TareaCorreo, VinculoHilo
from .sanitizar import sin_tildes

TIPOS_ENSAYO = [
    'Rotura de probetas', 'Proctor Modificado', 'Proctor Estándar', 'Densidad de campo', 'Estudio de suelos',
    'Granulometría', 'Calibración', 'Otro',
]

MESES = {
    'enero': 1, 'febrero': 2, 'marzo': 3, 'abril': 4, 'mayo': 5, 'junio': 6, 'julio': 7, 'agosto': 8,
    'septiembre': 9, 'setiembre': 9, 'octubre': 10, 'noviembre': 11, 'diciembre': 12,
    'ene': 1, 'feb': 2, 'mar': 3, 'abr': 4, 'may': 5, 'jun': 6, 'jul': 7, 'ago': 8, 'sep': 9, 'set': 9,
    'oct': 10, 'nov': 11, 'dic': 12,
}
_NUM_FECHA = r'(\d{1,2})[/\-.](\d{1,2})(?:[/\-.](\d{2,4}))?'
_TXT_FECHA = r'(\d{1,2})\s+de\s+([a-zñ]+)(?:\s+(?:de|del)\s+(\d{4}))?'
FECHA = rf'(?:{_NUM_FECHA}|{_TXT_FECHA})'

# ------------------------------------------------------------------ estados y vencimientos


def plazo_por_defecto(cuenta, desde=None):
    return (desde or timezone.now()) + timedelta(hours=cuenta.plazo_respuesta_horas or 48)


def esta_vencido(asignacion, ahora=None):
    return bool(asignacion and asignacion.abierta and asignacion.vence_en and asignacion.vence_en <= (ahora or timezone.now()))


def hilos_sin_respuesta(cuentas, ahora=None):
    """Conversaciones abiertas cuyo vencimiento ya pasó y cuyo último mensaje es del cliente."""
    ahora = ahora or timezone.now()
    return (
        Asignacion.objects.filter(
            hilo__cuenta__in=cuentas, estado__in=Asignacion.ESTADOS_ABIERTOS, vence_en__lte=ahora,
        ).select_related('hilo__cuenta', 'asignado_a__trabajadorprofile').order_by('vence_en')
    )


# ------------------------------------------------------------------ vínculos con el LIMS


def resolver_vinculo(tipo, codigo):
    """(id, código oficial) del registro del LIMS que lleva ese código, o None."""
    codigo = (codigo or '').strip()
    if not codigo:
        return None
    if tipo == VinculoHilo.COTIZACION:
        from servicios.models import Cotizacion
        o = Cotizacion.objects.filter(numero_oferta__iexact=codigo).only('pk', 'numero_oferta').first()
        return (o.pk, o.numero_oferta) if o else None
    if tipo == VinculoHilo.PROYECTO:
        from proyectos.models import Proyecto
        o = Proyecto.objects.filter(codigo_proyecto__iexact=codigo).only('pk', 'codigo_proyecto').first()
        return (o.pk, o.codigo_proyecto) if o else None
    if tipo == VinculoHilo.SOLICITUD:
        from proyectos.models import SolicitudEnsayo
        o = SolicitudEnsayo.objects.filter(codigo_solicitud__iexact=codigo).only('pk', 'codigo_solicitud').first()
        return (o.pk, o.codigo_solicitud) if o else None
    if tipo == VinculoHilo.INFORME:
        from proyectos.models import InformeFinal
        o = InformeFinal.objects.filter(codigo_informe__iexact=codigo).only('pk', 'codigo_informe').first()
        return (o.pk, o.codigo_informe) if o else None
    return None


def ruta_vinculo(vinculo):
    """(nombre de ruta, argumentos) del LIMS para abrir el registro vinculado."""
    if vinculo.tipo == VinculoHilo.COTIZACION:
        return 'servicios:ver_pdf_cotizacion', [vinculo.objeto_id]
    if vinculo.tipo == VinculoHilo.PROYECTO:
        return 'proyectos:lista_proyectos_pendientes', []
    if vinculo.tipo == VinculoHilo.SOLICITUD:
        return 'proyectos:generar_pdf_ensayo', [vinculo.objeto_id]
    if vinculo.tipo == VinculoHilo.INFORME:
        return 'proyectos:pdf_informe_compresion', [vinculo.objeto_id]
    return None, []


def vinculos_con_url(request, hilo):
    """Vínculos del hilo con su enlace al LIMS (otro host: laboratorio.)."""
    from django.urls import reverse

    from .enlaces import url_lab
    salida = []
    for v in hilo.vinculos.all():
        nombre, args = ruta_vinculo(v)
        url = url_lab(request, reverse(nombre, urlconf='grupovicaf.urls_lab', args=args)) if nombre else ''
        salida.append({'vinculo': v, 'url': url, 'tipo': v.get_tipo_display()})
    return salida


# ------------------------------------------------------------------ requerimiento de ensayo


def _a_fecha(match, referencia):
    """Convierte lo que encontró FECHA en `date` (año de `referencia` si no lo trae)."""
    g = match.groups()
    try:
        if g[0] is not None:                      # 23/11/2026, 23-11, 23.11.26
            dia, mes = int(g[0]), int(g[1])
            anio = int(g[2]) if g[2] else referencia.year
        else:                                     # 23 de noviembre (de 2026)
            dia = int(g[3])
            mes = MESES.get(sin_tildes(g[4]).lower())
            if mes is None:
                return None
            anio = int(g[5]) if g[5] else referencia.year
        if anio < 100:
            anio += 2000
        return date(anio, mes, dia)
    except (ValueError, TypeError):
        return None


def _buscar_fecha(texto, palabra_clave, referencia):
    """Primera fecha que aparece en la misma línea, después de `palabra_clave`."""
    for m in re.finditer(palabra_clave, texto, flags=re.I):
        trozo = texto[m.end():m.end() + 80].split('\n')[0]
        fecha = re.search(FECHA, trozo, flags=re.I)
        if fecha:
            encontrada = _a_fecha(fecha, referencia)
            if encontrada:
                return encontrada
    return None


def texto_del_hilo(hilo):
    """Asunto y texto del último correo recibido, más el texto de sus adjuntos (Excel, Word, PDF…)."""
    ultimo = hilo.mensajes.filter(estado_envio=Mensaje.RECIBIDO).order_by('-fecha').first() or hilo.mensajes.order_by('-fecha').first()
    if ultimo is None:
        return '', None, []
    partes = [ultimo.asunto or '', ultimo.cuerpo_texto or '']
    nombres = []
    for a in ultimo.adjuntos.filter(incrustado=False):
        nombres.append(a.nombre)
        if a.texto:
            partes.append(a.texto)
    return '\n'.join(partes), ultimo, nombres


def nombres_adjuntos(hilo):
    """Archivos adjuntos del último correo recibido (para vincularlos al requerimiento)."""
    ultimo = hilo.mensajes.filter(estado_envio=Mensaje.RECIBIDO).order_by('-fecha').first()
    if ultimo is None:
        return []
    return list(ultimo.adjuntos.filter(incrustado=False).values_list('nombre', flat=True))


def proponer_requerimiento(hilo):
    """Datos que el sistema propone para un requerimiento, con la lista de los que no pudo leer."""
    texto, ultimo, nombres = texto_del_hilo(hilo)
    referencia = timezone.localtime(ultimo.fecha if ultimo else None).date()
    llano = sin_tildes(texto)
    datos = {'adjuntos_origen': nombres}

    m = re.search(r'(\d{1,4})\s*(?:probetas|testigos|cilindros|briquetas|muestras|especimenes)', llano, flags=re.I)
    datos['cantidad_probetas'] = int(m.group(1)) if m else None

    m = re.search(r"f['’´`]?\s*c\s*[=:]?\s*(\d{2,4})\s*(kg/?cm2|kg/?cm²|mpa)?", llano, flags=re.I) or re.search(
        r'(\d{2,4})\s*(kg/?cm2|kg/?cm²|mpa)', llano, flags=re.I)
    if m:
        unidad = (m.group(2) or 'kg/cm²').lower().replace('cm2', 'cm²').replace('mpa', 'MPa')
        datos['resistencia'] = f"f'c {m.group(1)} {unidad}"
    else:
        datos['resistencia'] = ''

    tipo = ''
    for clave, nombre in (
        ('rotura de probetas', 'Rotura de probetas'), ('compresion', 'Rotura de probetas'),
        ('densidad de campo', 'Densidad de campo'), ('proctor modificado', 'Proctor Modificado'), ('proctor', 'Proctor Estándar'),
        ('estudio de suelos', 'Estudio de suelos'), ('granulometria', 'Granulometría'),
    ):
        if clave in llano.lower():
            tipo = nombre
            break
    datos['tipo_ensayo'] = tipo

    datos['fecha_vaciado'] = _buscar_fecha(llano, r'vaciad[oa]s?', referencia)
    datos['fecha_recepcion'] = _buscar_fecha(llano, r'recepci[oó]n|recibid[oa]s?', referencia) or (
        timezone.localtime(ultimo.fecha).date() if ultimo else None)
    datos['fecha_ensayo'] = _buscar_fecha(llano, r'ensay\w+|rotura', referencia)
    datos['fecha_entrega'] = _buscar_fecha(llano, r'entreg\w+', referencia)

    m = re.search(r'\b(SOL[-\s]?\d[\w-]*)', llano, flags=re.I)
    datos['codigo_solicitud'] = re.sub(r'\s+', '-', m.group(1).upper()) if m else ''
    m = re.search(r'(?:elemento|estructura)\s*[:\-]\s*([^\n\r.;]{3,80})', llano, flags=re.I)
    datos['elemento'] = m.group(1).strip() if m else ''
    m = re.search(r'codigos?\s*[:\-]\s*([^\n\r;]{3,200})', llano, flags=re.I)
    datos['codigos'] = m.group(1).strip() if m else ''
    m = re.search(r'(?:proyecto|obra)\s*[:\-]\s*([^\n\r.;]{3,120})', llano, flags=re.I)
    datos['proyecto'] = m.group(1).strip() if m else ''

    cliente = None
    if ultimo is not None:
        contacto = hilo.participantes.filter(cliente__isnull=False).select_related('cliente').first()
        cliente = contacto.cliente if contacto else None
    datos['cliente'] = cliente

    # Lo que el sistema no pudo leer queda marcado para que la persona lo revise.
    campos = ['cantidad_probetas', 'resistencia', 'tipo_ensayo', 'fecha_vaciado', 'fecha_recepcion',
              'fecha_ensayo', 'fecha_entrega', 'elemento', 'codigos', 'proyecto', 'codigo_solicitud']
    datos['por_revisar'] = [c for c in campos if not datos.get(c)] + ([] if cliente else ['cliente'])
    if not datos['fecha_entrega'] and datos['fecha_ensayo']:
        # La entrega de probetas es 24 h después del ensayo (FOR-001); si cae fin de semana pasa al lunes.
        entrega = datos['fecha_ensayo'] + timedelta(days=1)
        while entrega.weekday() >= 5:
            entrega += timedelta(days=1)
        datos['fecha_entrega'] = entrega
        datos['entrega_calculada'] = True
        datos['por_revisar'] = [c for c in datos['por_revisar'] if c != 'fecha_entrega']
    return datos


# ------------------------------------------------------------------ plantillas de respuesta


def _fecha_texto(valor):
    return valor.strftime('%d/%m/%Y') if isinstance(valor, (date, datetime)) else '[fecha]'


def variables_plantilla(hilo):
    """Valores con los que se rellena una plantilla de respuesta para esta conversación."""
    ultimo = hilo.mensajes.filter(estado_envio=Mensaje.RECIBIDO).order_by('-fecha').first()
    contacto = (ultimo.de_nombre or '').strip() if ultimo else ''
    req = hilo.requerimientos.exclude(estado=RequerimientoEnsayo.ANULADO).order_by('-creado_en').first()
    proyecto = (req.proyecto if req else '') or ''
    cantidad = f'{req.cantidad_probetas} probetas' if req and req.cantidad_probetas else '[cantidad] de probetas'
    cliente = req.cliente.razon_social if req and req.cliente else ''
    primer_nombre = contacto.split(' ')[0] if contacto else ''
    return {
        'saludo': f'Estimado/a {primer_nombre}' if primer_nombre else 'Estimados señores',
        'cliente': cliente or '[cliente]',
        'contacto': contacto or '[contacto]',
        'proyecto': proyecto or '[proyecto]',
        'proyecto_texto': f' del proyecto {proyecto}' if proyecto else '',
        'proyecto_asunto': f' · {proyecto}' if proyecto else '',
        'cantidad': cantidad,
        'fecha_recepcion': _fecha_texto(req.fecha_recepcion if req else None),
        'fecha_ensayo': _fecha_texto(req.fecha_ensayo if req else None),
        'fecha_entrega': _fecha_texto(req.fecha_entrega if req else None),
    }


def rellenar(texto, variables):
    """Reemplaza {variable} sin fallar si el texto trae otras llaves."""
    return re.sub(r'\{(\w+)\}', lambda m: str(variables.get(m.group(1), m.group(0))), texto or '')


def plantilla_para(hilo, plantilla: PlantillaRespuesta):
    variables = variables_plantilla(hilo)
    return {'asunto': rellenar(plantilla.asunto, variables), 'html': rellenar(plantilla.cuerpo, variables)}


# ------------------------------------------------------------------ vencimientos (lista única)


def vencimientos(cuentas, usuario=None, solo_mios=False):
    """Conversaciones con fecha para responder y tareas pendientes, ordenadas por fecha."""
    filas = []
    asignaciones = Asignacion.objects.filter(
        hilo__cuenta__in=cuentas, estado__in=Asignacion.ESTADOS_ABIERTOS, vence_en__isnull=False,
    ).select_related('hilo', 'hilo__cuenta', 'asignado_a__trabajadorprofile')
    tareas = TareaCorreo.objects.filter(
        hilo__cuenta__in=cuentas, hecha=False, vence_en__isnull=False,
    ).select_related('hilo', 'hilo__cuenta', 'responsable__trabajadorprofile')
    if solo_mios and usuario is not None:
        asignaciones = asignaciones.filter(asignado_a=usuario)
        tareas = tareas.filter(responsable=usuario)
    for a in asignaciones:
        filas.append({'tipo': 'correo', 'titulo': a.hilo.asunto or '(sin asunto)', 'hilo': a.hilo, 'vence_en': a.vence_en,
                      'prioridad': a.prioridad, 'responsable': a.asignado_a, 'estado': a.get_estado_display()})
    for t in tareas:
        filas.append({'tipo': 'tarea', 'titulo': t.titulo, 'hilo': t.hilo, 'vence_en': t.vence_en,
                      'prioridad': t.prioridad, 'responsable': t.responsable, 'estado': 'Tarea', 'tarea': t})
    orden = {Asignacion.ALTA: 0, Asignacion.NORMAL: 1, Asignacion.BAJA: 2}
    filas.sort(key=lambda f: (f['vence_en'], orden.get(f['prioridad'], 1)))
    ahora = timezone.now()
    for f in filas:
        f['vencido'] = f['vence_en'] <= ahora
    return filas
