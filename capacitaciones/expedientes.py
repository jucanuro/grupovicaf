"""Formato de eficacia (VCF-RRHH-FOR-008), expediente digital y exportaciones CSV, como el piloto.

El expediente de una capacitación es un ZIP con Resumen.html, las evidencias, el examen original del capacitador,
el examen publicado con su clave (uso interno), un FOR-008 por evaluación vigente y las evidencias de recuperación.
Las hojas HTML llevan su CSS y el logo dentro para abrirse sin conexión e imprimirse como PDF.
"""
import base64
import csv
import io
import re
import zipfile
from decimal import Decimal
from functools import lru_cache

from django.contrib.staticfiles import finders
from django.template.loader import render_to_string

from . import archivos, operaciones as op, reglas
from .models import Evidencia, Examen, Recuperacion, Resultado

MESES = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre', 'Octubre',
         'Noviembre', 'Diciembre']
# Criterios del formato en papel (piloto `individual`), en el orden de reglas.CRITERIOS_REACCION.
CRITERIOS_FORMATO = [
    'La información recibida fue clara y comprensible.',
    'Los conocimientos adquiridos son útiles y aplicables en el campo personal o laboral.',
    'El facilitador demostró dominio del tema.',
    'El tiempo empleado para la capacitación fue apropiado.',
    'Los materiales y la presentación fueron adecuados.',
]


@lru_cache(maxsize=1)
def css_en_linea():
    ruta = finders.find('capacitaciones/formato.css')
    with open(ruta, encoding='utf-8') as f:
        return f.read()


@lru_cache(maxsize=1)
def logo_data_uri():
    with open(finders.find('img/LogoF.png'), 'rb') as f:
        return 'data:image/png;base64,' + base64.b64encode(f.read()).decode()


def _num(valor):
    return f'{Decimal(valor):.2f}'.replace('.', ',')


def limpio(texto, largo=60):
    return re.sub(r'[^0-9A-Za-zÁÉÍÓÚáéíóúÑñ._ -]', '_', texto or '').strip()[:largo] or 'archivo'


# --- FOR-008 -----------------------------------------------------------------------------------------------

def contexto_formato(res):
    conv = res.convocatoria
    cap = conv.capacitacion
    respuestas = []
    for r in res.respuestas.select_related('pregunta').prefetch_related('pregunta__opciones'):
        valor = r.valor
        if r.pregunta.tipo != r.pregunta.CORTA:
            opcion = next((o for o in r.pregunta.opciones.all() if str(o.pk) == r.valor), None)
            valor = opcion.texto if opcion else r.valor
        respuestas.append({'orden': r.pregunta.orden, 'texto': r.pregunta.texto, 'valor': valor,
                           'correcta': r.correcta})
    peso = Decimal(cap.peso_reaccion) / 100
    return {
        'res': res, 'cap': cap, 'persona': conv.perfil.nombre, 'hoy': reglas.hoy(),
        'recuperacion': getattr(conv, 'recuperacion', None),
        'reaccion': list(zip(CRITERIOS_FORMATO, res.reaccion)),
        'peso_conocimiento': 100 - cap.peso_reaccion, 'respuestas': respuestas,
        'promedio_reaccion': _num(Decimal(sum(res.reaccion)) / len(res.reaccion)), 'nota': _num(res.nota),
        'factor_reaccion': _num(peso), 'factor_conocimiento': _num(1 - peso), 'umbral': _num(cap.umbral),
    }


def html_formato_zip(res):
    return render_to_string('capacitaciones/formato_eficacia.html', {
        **contexto_formato(res), 'css_en_linea': css_en_linea(), 'logo_src': logo_data_uri()})


# --- Expediente ---------------------------------------------------------------------------------------------

def _hoja(cap, titulo, secciones, con_clave=False):
    return render_to_string('capacitaciones/hoja.html', {
        'cap': cap, 'titulo': titulo, 'secciones': secciones, 'con_clave': con_clave, 'hoy': reglas.hoy(),
        'css_en_linea': css_en_linea(), 'logo_src': logo_data_uri()})


