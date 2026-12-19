"""Reglas de no conformidades y quejas (HU-LIMS-72 y 73). Las vistas y el portal solo llaman aquí."""
from django.db import transaction
from django.utils import timezone

from trabajadores.permissions import trabajador_tiene_permiso

from .models import AccionNC, BitacoraCalidad, NoConformidad, Queja

PERMISO_VER = 'calidad.ver'
PERMISO_GESTIONAR = 'calidad.gestionar'
DIAS_QUEJA_ABIERTA = 15


class ReglaCalidad(Exception):
    pass


def puede_gestionar(user):
    return trabajador_tiene_permiso(user, PERMISO_GESTIONAR)


def puede_ver(user):
    return puede_gestionar(user) or trabajador_tiene_permiso(user, PERMISO_VER)


def perfil_de(user):
    return getattr(user, 'trabajadorprofile', None) if user and user.is_authenticated else None


def puede_reportar(user):
    """Cualquier trabajador del laboratorio puede reportar una NC (§7.10: lo detecta quien lo ve)."""
    return perfil_de(user) is not None or getattr(user, 'is_superuser', False)


def _bitacora(usuario, accion, detalle='', nc=None, queja=None):
    BitacoraCalidad.objects.create(usuario=usuario if usuario and usuario.is_authenticated else None,
                                   accion=accion, detalle=detalle[:2000], nc=nc, queja=queja)


def nc_visibles(user):
    qs = NoConformidad.objects.select_related('equipo', 'solicitud', 'detectada_por')
    if puede_ver(user):
        return qs
    perfil = perfil_de(user)
    return qs.filter(detectada_por=perfil) if perfil else qs.none()


# --- No conformidades -------------------------------------------------------

@transaction.atomic
def abrir_nc(origen, perfil, descripcion, usuario=None, solicitud=None, detalle=None, equipo=None, queja=None):
    descripcion = (descripcion or '').strip()
    if len(descripcion) < 10:
        raise ReglaCalidad("Describe la no conformidad (al menos 10 caracteres).")
    if origen not in dict(NoConformidad.ORIGENES):
        raise ReglaCalidad("Origen no válido.")
    if detalle is not None and solicitud is None:
        solicitud = detalle.solicitud
    nc = NoConformidad.objects.create(
        origen=origen, descripcion=descripcion, detectada_por=perfil, solicitud=solicitud, detalle=detalle,
        equipo=equipo, queja=queja,
    )
    _bitacora(usuario or getattr(perfil, 'user', None), 'Abierta', descripcion, nc=nc)
    from .tasks import avisar_nc_abierta
    transaction.on_commit(lambda: avisar_nc_abierta.delay(nc.pk))
    return nc


def _exigir_gestion(user, nc):
    if not puede_gestionar(user):
        raise ReglaCalidad("Solo quien gestiona la calidad puede cambiar el estado de una no conformidad.")
    if nc.cerrada:
        raise ReglaCalidad("La no conformidad ya está cerrada.")


@transaction.atomic
def evaluar_impacto(nc, user, afecta_resultados, avisar_cliente, texto):
    _exigir_gestion(user, nc)
    if afecta_resultados is None or avisar_cliente is None:
        raise ReglaCalidad("Responde si afecta resultados entregados y si se avisará al cliente.")
    nc.afecta_resultados = afecta_resultados
    nc.avisar_cliente = avisar_cliente
    nc.evaluacion_impacto = (texto or '').strip()
    nc.estado = NoConformidad.ESTADO_ANALISIS
    nc.save(update_fields=['afecta_resultados', 'avisar_cliente', 'evaluacion_impacto', 'estado'])
    _bitacora(user, 'Impacto evaluado',
              f"Afecta resultados: {'sí' if afecta_resultados else 'no'} · Avisar al cliente: "
              f"{'sí' if avisar_cliente else 'no'}. {nc.evaluacion_impacto}", nc=nc)
    return nc


@transaction.atomic
def registrar_causa(nc, user, texto):
    _exigir_gestion(user, nc)
    texto = (texto or '').strip()
    if len(texto) < 10:
        raise ReglaCalidad("Escribe el análisis de causa (al menos 10 caracteres).")
    if nc.estado == NoConformidad.ESTADO_ABIERTA:
        raise ReglaCalidad("Primero evalúa el impacto.")
    nc.analisis_causa = texto
    nc.save(update_fields=['analisis_causa'])
    _bitacora(user, 'Análisis de causa', texto, nc=nc)
    return nc


