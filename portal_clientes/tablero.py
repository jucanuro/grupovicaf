"""Datos del tablero (inicio) del portal: lo que pide acción, lo que avanza y lo que pasó.

Todo se filtra por la empresa ya verificada (acceso.py) y con lista blanca de campos (regla 2).
"""
from datetime import date, datetime, time, timedelta

from django.db.models import Count
from django.db.models.functions import TruncMonth
from django.urls import reverse
from django.utils import timezone

from proyectos.models import MuestraDetalle, RecepcionMuestra, ResultadoEnsayo

from .models import EventoPortal, RespuestaCotizacion
from .seguimiento import informes_de_clientes, proyectos_de_clientes, resumen_proyecto

MESES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'set', 'oct', 'nov', 'dic']


def _meses_atras(hoy, n):
    """Primer día de cada uno de los últimos n meses (el actual incluido), del más antiguo al actual."""
    meses = []
    anio, mes = hoy.year, hoy.month
    for _ in range(n):
        meses.append((anio, mes))
        mes -= 1
        if mes == 0:
            anio, mes = anio - 1, 12
    return list(reversed(meses))


def _spark(valores, ancho=100, alto=30):
    """Puntos de una mini línea (sparkline) para un SVG de ancho×alto; vacío si no hay nada que mostrar."""
    if not valores or not any(valores):
        return {'puntos': '', 'ultimo': None}
    tope = max(valores)
    paso = ancho / (len(valores) - 1) if len(valores) > 1 else 0
    pts = [(round(i * paso, 1), round(alto - 3 - (v / tope) * (alto - 8), 1)) for i, v in enumerate(valores)]
    return {'puntos': ' '.join(f'{x},{y}' for x, y in pts), 'ultimo': pts[-1]}