def _fecha(d):
    return d.strftime('%d/%m/%Y') if d else ''


def texto_recuperacion(rec):
    if rec is None:
        return 'Pendiente'
    partes = [rec.get_estado_display(), rec.get_justificacion_display() if rec.justificacion else 'Por justificar',
              rec.get_modalidad_display() if rec.modalidad else '',
              f'Programada {_fecha(rec.fecha_prevista)}' if rec.fecha_prevista else '',
              rec.responsable.nombre if rec.responsable_id else '',
              f'Realizada {_fecha(rec.fecha_efectiva)}' if rec.fecha_efectiva else '', rec.recurso_url, rec.observacion]
    return ' · '.join(p for p in partes if p)


def archivos_expediente(cap):
    """[(ruta dentro del ZIP, bytes)] del expediente de una capacitación."""
    hoy = reglas.hoy()
    salida = []
    convs = list(cap.convocatorias.select_related('perfil__trabajador', 'recuperacion__responsable__trabajador',
                                                  'recuperacion__evidencia'))
    examen = cap.examen_vigente()
    evidencias = list(cap.evidencias.all())
    for n, ev in enumerate(evidencias, 1):
        if ev.tipo == Evidencia.RECUPERACION:
            continue
        carpeta = 'Examen/Original' if ev.tipo == Evidencia.EXAMEN_CAPACITADOR else f'Evidencias/{ev.get_tipo_display()}'
        with archivos.abrir(ev) as f:
            salida.append((f'{carpeta}_{n}_{limpio(ev.nombre)}', f.read()))
    base = examen or cap.examenes.filter(estado=Examen.BORRADOR).order_by('-version').first()
    if base is not None:
        secciones = []
        for p in base.preguntas.prefetch_related('opciones'):
            filas = [(f'Opción {o.orden}', o.texto) for o in p.opciones.all()]
            correcta = p.respuesta_corta if p.tipo == p.CORTA else next(
                (o.texto for o in p.opciones.all() if o.correcta), '')
            secciones.append((f'{p.orden}. {p.texto}', filas + [('Correcta', correcta)]))
        nombre = 'Publicado' if base.estado == Examen.PUBLICADO else 'Borrador'
        salida.append((f'Examen/{nombre}_v{base.version}.html',
                       _hoja(cap, 'Examen de conocimiento · Clave de uso interno', secciones, True).encode()))
    etapa, promedio, respondidos, elegibles = op.estado_capacitacion(cap, hoy, convs)
    resultados = []
    for conv in convs:
        if not op.fecha_base(conv):
            continue
        info = op.situacion(conv, examen, hoy)
        res = info['resultado']
        if res:
            texto = f'{_num(res.nota)}/5 · ' + ('Eficaz' if res.eficaz else
                                                 'No eficaz · ' + (res.retroalimentacion or 'Retroalimentación pendiente'))
            salida.append((f'Evaluaciones/{conv.pk}_{limpio(conv.perfil.nombre)}.html', html_formato_zip(res).encode()))
        else:
            texto = {op.ESPERANDO: f'En espera · desde {_fecha(info["inicio"])}', op.ABIERTA: f'En evaluación · hasta {_fecha(info["fin"])}',
                     op.VENCIDA: f'Vencida el {_fecha(info["fin"])}'}.get(info['estado'], 'Sin publicar')
        resultados.append((conv.perfil.nombre, texto))
    faltas = [c for c in convs if c.convocado and c.asistio is False]
    for conv in faltas:
        rec = getattr(conv, 'recuperacion', None)
        if rec and rec.evidencia_id:
            with archivos.abrir(rec.evidencia) as f:
                salida.append((f'Recuperaciones/{conv.pk}_{limpio(rec.evidencia.nombre)}', f.read()))
    nombres = lambda lista: ', '.join(c.perfil.nombre for c in lista) or 'Sin registro'  # noqa: E731
    datos = [
        ('Fecha programada', cap.cuando),
        ('Tipo', ' · '.join(x for x in (cap.get_clasificacion_display(), cap.get_tipo_display()) if x)),
        ('Capacitador', cap.nombre_capacitador), ('Duración', f'{cap.duracion_horas:g} h'), ('Estado', etapa),
        ('Ejecución', _fecha(cap.fecha_real) or 'Sin registrar'),
        ('Convocados', nombres([c for c in convs if c.convocado])),
        ('Asistentes originales', nombres([c for c in convs if c.asistio])),
        ('Registro firmado', 'Adjunto' if any(e.tipo == Evidencia.REGISTRO_FIRMADO for e in evidencias) else 'Sin adjuntar'),
        ('Fotografías', str(sum(1 for e in evidencias if e.tipo == Evidencia.FOTO_SESION))),
        ('Examen', f'Publicado · Versión {examen.version}' if examen else ('Borrador' if base else 'Pendiente')),
    ]
    secciones = [('Datos de la capacitación', datos)]
    if faltas:
        secciones.append(('Inasistencias y recuperaciones',
                          [(c.perfil.nombre, texto_recuperacion(getattr(c, 'recuperacion', None))) for c in faltas]))
    reprog = list(cap.reprogramaciones.all())
    if reprog:
        secciones.append(('Cambios de fecha', [
            (f'{r.tipo_cambio} · {r.momento:%d/%m/%Y}', f'{_fecha(r.fecha_anterior)} → {_fecha(r.fecha_nueva)} · '
                                      f'{r.get_categoria_display()} · {r.motivo}' + (f' · {r.detalle}' if r.detalle else ''))
            for r in reprog]))
    completo = elegibles and respondidos == elegibles
    secciones.append(('Resultados vigentes', [
        ('Evaluaciones completadas', f'{respondidos} de {elegibles}'),
        ('Promedio general', f'{_num(promedio)}/5 · {"Eficaz" if promedio >= cap.umbral else "No eficaz"}'
         if completo else 'Pendiente')] + resultados + [
        ('Versiones anuladas excluidas', str(cap.examenes.filter(estado=Examen.ARCHIVADO).count()))]))
    salida.insert(0, ('Resumen.html', _hoja(cap, 'Expediente digital', secciones).encode()))
    return salida