@transaction.atomic
def agregar_accion(nc, user, tipo, descripcion, responsable, fecha_limite):
    _exigir_gestion(user, nc)
    if not nc.analisis_causa:
        raise ReglaCalidad("Registra el análisis de causa antes de las acciones.")
    if tipo not in dict(AccionNC.TIPOS) or not (descripcion or '').strip() or responsable is None or not fecha_limite:
        raise ReglaCalidad("La acción necesita tipo, descripción, responsable y fecha límite.")
    accion = AccionNC.objects.create(nc=nc, tipo=tipo, descripcion=descripcion.strip(), responsable=responsable,
                                     fecha_limite=fecha_limite)
    nc.estado = NoConformidad.ESTADO_ACCION
    nc.save(update_fields=['estado'])
    _bitacora(user, 'Acción agregada',
              f"{accion.get_tipo_display()}: {accion.descripcion} · {responsable.nombre_completo} · "
              f"hasta {fecha_limite:%d/%m/%Y}", nc=nc)
    from .tasks import avisar_accion_asignada
    transaction.on_commit(lambda: avisar_accion_asignada.delay(accion.pk))
    return accion


@transaction.atomic
def marcar_accion_hecha(accion, user, evidencia):
    nc = accion.nc
    perfil = perfil_de(user)
    if not (puede_gestionar(user) or (perfil and accion.responsable_id == perfil.pk)):
        raise ReglaCalidad("Solo el responsable de la acción o quien gestiona la calidad la marca como hecha.")
    if nc.cerrada or accion.hecha:
        raise ReglaCalidad("La acción ya está cerrada.")
    accion.hecha = True
    accion.hecha_en = timezone.now()
    accion.evidencia = (evidencia or '').strip()
    accion.save(update_fields=['hecha', 'hecha_en', 'evidencia'])
    _bitacora(user, 'Acción hecha', f"{accion.descripcion}. Evidencia: {accion.evidencia}", nc=nc)
    if not nc.acciones.filter(hecha=False).exists():
        nc.estado = NoConformidad.ESTADO_VERIFICACION
        nc.save(update_fields=['estado'])
        _bitacora(user, 'Lista para verificar la eficacia', nc=nc)
    return accion


@transaction.atomic
def verificar_y_cerrar(nc, user, resultado, detalle, fecha):
    _exigir_gestion(user, nc)
    if nc.estado != NoConformidad.ESTADO_VERIFICACION:
        raise ReglaCalidad("Solo se verifica cuando todas las acciones están hechas.")
    if resultado not in dict(NoConformidad.RESULTADOS_VERIFICACION) or not fecha:
        raise ReglaCalidad("Indica la fecha y si las acciones fueron eficaces.")
    nc.verificacion_resultado = resultado
    nc.verificacion_detalle = (detalle or '').strip()
    nc.verificacion_fecha = fecha
    nc.verificacion_por = perfil_de(user)
    if resultado == NoConformidad.EFICAZ:
        nc.estado = NoConformidad.ESTADO_CERRADA
        nc.cerrada_en = timezone.now()
        texto = 'Cerrada (acciones eficaces)'
    else:
        # No eficaz: vuelve al análisis para plantear acciones nuevas.
        nc.estado = NoConformidad.ESTADO_ANALISIS
        texto = 'Verificación no eficaz: vuelve al análisis'
    nc.save(update_fields=['verificacion_resultado', 'verificacion_detalle', 'verificacion_fecha',
                           'verificacion_por', 'estado', 'cerrada_en'])
    _bitacora(user, texto, nc.verificacion_detalle, nc=nc)
    return nc


# --- Quejas -----------------------------------------------------------------