def tablero(cliente_id, cuenta, cotizaciones):
    """`cotizaciones`: las ya decoradas por la vista (estado visible para el cliente)."""
    hoy = timezone.localdate()
    ahora = timezone.now()

    proyectos = [resumen_proyecto(p) for p in proyectos_de_clientes([cliente_id])[:30]]
    en_curso = [r for r in proyectos if r['etapa'] < 4]
    informes = list(informes_de_clientes([cliente_id])[:50])
    descargados = set(EventoPortal.objects.filter(cuenta=cuenta, accion='descarga_informe')
                      .values_list('detalle', flat=True))
    por_responder = [c for c in cotizaciones if c.por_responder]

    # ── Requiere tu atención ──
    atencion = []
    for c in por_responder:
        dias = (c.vence - hoy).days
        atencion.append({'tono': 'aviso', 'icono': 'cotizaciones', 'url': reverse('portal:cotizacion', args=[c.id]),
                         'titulo': f'Responde la cotización {c.numero_oferta}',
                         'detalle': f'{c.asunto_servicio} · vence {"hoy" if dias == 0 else f"en {dias} días"}',
                         'accion': 'Revisar'})
    for i in informes:
        if i.codigo_informe not in descargados and i.fecha_emision >= ahora - timedelta(days=60):
            atencion.append({'tono': 'ok', 'icono': 'informes', 'url': reverse('portal:informe_pdf', args=[i.id]),
                             'titulo': f'Tu informe {i.codigo_informe} está listo',
                             'detalle': i.solicitud.cotizacion.proyecto_asociado or i.solicitud.cotizacion.asunto_servicio,
                             'accion': 'Descargar'})
    for r in en_curso:
        entrega = r['proyecto'].fecha_entrega_estimada
        if entrega and 0 <= (entrega - hoy).days <= 7:
            dias = (entrega - hoy).days
            atencion.append({'tono': 'info', 'icono': 'reloj', 'url': reverse('portal:proyecto', args=[r['proyecto'].id]),
                             'titulo': f'{r["proyecto"].nombre_proyecto}: entrega {"hoy" if dias == 0 else f"en {dias} días"}',
                             'detalle': f'{r["listos"]} de {r["total"]} ensayos listos' if r['total'] else r['etapa_nombre'],
                             'accion': 'Ver avance'})

    # ── Actividad reciente ──
    actividad = []
    cot_ids = [c.id for c in cotizaciones]
    for rec in (RecepcionMuestra.objects.filter(cotizacion__cliente_id=cliente_id)
                .order_by('-fecha_recepcion').only('id', 'fecha_recepcion', 'cotizacion__proyecto_asociado')
                .select_related('cotizacion')[:6]):
        n = MuestraDetalle.objects.filter(recepcion=rec).count()
        actividad.append({'cuando': rec.fecha_recepcion, 'icono': 'proyectos', 'tono': 'info',
                          'texto': f'Recibimos {n} muestra{"s" if n != 1 else ""}',
                          'detalle': rec.cotizacion.proyecto_asociado or 'Recepción en el laboratorio'})
    for i in informes[:6]:
        actividad.append({'cuando': i.fecha_emision, 'icono': 'informes', 'tono': 'ok',
                          'texto': f'Informe {i.codigo_informe} emitido',
                          'detalle': i.solicitud.cotizacion.proyecto_asociado or i.solicitud.cotizacion.asunto_servicio})
    for c in cotizaciones[:6]:
        actividad.append({'cuando': timezone.make_aware(datetime.combine(c.fecha_generacion, time(12))),
                          'icono': 'cotizaciones', 'tono': 'neutro',
                          'texto': f'Cotización {c.numero_oferta} enviada', 'detalle': c.asunto_servicio})
    for resp in (RespuestaCotizacion.objects.filter(cotizacion_id__in=cot_ids).select_related('cotizacion')
                 .only('creado_en', 'decision', 'cotizacion__numero_oferta')[:6]):
        actividad.append({'cuando': resp.creado_en, 'icono': 'ok', 'tono': 'ok' if resp.decision == 'acepta' else 'neutro',
                          'texto': f'{"Aceptaste" if resp.decision == "acepta" else "Rechazaste"} la cotización {resp.cotizacion.numero_oferta}',
                          'detalle': 'Desde el portal'})
    actividad.sort(key=lambda a: a['cuando'], reverse=True)

    # ── Ensayos e informes por mes (últimos 6) ──
    meses = _meses_atras(hoy, 6)
    desde = date(meses[0][0], meses[0][1], 1)
    ensayos = {(f.year, f.month): n for f, n in (
        ResultadoEnsayo.objects.filter(detalle__solicitud__cotizacion__cliente_id=cliente_id,
                                       estado__in=ResultadoEnsayo.ESTADOS_CERRADOS, fecha_ensayo__gte=desde)
        .annotate(m=TruncMonth('fecha_ensayo')).values('m').annotate(n=Count('id')).values_list('m', 'n'))}
    por_mes_inf = {}
    for i in informes:
        f = timezone.localtime(i.fecha_emision).date()
        if f >= desde:
            por_mes_inf[(f.year, f.month)] = por_mes_inf.get((f.year, f.month), 0) + 1
    tope = max([ensayos.get(m, 0) for m in meses] + [por_mes_inf.get(m, 0) for m in meses] + [1])
    grafico = [{'mes': MESES[m - 1], 'ensayos': ensayos.get((a, m), 0), 'informes': por_mes_inf.get((a, m), 0),
                'alto_e': round(ensayos.get((a, m), 0) * 100 / tope), 'alto_i': round(por_mes_inf.get((a, m), 0) * 100 / tope),
                'actual': (a, m) == (hoy.year, hoy.month)} for a, m in meses]

    inicio_mes = hoy.replace(day=1)
    spark_ensayos = _spark([g['ensayos'] for g in grafico])
    spark_informes = _spark([g['informes'] for g in grafico])
    return {
        'kpi': {
            'por_responder': len(por_responder),
            'en_curso': len(en_curso),
            'muestras': sum(r['n_muestras'] for r in en_curso),
            'ensayos_listos': sum(r['listos'] for r in en_curso),
            'ensayos_total': sum(r['total'] for r in en_curso),
            'informes': len(informes),
            'informes_mes': sum(1 for i in informes if timezone.localtime(i.fecha_emision).date() >= inicio_mes),
        },
        'atencion': atencion[:6],
        'proyectos': en_curso[:4] or proyectos[:2],
        'actividad': actividad[:8],
        'grafico': grafico,
        'spark_ensayos': spark_ensayos, 'spark_informes': spark_informes,
        'ensayos_mes': grafico[-1]['ensayos'] if grafico else 0,
        'hay_grafico': any(g['ensayos'] or g['informes'] for g in grafico),
        'ultimo_informe': informes[0] if informes else None,
    }