def carpeta_lote(cap):
    f = cap.fecha
    return f'{f.year}/{f.month:02d}-{MESES[f.month - 1]}/VCF-{cap.pk}-{limpio(cap.tema, 42)}/'


def zip_de(archivos_zip):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for ruta, datos in archivos_zip:
            z.writestr(ruta, datos)
    return buf.getvalue()


# --- CSV (punto y coma, BOM y sin fórmulas, como el piloto) --------------------------------------------------

def csv_bytes(filas):
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=';', quoting=csv.QUOTE_ALL, lineterminator='\r\n')
    for fila in filas:
        w.writerow([re.sub(r'^(\s*[=+@-])', r"'\1", '' if v is None else str(v)) for v in fila])
    return ('﻿' + buf.getvalue()).encode('utf-8')


def filas_resultados(cap):
    hoy = reglas.hoy()
    examen = cap.examen_vigente()
    filas = [['Tema', 'Asistente', 'Correo', 'Estado', 'Fecha de respuesta', 'Reacción /5', 'Aciertos /10',
              'Nota /5', 'Implementación', 'Retroalimentación']]
    convs = [c for c in cap.convocatorias.select_related('perfil__trabajador', 'recuperacion') if op.fecha_base(c)]
    for conv in convs:
        info = op.situacion(conv, examen, hoy)
        r = info['resultado']
        estado = ('Eficaz' if r.eficaz else 'No eficaz') if r else {
            op.ESPERANDO: 'En espera', op.ABIERTA: 'En evaluación', op.VENCIDA: 'Vencida'}.get(info['estado'], 'Sin examen')
        filas.append([cap.tema, conv.perfil.nombre, conv.perfil.correo_acceso, estado,
                      _fecha(r.enviado_en) if r else '',
                      _num(Decimal(sum(r.reaccion)) / 5) if r else '', r.aciertos if r else '',
                      _num(r.nota) if r else '', r.implementacion if r else '', r.retroalimentacion if r else ''])
    etapa, promedio, respondidos, elegibles = op.estado_capacitacion(cap, hoy, convs)
    if elegibles and respondidos == elegibles:
        filas.append(['Promedio general', '', '', etapa, '', '', '', _num(promedio)])
    return filas


