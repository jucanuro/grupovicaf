from django import template
from django.utils import timezone

register = template.Library()


@register.filter
def fecha_corta(valor):
    """Hoy: 14:05 · este año: 12 nov · antes: 12/11/25."""
    if not valor:
        return ''
    local = timezone.localtime(valor)
    hoy = timezone.localdate()
    if local.date() == hoy:
        return local.strftime('%H:%M')
    if local.year == hoy.year:
        meses = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']
        return f'{local.day} {meses[local.month - 1]}'
    return local.strftime('%d/%m/%y')


@register.filter
def iniciales(texto):
    partes = [p for p in (texto or '').replace('@', ' ').split() if p[:1].isalnum()]
    # «Informes y cotizaciones» → IC, «Ana de la Cruz» → AC (sin conectores).
    partes = [p for p in partes if not (len(p) <= 3 and p.islower())] or partes
    return ''.join(p[0] for p in partes[:2]).upper() or '?'


@register.filter
def primer_destinatario(mensaje):
    """Nombre (o correo) del primer destinatario; '' si el borrador aún no tiene ninguno.

    En la plantilla, `para.0.correo` como argumento de un filtro rompe con
    error 500 cuando la lista está vacía (un borrador sin destinatarios).
    """
    for d in (mensaje.para or []):
        if isinstance(d, dict):
            return d.get('nombre') or d.get('correo') or ''
    return ''


@register.filter
def remitente(mensaje):
    return mensaje.de_nombre or mensaje.de


ICONOS_CARPETA = {
    'entrada': 'bandeja', 'salida': 'reloj', 'enviados': 'enviar', 'borradores': 'lapiz',
    'archivados': 'archivar', 'spam': 'spam', 'papelera': 'papelera',
}


@register.filter
def icono_carpeta(tipo):
    return ICONOS_CARPETA.get(tipo, 'carpeta')


@register.filter
def grupo_fecha(valor):
    """Encabezado de grupo de la lista, como Outlook: Hoy, Ayer, Esta semana…"""
    if not valor:
        return ''
    dia = timezone.localtime(valor).date()
    dias = (timezone.localdate() - dia).days
    if dias <= 0:
        return 'Hoy'
    if dias == 1:
        return 'Ayer'
    if dias < 7:
        return 'Esta semana'
    if dias < 14:
        return 'La semana pasada'
    if dia.year == timezone.localdate().year:
        meses = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto',
                 'septiembre', 'octubre', 'noviembre', 'diciembre']
        return meses[dia.month - 1].capitalize()
    return str(dia.year)


@register.simple_tag
def puede_administrar_correo(user):
    """Muestra el acceso a «Administrar cuentas» en la barra superior."""
    from correo.administracion import puede_administrar_algo
    return puede_administrar_algo(user)


@register.simple_tag
def tipo_archivo(nombre, mime=''):
    """Etiqueta de color con el tipo del archivo: PDF, XLS, DOC…"""
    from django.utils.html import format_html

    from correo.tipos_archivo import tipo_de
    clave, etiqueta = tipo_de(nombre, mime)
    return format_html('<span class="tipo tipo--{}" aria-hidden="true">{}</span>', clave, etiqueta)


@register.simple_tag(takes_context=True)
def url_calendario_lab(context):
    """Enlace al calendario de actividades del LIMS (otro host: laboratorio.)."""
    from django.urls import reverse

    from correo.enlaces import url_lab
    return url_lab(context['request'], reverse('actividades:calendario_dashboard', urlconf='grupovicaf.urls_lab'))


@register.simple_tag(takes_context=True)
def url_capacitaciones_lab(context):
    """Acceso directo a capacitaciones.<dominio>: pasa por el LIMS, que emite el enlace firmado de un solo uso.
    Vacío si la persona no está en el personal de capacitaciones."""
    from django.urls import reverse

    from capacitaciones.acceso import perfil_de
    from correo.enlaces import url_lab
    if perfil_de(context['request'].user) is None:
        return ''
    return url_lab(context['request'], reverse('capacitaciones:abrir', urlconf='grupovicaf.urls_lab'))


@register.simple_tag(takes_context=True)
def url_dashboard_lab(context):
    """Enlace al dashboard del LIMS (otro host: laboratorio.)."""
    from django.urls import reverse

    from correo.enlaces import url_lab
    return url_lab(context['request'], reverse('dashboard', urlconf='grupovicaf.urls_lab'))


@register.simple_tag
def segundos_deshacer():
    """Lapso del botón «Deshacer» en el aviso de envío (HU-LIMS-62)."""
    from correo.respuestas import segundos_para_deshacer
    return segundos_para_deshacer()


@register.simple_tag(takes_context=True)
def actividades_de_hoy(context, limite=6):
    """Actividades de hoy del calendario del LIMS para la barra lateral del correo (pedido de Frank,
    2026-12-22). Mismas reglas de visibilidad que el calendario (``actividades/visibilidad.py``);
    sin el permiso ``calendario.ver`` devuelve ``None`` y no se muestra el bloque."""
    from datetime import datetime, time, timedelta

    from actividades.visibilidad import actividades_visibles
    from trabajadores.permissions import trabajador_tiene_permiso

    user = context['request'].user
    if not user.is_authenticated or not trabajador_tiene_permiso(user, 'calendario.ver'):
        return None
    hoy = timezone.localdate()
    tz = timezone.get_current_timezone()
    desde = timezone.make_aware(datetime.combine(hoy, time.min), tz)
    hasta = desde + timedelta(days=1)
    consulta = (actividades_visibles(user)
                .filter(es_visible=True, fecha_inicio__lt=hasta, fecha_fin__gte=desde)
                .exclude(estado='CANCELADA')
                .only('id', 'titulo', 'fecha_inicio', 'fecha_fin', 'todo_el_dia', 'estado', 'prioridad')
                .order_by('-todo_el_dia', 'fecha_inicio', 'id'))
    total = consulta.count()
    filas = []
    for a in consulta[:limite]:
        inicio = timezone.localtime(a.fecha_inicio)
        if a.todo_el_dia or inicio.date() < hoy:
            hora = 'Todo el día'
        else:
            hora = inicio.strftime('%H:%M')
        filas.append({
            'titulo': a.titulo, 'hora': hora,
            'hecha': a.estado == 'COMPLETADA',
            'urgente': a.prioridad in ('ALTA', 'URGENTE'),
        })
    return {'filas': filas, 'mas': max(total - len(filas), 0), 'fecha': hoy.isoformat()}
