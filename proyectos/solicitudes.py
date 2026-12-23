"""Solicitud de ensayo: reglas compartidas por el LIMS web y la API de la app.

[Decisión Gerente 2026-12-10] Como con las recepciones (`proyectos/recepciones.py`), el guardado
salió de la vista `gestionar_solicitud_ensayo` para que la web y la app (`api/ensayos.py`) usen
la misma regla:

- Una solicitud por recepción (la última de la cotización); a ella se asignan muestras de todas
  las recepciones de la cotización.
- Una línea por muestra y ensayo; lo ya guardado no se repite.
- Ensayo «x<pk>» = adicional del catálogo: usa la línea de la cotización o crea una con precio 0
  (requiere `ensayos.editar`).
- Lo ya asignado se corrige (técnico, entrega) o se quita solo si la línea no tiene resultado.
- Código SOL-<n.º de oferta>-<año>-NNN.
"""
from datetime import datetime
from decimal import Decimal

from django.db import transaction
from django.db.models import Max
from django.shortcuts import get_object_or_404
from django.utils import timezone

from core.models import siguiente_correlativo
from servicios.models import Cotizacion, CotizacionDetalle, CotizacionGrupo, Servicio
from trabajadores.models import TrabajadorProfile
from trabajadores.permissions import trabajador_tiene_permiso, ve_todos_los_ensayos

from .models import (
    DetalleSolicitudEnsayo, IncidenciaSolicitud, MuestraDetalle, Proyecto, RecepcionMuestra, SolicitudEnsayo, lineas_por_unidad,
)
from .tipos_ensayo import siglas_para

GRUPO_ENSAYOS_ADICIONALES = 'Ensayos adicionales (agregados en la solicitud)'

ETAPAS_SOLICITUD = [
    ('iniciar', 'Por iniciar'),
    ('registrar', 'Por registrar'),
    ('proceso', 'En proceso'),
    ('terminados', 'Terminados'),
]
# Orden de la lista: primero lo que falta registrar y lo que está en proceso, luego lo por iniciar.
ORDEN_ETAPAS_LISTA = {'registrar': 0, 'proceso': 1, 'iniciar': 2, 'terminados': 3}


class SolicitudInvalida(Exception):
    """El mensaje se muestra tal cual a la persona."""


def etapa_solicitud(s):
    """Etapa según lo registrado: por iniciar, por registrar (en marcha y sin ningún ensayo
    registrado, o sea terminado), en proceso (al menos uno registrado) o terminados.

    `s` necesita la anotación `n_terminados`.
    """
    if s.estado == 'finalizado':
        return 'terminados'
    if s.estado == 'pendiente':
        return 'iniciar'
    return 'proceso' if s.n_terminados else 'registrar'


def puede_ver_solicitud(user, solicitud):
    return ve_todos_los_ensayos(user) or solicitud.detalles.filter(tecnico_asignado__user=user).exists()


def detalle_adicional(cotizacion, servicio_pk, cache):
    """Línea de la cotización para un ensayo que el cliente no tenía cotizado.

    Si el servicio ya está en la oferta se usa esa línea. Si no, se agrega a un grupo «Ensayos
    adicionales» con precio 0: queda a la vista en la cotización para que se le ponga precio después,
    y la solicitud puede apuntar a una línea como cualquier otro ensayo.
    """
    if servicio_pk in cache:
        return cache[servicio_pk]
    servicio = Servicio.objects.filter(pk=servicio_pk).select_related('norma', 'metodo').first()
    detalle = None
    if servicio is not None:
        detalle = CotizacionDetalle.objects.filter(grupo__cotizacion=cotizacion, servicio=servicio).first()
        if detalle is None:
            grupo = CotizacionGrupo.objects.filter(cotizacion=cotizacion, nombre_grupo=GRUPO_ENSAYOS_ADICIONALES).first()
            if grupo is None:
                orden = (CotizacionGrupo.objects.filter(cotizacion=cotizacion).aggregate(m=Max('orden'))['m'] or 0) + 1
                grupo = CotizacionGrupo.objects.create(
                    cotizacion=cotizacion, nombre_grupo=GRUPO_ENSAYOS_ADICIONALES, orden=orden)
            detalle = CotizacionDetalle.objects.create(
                grupo=grupo, servicio=servicio,
                descripcion_especifica='Ensayo adicional agregado al registrar la solicitud de ensayo (sin precio en la oferta).',
                unidad_medida=servicio.unidad_base or 'Ensayo', cantidad=1, precio_unitario=Decimal('0.00'),
            )
    cache[servicio_pk] = detalle
    return detalle