@transaction.atomic
def registrar_queja(cliente, canal, descripcion, usuario=None, proyecto=None, informe=None, contacto='',
                    correo_contacto=''):
    descripcion = (descripcion or '').strip()
    if len(descripcion) < 10:
        raise ReglaCalidad("Describe la queja (al menos 10 caracteres).")
    if canal not in dict(Queja.CANALES):
        raise ReglaCalidad("Canal no válido.")
    if informe is not None and proyecto is None:
        from proyectos.models import Proyecto
        proyecto = Proyecto.objects.filter(cotizacion_id=informe.solicitud.cotizacion_id).first()
    queja = Queja.objects.create(
        cliente=cliente, canal=canal, descripcion=descripcion, proyecto=proyecto, informe=informe,
        contacto=(contacto or '')[:150], correo_contacto=correo_contacto or '', registrada_por=usuario,
    )
    _bitacora(usuario, 'Recibida', f"Canal: {queja.get_canal_display()}. {descripcion}", queja=queja)
    from .tasks import avisar_queja_recibida
    transaction.on_commit(lambda: avisar_queja_recibida.delay(queja.pk))
    return queja


def ejecutores_de_queja(queja):
    """Trabajadores que ejecutaron los ensayos cuestionados (no pueden resolver la queja)."""
    from proyectos.models import ResultadoEnsayo
    if queja.informe_id:
        qs = ResultadoEnsayo.objects.filter(detalle__solicitud_id=queja.informe.solicitud_id)
    elif queja.proyecto_id:
        qs = ResultadoEnsayo.objects.filter(detalle__solicitud__cotizacion_id=queja.proyecto.cotizacion_id)
    else:
        return set()
    return set(qs.exclude(tecnico_id=None).values_list('tecnico_id', flat=True))


def _exigir_imparcial(user, queja):
    if not puede_gestionar(user):
        raise ReglaCalidad("Solo quien gestiona la calidad puede tratar una queja.")
    perfil = perfil_de(user)
    if perfil and perfil.pk in ejecutores_de_queja(queja):
        raise ReglaCalidad("No puedes tratar una queja sobre ensayos que ejecutaste tú.")
    if not queja.abierta:
        raise ReglaCalidad("La queja ya está cerrada.")


@transaction.atomic
def decidir_queja(queja, user, procede, motivo, responsable=None):
    _exigir_imparcial(user, queja)
    if queja.estado != Queja.ESTADO_RECIBIDA:
        raise ReglaCalidad("Ya se decidió si la queja procede.")
    if procede is None or not (motivo or '').strip():
        raise ReglaCalidad("Indica si procede y por qué.")
    if responsable is not None and responsable.pk in ejecutores_de_queja(queja):
        raise ReglaCalidad("El responsable no puede ser quien ejecutó los ensayos cuestionados.")
    queja.procede = procede
    queja.motivo_decision = motivo.strip()
    queja.responsable = responsable or perfil_de(user)
    queja.estado = Queja.ESTADO_TRATAMIENTO
    queja.save(update_fields=['procede', 'motivo_decision', 'responsable', 'estado'])
    _bitacora(user, 'Procede' if procede else 'No procede', queja.motivo_decision, queja=queja)
    nc = None
    if procede:
        nc = abrir_nc('queja', perfil_de(user), f"Queja {queja.codigo}: {queja.descripcion}", usuario=user,
                      solicitud=queja.informe.solicitud if queja.informe_id else None, queja=queja)
    return nc


@transaction.atomic
def responder_queja(queja, user, respuesta, enviar=True):
    _exigir_imparcial(user, queja)
    if queja.estado != Queja.ESTADO_TRATAMIENTO:
        raise ReglaCalidad("Primero decide si la queja procede.")
    respuesta = (respuesta or '').strip()
    if len(respuesta) < 10:
        raise ReglaCalidad("Escribe la respuesta al cliente (al menos 10 caracteres).")
    queja.respuesta = respuesta
    queja.respondida_en = timezone.now()
    queja.estado = Queja.ESTADO_CERRADA
    queja.cerrada_en = queja.respondida_en
    queja.save(update_fields=['respuesta', 'respondida_en', 'estado', 'cerrada_en'])
    _bitacora(user, 'Respondida y cerrada', respuesta, queja=queja)
    if enviar and queja.correo_contacto:
        from .tasks import enviar_respuesta_queja
        transaction.on_commit(lambda: enviar_respuesta_queja.delay(queja.pk))
    return queja
