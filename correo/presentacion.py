"""Arma el contexto de la vista de tres paneles (carpetas · lista · lectura)."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db.models import Count, Max, Q
from django.urls import reverse
from django.utils import timezone

from .cuentas import GESTIONA, cuentas_de, permite, roles_de
from .enlaces import url_adjunto, url_visor

LIMITE_MINIATURA = 15 * 1024 * 1024  # más grande: se muestra solo el icono del tipo
from .mensajeria import registrar_evento
from .tipos_archivo import tipo_de, tipo_vista_previa
from .sanitizar import bloquear_imagenes_remotas, reemplazar_cid, tiene_imagenes_remotas
from .vista_documento import es_documento_previo
from . import seguimiento
from trabajadores.permissions import trabajador_tiene_permiso
from .models import (
    AccesoCuenta, Adjunto, Asignacion, Carpeta, Etiqueta, EventoMensaje, Hilo, Mensaje, PlantillaRespuesta,
    RequerimientoEnsayo, VinculoHilo,
)

POR_PAGINA = 40


def nombre_usuario(user):
    if user is None:
        return 'Sistema'
    perfil = getattr(user, 'trabajadorprofile', None)
    return getattr(perfil, 'nombre_completo', '') or user.get_full_name() or user.username


def panel_cuentas(user):
    """Cuentas del usuario con sus carpetas y contadores (panel izquierdo)."""
    cuentas = sorted(cuentas_de(user), key=lambda c: (not c.personal, c.nombre.lower()))  # personales primero
    carpetas = (
        Carpeta.objects.filter(cuenta__in=cuentas)
        .annotate(
            no_leidos=Count('mensajes', filter=Q(mensajes__leido=False) & (
                Q(mensajes__enviado_por__isnull=True) | ~Q(mensajes__enviado_por=user.pk))),
            total=Count('mensajes'),
            fallidos=Count('mensajes', filter=Q(mensajes__estado_envio=Mensaje.FALLIDO)),
        )
        .order_by('orden', 'nombre')
    )
    por_cuenta = {}
    for c in carpetas:
        # Qué número mostrar: no leídos, salvo salida/borradores (total).
        c.contador = c.total if c.tipo in ('salida', 'borradores') else c.no_leidos
        por_cuenta.setdefault(c.cuenta_id, []).append(c)
    roles = roles_de(user)
    for cuenta in cuentas:
        cuenta.lista_carpetas = por_cuenta.get(cuenta.pk, [])
        cuenta.rol = roles.get(cuenta.pk)
        cuenta.puede_gestionar = permite(cuenta.rol, GESTIONA)
    return cuentas


def cuerpo_para_mostrar(mensaje, imagenes, url=url_adjunto):
    """HTML ya sanitizado del mensaje, con las imágenes cid: apuntando a su enlace
    firmado (`url(adjunto)`) y, si `imagenes` es False, sin imágenes remotas."""
    html = mensaje.cuerpo_html
    if not imagenes:  # antes de poner los cid: así su enlace (aunque sea absoluto) nunca se bloquea
        html, _ = bloquear_imagenes_remotas(html)
    por_cid = {a.content_id.strip('<>'): a for a in mensaje.adjuntos.exclude(content_id='')}
    return reemplazar_cid(html, lambda cid: url(por_cid[cid]) if cid in por_cid else None)


def filas_de_hilos(request, filtro, url_base, seleccionado=None, por_pagina=POR_PAGINA):
    """Lista agrupada por conversación: una fila por hilo con su último mensaje.

    `filtro`: dict de lookups sobre Mensaje (p. ej. {'carpeta': carpeta}).
    """
    usuario = request.user
    # Lo que la propia persona envió a otra cuenta suya (p. ej. de su cuenta personal a informes@) no le
    # aparece como recibido: ya lo tiene en Enviados. Los demás de esa cuenta sí lo ven.
    filtro_mensajes = Q(**{f'mensajes__{k}': v for k, v in filtro.items()}) & (
        Q(mensajes__enviado_por__isnull=True) | ~Q(mensajes__enviado_por=usuario.pk))
    hilos = (
        Hilo.objects.filter(cuenta__in=cuentas_de(usuario).values('pk'))
        .annotate(
            ultima=Max('mensajes__fecha', filter=filtro_mensajes),
            n=Count('mensajes', filter=filtro_mensajes, distinct=True),
            sin_leer=Count('mensajes', filter=filtro_mensajes & Q(mensajes__leido=False), distinct=True),
            con_adjuntos=Count('mensajes', filter=filtro_mensajes & Q(mensajes__tiene_adjuntos=True), distinct=True),
        )
        .filter(n__gt=0)
        .select_related('cuenta', 'asignacion__asignado_a__trabajadorprofile')
        .prefetch_related('etiquetas')
        .order_by('-fijado', '-fijado_en', '-ultima')
    )
    hilos = aplicar_filtros(hilos, request)
    pagina = Paginator(hilos, por_pagina).get_page(request.GET.get('p'))
    ids = [h.pk for h in pagina]
    ultimos = {}
    consulta = Mensaje.objects.filter(hilo__in=ids, **filtro).exclude(enviado_por=usuario.pk)
    for m in consulta.order_by('hilo_id', '-fecha').only(
        'pk', 'hilo_id', 'de', 'de_nombre', 'para', 'asunto', 'vista_previa', 'fecha', 'estado_envio', 'ultimo_error',
    ):
        ultimos.setdefault(m.hilo_id, m)
    # Tipos de archivo de cada conversación (máx. 3 etiquetas distintas por fila).
    tipos = {}
    adjuntos = Adjunto.objects.filter(
        incrustado=False, mensaje__hilo__in=ids, **{f'mensaje__{k}': v for k, v in filtro.items()},
    ).exclude(mensaje__enviado_por=usuario.pk).order_by('mensaje__fecha', 'pk').values_list('mensaje__hilo_id', 'nombre', 'tipo_mime')
    chips, totales = {}, {}
    for hilo_id, nombre, mime in adjuntos:
        clave, etiqueta = tipo_de(nombre, mime)
        vistos = tipos.setdefault(hilo_id, {})
        if clave not in vistos and len(vistos) < 3:
            vistos[clave] = {'clave': clave, 'etiqueta': etiqueta}
        totales[hilo_id] = totales.get(hilo_id, 0) + 1
        if len(chips.setdefault(hilo_id, [])) < 2:
            chips[hilo_id].append({'clave': clave, 'etiqueta': etiqueta, 'nombre': nombre})
    filas = []
    for h in pagina:
        m = ultimos.get(h.pk)
        if m is None:
            continue
        filas.append({
            'hilo': h, 'mensaje': m, 'n': h.n, 'no_leido': h.sin_leer > 0, 'adjunto': h.con_adjuntos > 0,
            'tipos': list(tipos.get(h.pk, {}).values()),
            'adjuntos_chips': chips.get(h.pk, []),
            'adjuntos_extra': max(totales.get(h.pk, 0) - len(chips.get(h.pk, [])), 0),
            'n_adjuntos': totales.get(h.pk, 0),
            'asignacion': getattr(h, 'asignacion', None), 'seleccionado': h.pk == seleccionado,
            'vencido': seguimiento.esta_vencido(getattr(h, 'asignacion', None)),
            'etiquetas': list(h.etiquetas.all()),
            'url': f'{url_base}{"&" if "?" in url_base else "?"}h={h.pk}' + (f'&p={pagina.number}' if pagina.number > 1 else ''),
            'url_completa': reverse('mensaje', urlconf='grupovicaf.urls_correo', args=[m.pk]),
            'enviado': m.estado_envio != Mensaje.RECIBIDO,
        })
    return filas, pagina


FILTROS_LISTA = ('asignado', 'estado', 'etiqueta', 'prioridad', 'vencidos')


def filtros_activos(request):
    """Parámetros de filtro de la lista que vienen en la URL (solo los que tienen valor)."""
    return {k: request.GET[k] for k in FILTROS_LISTA if request.GET.get(k)}


def aplicar_filtros(hilos, request):
    """Responsable, estado, etiqueta, prioridad y vencidos sobre la lista de conversaciones."""
    g = request.GET
    asignado = g.get('asignado', '')
    if asignado == 'ninguno':
        hilos = hilos.filter(Q(asignacion__isnull=True) | Q(asignacion__asignado_a__isnull=True))
    elif asignado == 'yo':
        hilos = hilos.filter(asignacion__asignado_a=request.user)
    elif asignado.isdigit():
        hilos = hilos.filter(asignacion__asignado_a_id=int(asignado))
    if g.get('estado') in dict(Asignacion.ESTADOS):
        hilos = hilos.filter(asignacion__estado=g['estado'])
    if g.get('prioridad') in dict(Asignacion.PRIORIDADES):
        hilos = hilos.filter(asignacion__prioridad=g['prioridad'])
    if (g.get('etiqueta') or '').isdigit():
        hilos = hilos.filter(pk__in=Hilo.objects.filter(etiquetas__pk=int(g['etiqueta'])).values('pk'))
    if g.get('vencidos') == '1':
        hilos = hilos.filter(asignacion__estado__in=Asignacion.ESTADOS_ABIERTOS, asignacion__vence_en__lte=timezone.now())
    return hilos


def resumen_responsables(cuenta, carpeta):
    """Cuántas conversaciones de la bandeja tiene cada responsable y cuántas no tienen dueño."""
    base = Hilo.objects.filter(cuenta=cuenta, mensajes__carpeta=carpeta).distinct()
    sin_asignar = base.filter(Q(asignacion__isnull=True) | Q(asignacion__asignado_a__isnull=True)).count()
    abiertas = base.filter(asignacion__estado__in=Asignacion.ESTADOS_ABIERTOS, asignacion__asignado_a__isnull=False)
    por_persona = (
        Asignacion.objects.filter(hilo__in=abiertas, estado__in=Asignacion.ESTADOS_ABIERTOS)
        .values('asignado_a').annotate(n=Count('hilo', distinct=True))
    )
    usuarios = get_user_model().objects.filter(pk__in=[p['asignado_a'] for p in por_persona]).select_related('trabajadorprofile')
    nombres = {u.pk: nombre_usuario(u) for u in usuarios}
    personas = sorted(
        ({'id': p['asignado_a'], 'nombre': nombres.get(p['asignado_a'], '—'), 'n': p['n']} for p in por_persona),
        key=lambda d: d['nombre'],
    )
    return {'sin_asignar': sin_asignar, 'personas': personas}


RAPIDAS = (
    ('Confirmar recepción', 'Confirmar recepción', 'check'),
    ('Informar plazo de entrega', 'Informar plazo ({horas} h)', 'reloj'),
    ('Resultados disponibles', 'Resultados listos', 'documento'),
)


def plantillas_rapidas(horas):
    """Botones de respuesta rápida: (id, texto, icono) de las plantillas más usadas."""
    por_nombre = {p.nombre: p for p in PlantillaRespuesta.objects.filter(activa=True)}
    return [(por_nombre[n].pk, texto.format(horas=horas), icono) for n, texto, icono in RAPIDAS if n in por_nombre]


def abrir_hilo(request, hilo, carpeta_actual=None):
    """Mensajes del hilo, participantes, actividad y opciones (panel derecho)."""
    usuario = request.user
    rol = roles_de(usuario).get(hilo.cuenta_id)
    ocultas = {'papelera', 'spam'} - ({carpeta_actual.tipo} if carpeta_actual else set())
    mensajes = list(
        hilo.mensajes.exclude(carpeta__tipo__in=ocultas).exclude(estado_envio=Mensaje.BORRADOR)
        .select_related('carpeta', 'creado_por').prefetch_related('adjuntos').order_by('fecha')
    )
    if not mensajes:
        return None
    no_leidos = [m.pk for m in mensajes if not m.leido]
    if no_leidos:
        Mensaje.objects.filter(pk__in=no_leidos).update(leido=True)
    hace_poco = timezone.now() - timedelta(minutes=30)
    if not hilo.eventos.filter(usuario=usuario, tipo=EventoMensaje.ABRIO, creado_en__gte=hace_poco).exists():
        registrar_evento(hilo, EventoMensaje.ABRIO, usuario, mensajes[-1])

    for m in mensajes:
        m.lista_adjuntos = [
            {'nombre': a.nombre, 'tamano': a.tamano, 'url': url_adjunto(a), 'es_imagen': a.es_imagen,
             'tipo_mime': a.tipo_mime, 'url_visor': url_visor(a),
             'tipo_clave': tipo_de(a.nombre, a.tipo_mime)[0], 'tipo_etiqueta': tipo_de(a.nombre, a.tipo_mime)[1],
             'es_pdf': tipo_vista_previa(a.nombre, a.tipo_mime) == 'application/pdf',
             'es_office': es_documento_previo(a.nombre),
             'miniatura_ok': a.tamano <= LIMITE_MINIATURA,
             'url_ver': url_adjunto(a) + '?ver=1' if (tipo_vista_previa(a.nombre, a.tipo_mime) or es_documento_previo(a.nombre)) else ''}
            for a in m.adjuntos.all() if not a.incrustado
        ]
        m.lista_para = ', '.join(d.get('nombre') or d['correo'] for d in m.para)
        m.lista_cc = ', '.join(d.get('nombre') or d['correo'] for d in m.cc)
        m.grupos_destinatarios = destinatarios_de(m)
        m.imagenes_remotas = tiene_imagenes_remotas(m.cuerpo_html)

    eventos = list(hilo.eventos.select_related('usuario__trabajadorprofile').order_by('-creado_en')[:50])
    intervinientes = {}
    for e in reversed(eventos):
        if e.usuario_id:
            datos = intervinientes.setdefault(e.usuario_id, {'nombre': nombre_usuario(e.usuario), 'acciones': []})
            accion = e.get_tipo_display()
            if accion not in datos['acciones']:
                datos['acciones'].append(accion)
    asignables = get_user_model().objects.filter(
        accesos_correo__cuenta=hilo.cuenta, accesos_correo__rol__in=[AccesoCuenta.GESTIONA, AccesoCuenta.ADMINISTRA],
    ).select_related('trabajadorprofile').order_by('username')
    vinculos = seguimiento.vinculos_con_url(request, hilo)
    return {
        'hilo': hilo,
        'mensajes': mensajes,
        'ultimo': mensajes[-1],
        'participantes': hilo.participantes.select_related('cliente').order_by('nombre', 'correo'),
        'intervinientes': list(intervinientes.values()),
        'eventos': [{'quien': nombre_usuario(e.usuario), 'que': e.get_tipo_display(), 'cuando': e.creado_en,
                     'detalle': e.detalle, 'tipo': e.tipo} for e in eventos],
        'asignacion': getattr(hilo, 'asignacion', None),
        'vencido': seguimiento.esta_vencido(getattr(hilo, 'asignacion', None)),
        'estados': Asignacion.ESTADOS[:5],
        'prioridades': Asignacion.PRIORIDADES,
        'etiquetas_todas': list(Etiqueta.objects.all()),
        'etiquetas_hilo': set(hilo.etiquetas.values_list('pk', flat=True)),
        'notas': list(hilo.notas.select_related('autor__trabajadorprofile')),
        'tareas': list(hilo.tareas.select_related('responsable__trabajadorprofile')),
        'vinculos': vinculos,
        'tipos_vinculo': VinculoHilo.TIPOS,
        'requerimientos': list(hilo.requerimientos.exclude(estado=RequerimientoEnsayo.ANULADO)),
        'plazo_cuenta_horas': hilo.cuenta.plazo_respuesta_horas,
        'tareas_pendientes': sum(1 for t in hilo.tareas.all() if not t.hecha),
        'plantillas_rapidas': plantillas_rapidas(hilo.cuenta.plazo_respuesta_horas),
        'asignables': [(u.pk, nombre_usuario(u)) for u in asignables],
        'carpetas_destino': hilo.cuenta.carpetas.order_by('orden', 'nombre'),
        'puede_gestionar': permite(rol, GESTIONA),
        # «+ Cotización» (HU-LIMS-50): gestiona la cuenta y puede crear cotizaciones en el LIMS.
        'puede_cotizar': permite(rol, GESTIONA) and trabajador_tiene_permiso(usuario, 'cotizaciones.crear'),
        'cotizaciones': [v for v in vinculos if v['vinculo'].tipo == VinculoHilo.COTIZACION],
        'tarea_fecha': timezone.localdate() + timedelta(days=1),
    }


def destinatarios_de(mensaje):
    """Para/CC/CCO completos para desplegar en la cabecera del mensaje.

    Cada grupo trae sus direcciones y el texto que copia el botón «Copiar»
    (solo los correos, separados por coma: se pega tal cual en Para de otro correo).
    """
    grupos = []
    for etiqueta, lista in (('Para', mensaje.para), ('CC', mensaje.cc), ('CCO', mensaje.cco)):
        personas = [{'nombre': (d.get('nombre') or '').strip(), 'correo': d['correo']}
                    for d in (lista or []) if d.get('correo')]
        if personas:
            grupos.append({'tipo': etiqueta, 'personas': personas,
                           'copiar': ', '.join(p['correo'] for p in personas)})
    return grupos