def recepcion_de(cotizacion_id):
    """La recepción a la que cuelga la solicitud: la última de la cotización."""
    return RecepcionMuestra.objects.filter(cotizacion_id=cotizacion_id).order_by('-id').first()


def solicitud_de(cotizacion_id):
    recepcion = recepcion_de(cotizacion_id)
    return SolicitudEnsayo.objects.filter(recepcion=recepcion).first() if recepcion else None


def estado_asignacion(cotizacion):
    """Lo que necesita la pantalla «Asignar ensayos»: lo ya asignado, los ensayos pendientes de la
    cotización y sus muestras (antes vivía en `api_obtener_detalles_cotizacion`)."""
    solicitud_existente = solicitud_de(cotizacion.pk)

    detalles_asignados = []
    # Por línea de la cotización: cuántas filas ya se guardaron y con qué muestras (en todas sus solicitudes).
    hechas = lineas_por_unidad(cotizacion.pk)

    if solicitud_existente:
        detalles_qs = solicitud_existente.detalles.select_related(
            'muestra',
            'servicio_cotizado__servicio',
            'tecnico_asignado'
        ).order_by('id')

        ids_con_resultado = set(
            solicitud_existente.detalles.filter(resultado__isnull=False).values_list('id', flat=True)
        )
        for d in detalles_qs:
            detalles_asignados.append({
                'detalle_id': d.id,
                'muestra_id': d.muestra_id,
                'muestra_codigo': d.muestra.codigo_laboratorio if d.muestra else '',
                'servicio_cotizado_id': d.servicio_cotizado_id,
                'cotizadas': int(d.servicio_cotizado.cantidad or 1) if d.servicio_cotizado_id else 1,
                'nombre_servicio': d.servicio_cotizado.servicio.nombre if d.servicio_cotizado and d.servicio_cotizado.servicio else "Servicio",
                'norma': d.norma or '',
                'metodo': d.metodo or '',
                'tecnico_id': d.tecnico_asignado_id or '',
                'tecnico_nombre': d.tecnico_asignado.nombre_completo if d.tecnico_asignado else '-- Sin Asignar --',
                'fecha_entrega': d.fecha_entrega_programada.strftime('%Y-%m-%d') if d.fecha_entrega_programada else '',
                'bloqueado': d.id in ids_con_resultado,
            })

    detalles_cotizacion = CotizacionDetalle.objects.filter(
        grupo__cotizacion=cotizacion
    ).select_related('servicio').order_by('id')

    servicios_pendientes = []

    for item in detalles_cotizacion:
        # Un ensayo sigue pendiente mientras le falten unidades de la cotización (6 cotizadas y 1 guardada → 5 filas
        # más); solo deja de estarlo cuando ya tiene todas (Decisión Gerente 2026-12-10).
        cotizadas = int(item.cantidad or 1)
        faltan = cotizadas - hechas.get(item.id, (0, []))[0]
        if faltan <= 0:
            continue
        norma = item.norma_manual or (item.servicio.norma if item.servicio else "")
        metodo = item.metodo_manual or (item.servicio.metodo if item.servicio else "")

        servicios_pendientes.append({
            'cotizacion_detalle_id': item.id,
            'servicio_id': item.servicio.id if item.servicio else None,
            'nombre_servicio': item.servicio.nombre if item.servicio else "Servicio Especial",
            'norma': str(norma or ''),
            'metodo': str(metodo or ''),
            # Cuántas filas abre «Asignar ensayos»: una por unidad cotizada que aún falta (Decisión Gerente 2026-12-10).
            'cantidad': faltan,
            'cotizadas': cotizadas,
            # Muestras que ya tienen este ensayo: el prellenado no las repite.
            'muestras_asignadas': hechas.get(item.id, (0, []))[1],
            # Tipos de muestra que le corresponden (siglas): el prellenado los toma primero (proyectos/tipos_ensayo.py).
            'tipos_muestra': siglas_para(item.servicio.codigo_facturacion if item.servicio else ''),
        })

    muestras = list(
        MuestraDetalle.objects.filter(
            recepcion__cotizacion=cotizacion
        ).order_by('codigo_laboratorio').values(
            'id', 'codigo_laboratorio', 'descripcion',
            'tipo_muestra__nombre', 'tipo_muestra__sigla',
            'codigo_cliente', 'elemento_estructural',
        )[:500]
    )

    return {
        'solicitud': solicitud_existente,
        'solicitud_existente_id': solicitud_existente.id if solicitud_existente else None,
        'detalles_asignados': detalles_asignados,
        'servicios_pendientes': servicios_pendientes,
        'muestras': muestras,
        'bloquear_cotizacion': len(servicios_pendientes) == 0 and len(detalles_asignados) > 0,
    }


