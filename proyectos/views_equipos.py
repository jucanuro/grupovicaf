"""Hoja de vida y programa anual de equipos (HU-LIMS-71)."""
from io import BytesIO

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from trabajadores.permissions import permiso_requerido, trabajador_tiene_permiso

from .equipos import programa_anual, registrar_evento, vencimientos
from .forms_compresion import EventoEquipoForm
from .models import Equipo, EventoEquipo
from .views_compresion import PERMISO_EQUIPOS_EDITAR, PERMISO_EQUIPOS_VER

MESES = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre',
         'Octubre', 'Noviembre', 'Diciembre']


def _perfil(user):
    return getattr(user, 'trabajadorprofile', None)


@login_required
@permiso_requerido(PERMISO_EQUIPOS_VER)
def hoja_vida_equipo(request, equipo_id):
    equipo = get_object_or_404(Equipo.objects.select_related('responsable'), pk=equipo_id)
    puede_editar = trabajador_tiene_permiso(request.user, PERMISO_EQUIPOS_EDITAR)
    form = EventoEquipoForm(initial={'fecha': timezone.localdate()})
    if request.method == 'POST':
        if not puede_editar:
            return HttpResponse("No tienes permiso para registrar en la hoja de vida.", status=403)
        form = EventoEquipoForm(request.POST, request.FILES)
        if form.is_valid():
            nc = registrar_evento(equipo, form.save(commit=False), _perfil(request.user))
            if nc is not None:
                messages.warning(request, f"{equipo.codigo} quedó fuera de servicio y se abrió la no conformidad "
                                          f"{nc.codigo}.")
            else:
                messages.success(request, "Registrado en la hoja de vida.")
            return redirect('proyectos:hoja_vida_equipo', equipo_id=equipo.pk)
    if request.GET.get('excel'):
        return _excel_hoja_vida(equipo)
    no_conformidades = []
    if hasattr(equipo, 'no_conformidades'):
        no_conformidades = list(equipo.no_conformidades.order_by('-creada_en')[:20])
    return render(request, 'proyectos/equipo_hoja_vida.html', {
        'equipo': equipo,
        'eventos': equipo.eventos.select_related('registrado_por'),
        'certificados': equipo.certificados.all()[:20],
        'no_conformidades': no_conformidades,
        'form': form,
        'puede_editar': puede_editar,
        'hoy': timezone.localdate(),
    })


@login_required
@permiso_requerido(PERMISO_EQUIPOS_VER)
def adjunto_evento_equipo(request, evento_id):
    evento = get_object_or_404(EventoEquipo, pk=evento_id)
    if not evento.adjunto:
        raise Http404("Sin adjunto.")
    return FileResponse(evento.adjunto.open('rb'), as_attachment=True,
                        filename=f"{evento.equipo.codigo}_{evento.tipo}_{evento.fecha:%Y%m%d}"
                                 f"{evento.adjunto.name[evento.adjunto.name.rfind('.'):]}")


@login_required
@permiso_requerido(PERMISO_EQUIPOS_VER)
def programa_equipos(request):
    hoy = timezone.localdate()
    try:
        anio = int(request.GET.get('anio') or hoy.year)
    except ValueError:
        anio = hoy.year
    anio = min(max(anio, 2020), 2100)
    meses = programa_anual(anio)
    if request.GET.get('excel'):
        return _excel_programa(anio, meses)
    return render(request, 'proyectos/equipos_programa.html', {
        'anio': anio,
        'meses': [(MESES[m - 1], m, meses[m]) for m in range(1, 13)],
        'por_vencer': vencimientos(hoy=hoy),
        'hoy': hoy,
    })


def _excel_programa(anio, meses):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    libro = Workbook()
    hoja = libro.active
    hoja.title = f"Programa {anio}"
    hoja.append([f"Programa de calibración, verificación y mantenimiento {anio}"])
    hoja['A1'].font = Font(bold=True, size=13)
    hoja.append([])
    hoja.append(['Mes', 'Fecha', 'Código', 'Equipo', 'Tipo', 'Actividad', 'Ubicación', 'Responsable'])
    for celda in hoja[3]:
        celda.font = Font(bold=True)
    for m in range(1, 13):
        for equipo, etiqueta, fecha in meses[m]:
            hoja.append([MESES[m - 1], fecha, equipo.codigo, equipo.nombre, equipo.get_tipo_display(), etiqueta,
                         equipo.ubicacion, equipo.responsable.nombre_completo if equipo.responsable else ''])
            hoja.cell(row=hoja.max_row, column=2).number_format = 'DD/MM/YYYY'
    for col, ancho in zip('ABCDEFGH', (12, 12, 16, 32, 22, 24, 20, 26)):
        hoja.column_dimensions[col].width = ancho
    salida = BytesIO()
    libro.save(salida)
    respuesta = HttpResponse(salida.getvalue(),
                             content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    respuesta['Content-Disposition'] = f'attachment; filename="programa_equipos_{anio}.xlsx"'
    return respuesta


def _excel_hoja_vida(equipo):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    libro = Workbook()
    hoja = libro.active
    hoja.title = equipo.codigo[:31]
    hoja.append([f"Hoja de vida · {equipo.codigo} · {equipo.nombre}"])
    hoja['A1'].font = Font(bold=True, size=13)
    hoja.append(['Tipo', equipo.get_tipo_display(), 'Marca / modelo', f"{equipo.marca} {equipo.modelo}".strip(),
                 'Serie', equipo.serie])
    hoja.append(['Estado', equipo.get_estado_display(), 'Ubicación', equipo.ubicacion, 'Responsable',
                 equipo.responsable.nombre_completo if equipo.responsable else ''])
    hoja.append([])
    hoja.append(['Fecha', 'Actividad', 'Resultado', 'Detalle', 'Registrado por'])
    for celda in hoja[hoja.max_row]:
        celda.font = Font(bold=True)
    filas = [(e.fecha, e.get_tipo_display() + (f" → {e.get_estado_nuevo_display()}" if e.estado_nuevo else ''),
              e.get_resultado_display(), e.descripcion,
              e.registrado_por.nombre_completo if e.registrado_por else '') for e in equipo.eventos.all()]
    filas += [(c.fecha_emision, f"Calibración · certificado {c.numero}", '',
               f"Vigente {c.vigente_desde:%d/%m/%Y}" + (f" al {c.vigente_hasta:%d/%m/%Y}" if c.vigente_hasta else ''),
               c.registrado_por.nombre_completo if c.registrado_por else '') for c in equipo.certificados.all()]
    for fila in sorted(filas, key=lambda f: f[0], reverse=True):
        hoja.append(list(fila))
        hoja.cell(row=hoja.max_row, column=1).number_format = 'DD/MM/YYYY'
    for col, ancho in zip('ABCDEF', (14, 34, 14, 50, 26, 20)):
        hoja.column_dimensions[col].width = ancho
    salida = BytesIO()
    libro.save(salida)
    respuesta = HttpResponse(salida.getvalue(),
                             content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    respuesta['Content-Disposition'] = f'attachment; filename="hoja_vida_{equipo.codigo}.xlsx"'
    return respuesta