def filas_plan(filas_plan):
    filas = [['N.º', 'Mes', 'Fecha', 'Hora', 'Tema', 'Gestión o técnica', 'Origen', 'Duración (h)', 'Responsable',
              'Estado', 'Reprogramada']]
    for f in filas_plan:
        c = f['cap']
        filas.append([c.pk, MESES[c.fecha.month - 1], _fecha(c.fecha), c.horario, c.tema, c.get_clasificacion_display(),
                      c.get_tipo_display(),
                      f'{c.duracion_horas:g}', c.nombre_capacitador, f['estado'], 'Sí' if f['reprogramada'] else ''])
    return filas


def filas_inasistencias(filas_inas):
    filas = [['Capacitación', 'Fecha original', 'Trabajador', 'Justificación', 'Observación', 'Estado',
              'Fecha prevista', 'Responsable', 'Fecha recuperada', 'Modalidad', 'Material']]
    for f in filas_inas:
        conv, rec = f['conv'], f['rec']
        filas.append([conv.capacitacion.tema, _fecha(conv.capacitacion.fecha_real), conv.perfil.nombre,
                      rec.get_justificacion_display() if rec and rec.justificacion else 'Por justificar',
                      rec.observacion if rec else '', f['estado'],
                      _fecha(rec.fecha_prevista) if rec else '', rec.responsable.nombre if rec and rec.responsable_id else '',
                      _fecha(rec.fecha_efectiva) if rec else '', rec.get_modalidad_display() if rec and rec.modalidad else '',
                      rec.recurso_url if rec else ''])
    return filas


def csv_resultados(cap):
    return csv_bytes(filas_resultados(cap))


def csv_plan(filas_plan_):
    return csv_bytes(filas_plan(filas_plan_))


def csv_inasistencias(filas_inas):
    return csv_bytes(filas_inasistencias(filas_inas))


def xlsx_bytes(filas, hoja='Datos'):
    """Las mismas filas del CSV en un Excel (openpyxl, como los informes del LIMS): encabezado con el azul
    VICAF, filtros, encabezado fijo y anchos ajustados. Sin fórmulas: todo valor que empiece con = + - @ va como
    texto."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = hoja[:31]
    for i, fila in enumerate(filas):
        ws.append(['' if v is None else str(v) for v in fila])
    for celda in ws[1]:
        celda.font = Font(bold=True, color='FFFFFF')
        celda.fill = PatternFill('solid', fgColor='253776')
        celda.alignment = Alignment(vertical='center', wrap_text=True)
    for fila in ws.iter_rows(min_row=2):
        for celda in fila:
            celda.data_type = 's'
            celda.alignment = Alignment(vertical='top', wrap_text=True)
    if filas:
        ws.auto_filter.ref = ws.dimensions
        ws.freeze_panes = 'A2'
        for j in range(1, len(filas[0]) + 1):
            largo = max(len(str(ws.cell(row=r, column=j).value or '')) for r in range(1, ws.max_row + 1))
            ws.column_dimensions[get_column_letter(j)].width = min(max(12, largo + 2), 60)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def estado_inasistencia(rec, hoy):
    """Piloto `absentStatus`: Recuperada, Exonerada, Atrasada/Programada (con fecha) o Pendiente."""
    if rec is None:
        return 'Pendiente'
    if rec.estado == Recuperacion.RECUPERADA:
        return 'Recuperada'
    if rec.estado == Recuperacion.EXONERADA:
        return 'Exonerada'
    if rec.fecha_prevista:
        return 'Atrasada' if rec.fecha_prevista < hoy else 'Programada'
    return 'Pendiente'


def resultados_vigentes(cap):
    examen = cap.examen_vigente()
    return Resultado.objects.filter(examen=examen, anulado=False) if examen else Resultado.objects.none()