def guardar_solicitud(user, datos, solicitud=None):
    """Guarda la solicitud como la pantalla de escritorio. `datos` tiene `get`/`getlist` (request.POST
    o un MultiValueDict armado por la API) con los mismos nombres del formulario web.

    Devuelve (solicitud, bloqueadas, omitidas). Lanza SolicitudInvalida con el mensaje para mostrar.
    """
    perfil_trabajador = TrabajadorProfile.objects.filter(user=user).first()

    if not perfil_trabajador:
        raise SolicitudInvalida(
            "Tu usuario no tiene un perfil de trabajador asociado. Contacta al administrador antes de registrar ensayos."
        )

    cotizacion_id = datos.get('cotizacion')
    fecha_solicitud_raw = datos.get('fecha_solicitud')
    fecha_entrega_cabecera_raw = datos.get('fecha_entrega_programada')

    if not cotizacion_id:
        raise SolicitudInvalida("Debe seleccionar una Cotización.")

    try:
        fecha_solicitud = (
            datetime.strptime(fecha_solicitud_raw, "%Y-%m-%d").date()
            if fecha_solicitud_raw else timezone.localdate()
        )
    except ValueError:
        raise SolicitudInvalida("La fecha de solicitud no es válida.")

    if not fecha_entrega_cabecera_raw:
        raise SolicitudInvalida("Debe indicar la fecha de entrega programada.")

    try:
        fecha_entrega_cabecera = datetime.strptime(fecha_entrega_cabecera_raw, "%Y-%m-%d").date()
    except ValueError:
        raise SolicitudInvalida("La fecha de entrega programada no es válida.")

    recepcion = recepcion_de(cotizacion_id)

    if not recepcion:
        raise SolicitudInvalida("No existe una Recepción para esta Cotización.")

    with transaction.atomic():
        if not solicitud:
            solicitud = SolicitudEnsayo.objects.filter(recepcion=recepcion).first()

        if solicitud:
            solicitud.cotizacion_id = cotizacion_id
            solicitud.recepcion = recepcion
            solicitud.fecha_solicitud = fecha_solicitud
            solicitud.fecha_entrega_programada = fecha_entrega_cabecera

            if not solicitud.elaborado_por_id:
                solicitud.elaborado_por = perfil_trabajador

            solicitud.save()
        else:
            cotizacion = get_object_or_404(Cotizacion, pk=cotizacion_id)
            year_part = str(timezone.localdate().year)
            cot_num = cotizacion.numero_oferta.split('-')[-1] if cotizacion.numero_oferta else '000'
            prefix_sol = f'SOL-{cot_num}-{year_part}'

            next_order_num = siguiente_correlativo(
                prefix_sol,
                SolicitudEnsayo.objects.filter(
                    codigo_solicitud__startswith=f'{prefix_sol}-'
                ).values_list('codigo_solicitud', flat=True),
            )

            codigo_solicitud = f'{prefix_sol}-{str(next_order_num).zfill(3)}'

            solicitud = SolicitudEnsayo.objects.create(
                codigo_solicitud=codigo_solicitud,
                recepcion=recepcion,
                cotizacion_id=cotizacion_id,
                fecha_solicitud=fecha_solicitud,
                fecha_entrega_programada=fecha_entrega_cabecera,
                elaborado_por=perfil_trabajador,
                estado='pendiente'
            )

        # Correcciones de lo ya asignado (HU-LIMS-32): técnico y entrega, o quitar la línea.
        # Solo mientras la línea no tenga resultado: después hay trazabilidad (ISO 17025).
        bloqueadas = 0
        if trabajador_tiene_permiso(user, 'ensayos.editar'):
            ids_quitar = [i for i in datos.getlist('quitar_detalle_id[]') if str(i).strip().isdigit()]
            if ids_quitar:
                bloqueadas += solicitud.detalles.filter(pk__in=ids_quitar, resultado__isnull=False).count()
                solicitud.detalles.filter(pk__in=ids_quitar, resultado__isnull=True).delete()
            ed_ids = datos.getlist('edit_detalle_id[]')
            ed_tecs = datos.getlist('edit_tecnico_id[]')
            ed_fechas = datos.getlist('edit_entrega[]')
            for k, did in enumerate(ed_ids):
                if not str(did).strip().isdigit() or k >= len(ed_tecs) or k >= len(ed_fechas):
                    continue
                linea = solicitud.detalles.filter(pk=did).first()
                if not linea:
                    continue
                if DetalleSolicitudEnsayo.objects.filter(pk=linea.pk, resultado__isnull=False).exists():
                    bloqueadas += 1
                    continue
                try:
                    nueva_fecha = datetime.strptime(ed_fechas[k], "%Y-%m-%d").date()
                except ValueError:
                    continue
                if not str(ed_tecs[k]).strip().isdigit():
                    continue
                linea.tecnico_asignado_id = int(ed_tecs[k])
                linea.fecha_entrega_programada = nueva_fecha
                linea.save(update_fields=['tecnico_asignado', 'fecha_entrega_programada'])

        muestras_ids = datos.getlist('muestra_id[]')
        servicios_ids = datos.getlist('servicio_id[]')
        normas = datos.getlist('norma[]')
        metodos = datos.getlist('metodo[]')
        tecnicos_ids = datos.getlist('tecnico_id[]')
        entregas_det = datos.getlist('entrega_detalle[]')

        ids_serv = [s for s in servicios_ids if str(s).strip().isdigit()]  # «x<pk>» = ensayo adicional
        serv_map = {
            str(c.id): c
            for c in CotizacionDetalle.objects.filter(
                id__in=ids_serv,
                grupo__cotizacion_id=cotizacion_id
            ).select_related('servicio')
        }

        muestras_validas = set(
            MuestraDetalle.objects.filter(
                recepcion__cotizacion_id=cotizacion_id
            ).values_list('id', flat=True)
        )

        # Una línea por muestra y ensayo: 10 probetas con el mismo ensayo
        # (compresión) son 10 líneas, no una.
        lineas_ya_guardadas = set(
            solicitud.detalles.values_list('muestra_id', 'servicio_cotizado_id')
        )

        ensayos_list = []
        omitidas = 0
        cotizacion_obj = get_object_or_404(Cotizacion, pk=cotizacion_id)
        extras_cache = {}

        total_filas = max(
            len(muestras_ids),
            len(servicios_ids),
            len(tecnicos_ids),
            len(entregas_det)
        )

        for i in range(total_filas):
            m_id = str(muestras_ids[i]).strip() if i < len(muestras_ids) and muestras_ids[i] else ""
            s_id = str(servicios_ids[i]).strip() if i < len(servicios_ids) and servicios_ids[i] else ""
            tecnico_id = str(tecnicos_ids[i]).strip() if i < len(tecnicos_ids) and tecnicos_ids[i] else ""
            fecha_entrega_det = str(entregas_det[i]).strip() if i < len(entregas_det) and entregas_det[i] else ""

            if not m_id and not s_id and not tecnico_id and not fecha_entrega_det:
                continue

            if not (m_id and s_id and tecnico_id and fecha_entrega_det):
                omitidas += 1
                continue

            es_extra = s_id.lower().startswith('x')
            try:
                m_id_int = int(m_id)
                s_id_int = int(s_id[1:] if es_extra else s_id)
                int(tecnico_id)
            except ValueError:
                omitidas += 1
                continue

            if m_id_int not in muestras_validas:
                omitidas += 1
                continue

            if es_extra:
                # Ensayo que no venía en la cotización (HU-LIMS-48): se busca o crea su línea.
                if not trabajador_tiene_permiso(user, 'ensayos.editar'):
                    omitidas += 1
                    continue
                cot_det = detalle_adicional(cotizacion_obj, s_id_int, extras_cache)
                if not cot_det:
                    omitidas += 1
                    continue
                s_id_int = cot_det.pk
                s_id = str(cot_det.pk)
                serv_map[s_id] = cot_det
            else:
                cot_det = serv_map.get(s_id)

            if (m_id_int, s_id_int) in lineas_ya_guardadas:
                continue

            if not cot_det:
                omitidas += 1
                continue

            try:
                fecha_entrega_det_obj = datetime.strptime(fecha_entrega_det, "%Y-%m-%d").date()
            except ValueError:
                omitidas += 1
                continue

            norma_val = str(normas[i]).strip() if i < len(normas) and normas[i] else ""
            metodo_val = str(metodos[i]).strip() if i < len(metodos) and metodos[i] else ""

            ensayos_list.append(
                DetalleSolicitudEnsayo(
                    solicitud=solicitud,
                    muestra_id=m_id_int,
                    servicio_cotizado_id=s_id_int,
                    descripcion_ensayo=cot_det.servicio.nombre if cot_det.servicio else "Ensayo",
                    norma=norma_val,
                    metodo=metodo_val,
                    tecnico_asignado_id=tecnico_id,
                    fecha_entrega_programada=fecha_entrega_det_obj
                )
            )

            lineas_ya_guardadas.add((m_id_int, s_id_int))

        if ensayos_list:
            DetalleSolicitudEnsayo.objects.bulk_create(ensayos_list)

        inc_detalles = datos.getlist('incidencia_detalle[]')
        inc_fechas = datos.getlist('incidencia_fecha[]')
        inc_clientes = datos.getlist('incidencia_cliente[]')
        inc_responsables = datos.getlist('incidencia_responsable_id[]')
        inc_autorizados = datos.getlist('incidencia_autorizado[]')

        incidencias_existentes = set(
            solicitud.incidencias.values_list('detalle_incidencia', 'representante_cliente')
        )

        incidencias_list = []

        for j in range(len(inc_detalles)):
            texto = str(inc_detalles[j]).strip() if j < len(inc_detalles) and inc_detalles[j] else ""

            if not texto:
                continue

            is_auth = j < len(inc_autorizados) and str(inc_autorizados[j]).lower() == 'true'
            responsable_id = str(inc_responsables[j]).strip() if j < len(inc_responsables) and inc_responsables[j] else None
            if responsable_id and not responsable_id.isdigit():
                responsable_id = None
            representante_cliente = inc_clientes[j] if j < len(inc_clientes) else ""

            try:
                fecha_ocurrencia = (
                    timezone.make_aware(datetime.strptime(inc_fechas[j], "%Y-%m-%dT%H:%M"))
                    if j < len(inc_fechas) and inc_fechas[j] else timezone.now()
                )
            except ValueError:
                fecha_ocurrencia = timezone.now()

            key_inc = (texto, representante_cliente)

            if key_inc in incidencias_existentes:
                continue

            nueva_inc = IncidenciaSolicitud(
                solicitud=solicitud,
                detalle_incidencia=texto,
                fecha_ocurrencia=fecha_ocurrencia,
                representante_cliente=representante_cliente,
                representante_laboratorio_id=responsable_id,
                esta_autorizada=is_auth
            )

            if is_auth:
                nueva_inc.autorizado_por = perfil_trabajador
                nueva_inc.fecha_autorizacion = timezone.now()

            incidencias_list.append(nueva_inc)

        if incidencias_list:
            IncidenciaSolicitud.objects.bulk_create(incidencias_list)

    # Unidades asignadas otro día: si ya estaba finalizada y se agregan líneas, vuelve a «en proceso».
    solicitud.sincronizar_estado()
    return solicitud, bloqueadas, omitidas


