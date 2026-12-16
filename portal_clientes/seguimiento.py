"""Traduce los estados del LIMS a 5 etapas que el cliente entiende.

Solo lectura y con lista blanca de campos (regla 2): nada de técnicos, fotos,
montos internos del proyecto ni código confidencial.
"""
from proyectos.models import (DetalleSolicitudEnsayo, InformeFinal, MuestraDetalle, Proyecto,
                              RecepcionMuestra, ResultadoEnsayo)

ETAPAS = ['Cotización', 'Muestras recibidas', 'En ensayo', 'En revisión', 'Informe listo']


def informe_disponible(informe):
    return bool(informe.archivo_pdf) and informe.pdf_estado in ('', InformeFinal.PDF_LISTO)


def informes_de_clientes(ids_clientes):
    return (InformeFinal.objects
            .filter(solicitud__cotizacion__cliente_id__in=ids_clientes)
            .exclude(archivo_pdf='')
            .exclude(pdf_estado__in=[InformeFinal.PDF_GENERANDO, InformeFinal.PDF_ERROR])
            .select_related('solicitud__cotizacion')
            .only('id', 'codigo_informe', 'fecha_emision', 'archivo_pdf', 'pdf_estado', 'slug_validacion',
                  'solicitud__id', 'solicitud__codigo_solicitud',
                  'solicitud__cotizacion__id', 'solicitud__cotizacion__proyecto_asociado',
                  'solicitud__cotizacion__asunto_servicio', 'solicitud__cotizacion__cliente_id')
            .order_by('-fecha_emision'))


def _estado_muestra(detalles):
    if not detalles:
        return 'Recibida', 'neutro'
    cerrados = sum(1 for d in detalles if getattr(d, '_estado', None) in ResultadoEnsayo.ESTADOS_CERRADOS)
    if cerrados == len(detalles):
        return 'Ensayada', 'ok'
    if cerrados or any(getattr(d, '_estado', None) for d in detalles):
        return 'En ensayo', 'info'
    return 'Programada', 'neutro'


def resumen_proyecto(proyecto, con_muestras=False):
    """Etapa, avance y (opcional) muestras de un proyecto ya verificado como del cliente."""
    cotizacion_id = proyecto.cotizacion_id
    detalles = []
    recepciones = []
    informes = []
    if cotizacion_id:
        detalles = list(DetalleSolicitudEnsayo.objects
                        .filter(solicitud__cotizacion_id=cotizacion_id)
                        .select_related('resultado')
                        .only('id', 'muestra_id', 'descripcion_ensayo', 'solicitud_id',
                              'resultado__id', 'resultado__estado'))
        for d in detalles:
            try:
                d._estado = d.resultado.estado
            except ResultadoEnsayo.DoesNotExist:
                d._estado = None
        recepciones = list(RecepcionMuestra.objects.filter(cotizacion_id=cotizacion_id)
                           .only('id', 'fecha_recepcion').order_by('fecha_recepcion'))
        informes = list(informes_de_clientes([proyecto.cliente_id]).filter(solicitud__cotizacion_id=cotizacion_id))

    total = len(detalles)
    listos = sum(1 for d in detalles if d._estado in ResultadoEnsayo.ESTADOS_CERRADOS)
    if informes and (total == 0 or listos == total):
        etapa = 4
    elif total and listos == total:
        etapa = 3
    elif total:
        etapa = 2
    elif recepciones:
        etapa = 1
    else:
        etapa = 0

    resumen = {
        'proyecto': proyecto,
        'etapa': etapa,
        'etapa_nombre': ETAPAS[etapa],
        'etapas': [{'nombre': n, 'estado': 'hecha' if i < etapa else ('actual' if i == etapa else 'falta')}
                   for i, n in enumerate(ETAPAS)],
        'total': total,
        'listos': listos,
        'porcentaje': round(listos * 100 / total) if total else (100 if etapa == 4 else 0),
        'informes': informes,
        'n_muestras': 0,
    }
    if recepciones:
        resumen['n_muestras'] = MuestraDetalle.objects.filter(recepcion__in=recepciones).count()
    if con_muestras and recepciones:
        por_muestra = {}
        for d in detalles:
            por_muestra.setdefault(d.muestra_id, []).append(d)
        muestras = (MuestraDetalle.objects.filter(recepcion__in=recepciones)
                    .select_related('tipo_muestra', 'recepcion')
                    .only('id', 'codigo_laboratorio', 'descripcion', 'cantidad', 'tipo_muestra__nombre',
                          'recepcion__fecha_recepcion')
                    .order_by('recepcion__fecha_recepcion', 'nro_item', 'id'))
        filas = []
        for m in muestras:
            lineas = por_muestra.get(m.id, [])
            texto, tono = _estado_muestra(lineas)
            filas.append({
                'codigo': m.codigo_laboratorio,
                'tipo': m.tipo_muestra.nombre,
                'descripcion': m.descripcion,
                'cantidad': m.cantidad,
                'recibida': m.recepcion.fecha_recepcion,
                'ensayos': [d.descripcion_ensayo for d in lineas],
                'estado': texto,
                'tono': tono,
            })
        resumen['muestras'] = filas
    return resumen


def proyectos_de_clientes(ids_clientes):
    return (Proyecto.objects.filter(cliente_id__in=ids_clientes)
            .exclude(estado='CANCELADO')
            .only('id', 'nombre_proyecto', 'codigo_proyecto', 'cliente_id', 'cotizacion_id',
                  'fecha_inicio', 'fecha_entrega_estimada', 'estado')
            .order_by('-fecha_inicio', '-id'))