def iniciar_solicitud(solicitud):
    """▶ de la lista: pendiente → en proceso (el resto lo pone `sincronizar_estado`)."""
    if solicitud.estado != 'pendiente':
        raise SolicitudInvalida('La solicitud ya está iniciada.')
    if not solicitud.detalles.exists():
        raise SolicitudInvalida('Asigna al menos un ensayo antes de iniciar.')
    solicitud.estado = 'proceso'
    solicitud.save(update_fields=['estado'])
    return solicitud


# ---------------------------------------------------------------------------
# PDF por enlace firmado (la app no tiene sesión web)
# ---------------------------------------------------------------------------

SALT_PDF = 'proyectos.solicitud.pdf'
SEGUNDOS_PDF = 300


def token_pdf(solicitud, user):
    from django.core import signing
    return signing.dumps({'s': solicitud.pk, 'u': user.pk}, salt=SALT_PDF)


def leer_token_pdf(token):
    """(solicitud_id, user_id) o None si el enlace es falso o venció."""
    from django.core import signing
    try:
        datos = signing.loads(token or '', salt=SALT_PDF, max_age=SEGUNDOS_PDF)
    except signing.BadSignature:  # incluye SignatureExpired
        return None
    return datos.get('s'), datos.get('u')


def resumen_solicitud(solicitud):
    """Lo asignado y hecho en una solicitud, para mostrarlo al guardar (escritorio y app; solo lectura).

    Cotización, proyecto, cliente y recepción; cada ensayo con sus filas (muestra con tipo y descripción, técnico,
    entrega); las incidencias; total de líneas y la entrega programada."""
    cot = solicitud.cotizacion
    proyecto = Proyecto.objects.filter(cotizacion=cot).only('id', 'codigo_proyecto', 'nombre_proyecto').first() if cot else None
    rec = solicitud.recepcion
    ensayos, por_clave = [], {}
    detalles = solicitud.detalles.select_related(
        'muestra__tipo_muestra', 'tecnico_asignado', 'servicio_cotizado__servicio'
    ).order_by('servicio_cotizado_id', 'id')
    for d in detalles:
        clave = d.servicio_cotizado_id or d.descripcion_ensayo
        if clave not in por_clave:
            nombre = (d.servicio_cotizado.servicio.nombre if d.servicio_cotizado_id and d.servicio_cotizado.servicio_id
                      else d.descripcion_ensayo)
            por_clave[clave] = {'nombre': nombre, 'norma': d.norma or '', 'lineas': []}
            ensayos.append(por_clave[clave])
        m = d.muestra
        por_clave[clave]['lineas'].append({
            'muestra': m.codigo_laboratorio if m else '',
            'tipo': m.tipo_muestra.nombre if m and m.tipo_muestra_id else '',
            'descripcion': (m.descripcion or '') if m else '',
            'tecnico': d.tecnico_asignado.nombre_completo if d.tecnico_asignado_id else 'Sin asignar',
            'entrega': d.fecha_entrega_programada.isoformat() if d.fecha_entrega_programada else None,
            'entrega_texto': d.fecha_entrega_programada.strftime('%d/%m/%Y') if d.fecha_entrega_programada else '',
        })
    for e in ensayos:
        e['total'] = len(e['lineas'])
    incidencias = [{
        'detalle': i.detalle_incidencia,
        'fecha': timezone.localtime(i.fecha_ocurrencia).isoformat() if i.fecha_ocurrencia else None,
        'fecha_texto': timezone.localtime(i.fecha_ocurrencia).strftime('%d/%m/%Y %H:%M') if i.fecha_ocurrencia else '',
        'responsable': i.representante_laboratorio.nombre_completo if i.representante_laboratorio_id else '',
        'cliente': i.representante_cliente or '',
        'autorizada': i.esta_autorizada,
    } for i in solicitud.incidencias.select_related('representante_laboratorio').order_by('fecha_ocurrencia', 'id')]
    return {
        'id': solicitud.pk,
        'codigo': solicitud.codigo_solicitud,
        'estado': solicitud.estado,
        'fecha_solicitud': solicitud.fecha_solicitud.isoformat() if solicitud.fecha_solicitud else None,
        'fecha_entrega': solicitud.fecha_entrega_programada.isoformat() if solicitud.fecha_entrega_programada else None,
        'cotizacion': cot.numero_oferta if cot else '',
        'cliente': cot.cliente.razon_social if cot and cot.cliente_id else '',
        'proyecto': {'id': proyecto.pk, 'codigo': proyecto.codigo_proyecto, 'nombre': proyecto.nombre_proyecto} if proyecto else None,
        'recepcion': {
            'id': rec.pk, 'fecha': timezone.localtime(rec.fecha_recepcion).date().isoformat() if rec.fecha_recepcion else None,
            'procedencia': rec.procedencia or '',
        } if rec else None,
        'ensayos': ensayos,
        'total_lineas': sum(e['total'] for e in ensayos),
        # Unidades de la cotización que aún faltan asignar (se pueden asignar otro día).
        'por_asignar': solicitud.unidades_por_asignar(),
        'incidencias': incidencias,
    }
