"""Vistas de capacitaciones.<dominio>: ingreso con código, portal del trabajador y administración de RR. HH."""
import calendar
import re
from collections import defaultdict
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import login, logout
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import acceso, archivos, operaciones as op, reglas
from .acceso import requiere_admin, requiere_perfil, requiere_ver_todo
from .avisos import sin_leer
from .forms import (AmpliarForm, CancelarForm, CapacitacionForm, CodigoForm, ConfirmarRecuperacionForm,
                    CorregirEvidenciaForm,
                    EjecucionForm, EntregarExamenForm, FotosForm, IngresarForm, PersonaForm, RecuperacionForm,
                    ReprogramarForm)
from .models import (Aviso, Capacitacion, Convocatoria, EventoCapacitacion, Evidencia, Examen, PerfilCapacitacion,
                     Pregunta, Recuperacion, Reprogramacion, Resultado, SolicitudReapertura)

MESES = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre', 'Octubre',
         'Noviembre', 'Diciembre']


def mostrar(request, plantilla, contexto=None, status=200):
    perfil = getattr(request, 'perfil', None)
    base = {}
    if perfil is not None:
        base = {'perfil': perfil, 'es_admin': acceso.es_admin(request.user), 've_todo': acceso.ve_todo(request.user),
                'avisos_sin_leer': sin_leer(perfil), 'url_sistema': url_sistema(request)}
    base.update(contexto or {})
    return render(request, f'capacitaciones/{plantilla}', base, status=status)


def _error(request, exc):
    for m in (exc.messages if isinstance(exc, ValidationError) else [str(exc)]):
        messages.error(request, m)


def sin_permiso(request, exception=None):
    return render(request, 'capacitaciones/error.html',
                  {'titulo': 'Sin permiso', 'texto': 'No tienes permiso para ver esta página.'}, status=403)


def no_encontrado(request, exception=None):
    return render(request, 'capacitaciones/error.html',
                  {'titulo': 'No encontrado', 'texto': 'La página no existe o no es tuya.'}, status=404)


# --- Ingreso (HU-LIMS-80) -----------------------------------------------------------------------------------

def ingresar(request):
    if acceso.perfil_de(request.user):
        return redirect('portal')
    form = IngresarForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        correo = acceso.normalizar_correo(form.cleaned_data['correo'])
        acceso.pedir_codigo(correo, request)
        request.session['cap_correo'] = correo
        # Mismo mensaje exista o no la persona.
        messages.info(request, 'Si el correo está registrado, te enviamos un código. Revisa tu bandeja.')
        return redirect('codigo')
    return render(request, 'capacitaciones/ingresar.html', {'form': form})


def codigo(request):
    correo = request.session.get('cap_correo')
    if not correo:
        return redirect('ingresar')
    form = CodigoForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        perfil = acceso.validar_codigo(correo, form.cleaned_data['codigo'], request)
        if perfil is not None:
            request.session.pop('cap_correo', None)
            login(request, perfil.user, backend='core.backends.UsuarioOCorreoBackend')
            request.session.set_expiry(timedelta(days=_dias_sesion()))
            from .auditoria import registrar
            registrar(perfil.user, 'Ingreso con código', 'perfil', perfil.pk, request=request)
            return redirect(request.GET.get('next') if _siguiente_seguro(request.GET.get('next')) else 'portal')
        if acceso.bloqueado(correo, request):
            form.add_error(None, 'Demasiados intentos. Espera 15 minutos y pide un código nuevo.')
        else:
            form.add_error('codigo', 'El código no es válido o ya venció.')
    return render(request, 'capacitaciones/codigo.html', {'form': form, 'correo': correo})


def entrar(request):
    """Acceso directo desde el LIMS: consume el enlace firmado y abre la sesión sin pedir código."""
    from .enlaces import consumir_enlace
    from django.contrib.auth import get_user_model
    datos = consumir_enlace(request.GET.get('t'))
    user = get_user_model().objects.filter(pk=datos['u'], is_active=True).first() if datos else None
    perfil = acceso.perfil_de(user) if user else None
    if perfil is None:
        messages.error(request, 'El acceso directo venció o ya se usó. Ingresa con tu código.')
        return redirect('ingresar')
    login(request, user, backend='core.backends.UsuarioOCorreoBackend')
    request.session.set_expiry(timedelta(days=_dias_sesion()))
    from .auditoria import registrar
    registrar(user, 'Ingreso desde el sistema', 'perfil', perfil.pk, request=request)
    return redirect(datos['d'])


def url_sistema(request):
    """Enlace de vuelta al LIMS, solo para quien lo usa (tiene clave); el personal solo de capacitaciones no."""
    if not (request.user.is_authenticated and request.user.has_usable_password()):
        return ''
    from correo.enlaces import url_lab
    return url_lab(request, '/')


def _dias_sesion():
    from django.conf import settings
    return settings.CAPACITACIONES_SESION_DIAS


def _siguiente_seguro(destino):
    return bool(destino) and destino.startswith('/') and not destino.startswith('//')


@require_POST
def salir(request):
    logout(request)
    return redirect('ingresar')


def raiz(request):
    return redirect('portal' if acceso.perfil_de(request.user) else 'ingresar')


# --- Portal del trabajador (HU-LIMS-84, 87) --------------------------------------------------------------

@requiere_perfil
def portal(request):
    perfil = request.perfil
    hoy = reglas.hoy()
    convs = (perfil.convocatorias.exclude(capacitacion__estado=Capacitacion.CANCELADA)
             .select_related('capacitacion__capacitador__trabajador', 'recuperacion__responsable__trabajador')
             .order_by('-capacitacion__fecha_programada'))
    mias = []
    for conv in convs:
        info = op.situacion(conv, hoy=hoy)
        info['cap'] = conv.capacitacion
        info['recuperacion'] = getattr(conv, 'recuperacion', None)
        mias.append(info)
    a_cargo = (perfil.capacitaciones_a_cargo.exclude(estado=Capacitacion.CANCELADA)
               .annotate(n_examenes=Count('examenes', filter=Q(examenes__entregado_en__isnull=False)
                                          | ~Q(examenes__estado=Examen.BORRADOR), distinct=True),
                         n_publicados=Count('examenes', filter=Q(examenes__estado=Examen.PUBLICADO), distinct=True),
                         n_borradores=Count('examenes', filter=Q(examenes__estado=Examen.BORRADOR,
                                                                 examenes__entregado_en__isnull=True), distinct=True),
                         n_entregados=Count('evidencias', filter=Q(evidencias__tipo=Evidencia.EXAMEN_CAPACITADOR)))
               .order_by('-fecha_programada'))
    recuperaciones = (Recuperacion.objects.filter(responsable=perfil)
                      .exclude(estado__in=[Recuperacion.RECUPERADA, Recuperacion.EXONERADA])
                      .select_related('convocatoria__perfil__trabajador', 'convocatoria__capacitacion'))
    # Como «Evaluaciones» del piloto: todas las que tienen examen y aún no se respondieron (también las en espera,
    # que no cuentan como pendientes).
    pendientes = [i for i in mias if i['estado'] in (op.ABIERTA, op.VENCIDA, op.ESPERANDO)]
    tareas = [c for c in a_cargo if c.estado == Capacitacion.PROGRAMADA and c.fecha_programada <= hoy
              or c.estado == Capacitacion.EJECUTADA and not c.n_entregados and not c.n_examenes]
    vista = request.GET.get('vista') or 'pendientes'
    return mostrar(request, 'portal.html', {
        'vista': vista, 'mias': mias, 'pendientes': pendientes, 'a_cargo': a_cargo, 'tareas': tareas,
        'recuperaciones': recuperaciones, 'hoy': hoy,
        'resultados': [i for i in mias if i['resultado']],
        'n_pendientes': (sum(1 for i in pendientes if i['estado'] != op.ESPERANDO) + len(tareas)
                         + recuperaciones.count()),
    })


def _mi_convocatoria(request, pk):
    return get_object_or_404(Convocatoria.objects.select_related('capacitacion', 'perfil__trabajador__user'),
                             pk=pk, perfil=request.perfil)


@requiere_perfil
def dar_examen(request, pk):
    conv = _mi_convocatoria(request, pk)
    info = op.situacion(conv)
    if info['estado'] != op.ABIERTA:
        if info['estado'] == op.RESPONDIDA:
            messages.info(request, 'Ya enviaste esta evaluación.')
        else:
            messages.error(request, 'La evaluación no está abierta.')
        return redirect('portal')
    examen = info['examen']
    preguntas = list(examen.preguntas.prefetch_related('opciones'))
    valores = {}
    if request.method == 'POST':
        valores = request.POST
        try:
            reaccion = [int(request.POST.get(f'reaccion_{i}', '0') or 0) for i in range(1, 6)]
            op.enviar_respuestas(
                conv, version=int(request.POST.get('version') or 0), reaccion=reaccion,
                respuestas={str(p.pk): request.POST.get(f'p_{p.pk}', '') for p in preguntas},
                implementacion=request.POST.get('implementacion', ''), request=request)
        except op.Conflicto as exc:
            messages.error(request, str(exc))
            return redirect('portal')
        except (ValidationError, ValueError) as exc:
            _error(request, exc if isinstance(exc, ValidationError) else ValidationError('Revisa tus respuestas.'))
        else:
            messages.success(request, 'Evaluación enviada. ¡Gracias!')
            return redirect(f"{op.enlace('portal')}?vista=resultados")
    return mostrar(request, 'examen.html', {
        'conv': conv, 'cap': conv.capacitacion, 'examen': examen, 'preguntas': preguntas, 'info': info,
        'criterios': reglas.CRITERIOS_REACCION, 'escala': reglas.ESCALA, 'valores': valores,
        'peso': conv.capacitacion.peso_reaccion, 'peso_conocimiento': 100 - conv.capacitacion.peso_reaccion,
    })


@requiere_perfil
@require_POST
def pedir_reapertura(request, pk):
    conv = _mi_convocatoria(request, pk)
    try:
        op.solicitar_reapertura(conv, request=request)
        messages.success(request, 'Pediste la reapertura. RR. HH. te avisará.')
    except (ValidationError, op.Conflicto) as exc:
        _error(request, exc)
    return redirect('portal')


def _a_mi_cargo(request, pk):
    cap = get_object_or_404(Capacitacion, pk=pk)
    if cap.capacitador_id != request.perfil.pk and not acceso.es_admin(request.user):
        raise PermissionDenied
    return cap


@requiere_perfil
def registrar_ejecucion(request, pk):
    cap = _a_mi_cargo(request, pk)
    if cap.estado != Capacitacion.PROGRAMADA:
        messages.info(request, 'La ejecución ya está registrada.')
        return redirect('portal')
    form = EjecucionForm(request.POST or None, request.FILES or None, capacitacion=cap)
    if request.method == 'POST' and form.is_valid():
        try:
            op.registrar_ejecucion(cap, fecha_real=form.cleaned_data['fecha_real'],
                                   asistentes=list(form.cleaned_data['asistentes']), fotos=form.cleaned_data['fotos'],
                                   registro=form.cleaned_data['registro'], actor=request.user, request=request)
        except (ValidationError, op.Conflicto) as exc:
            _error(request, exc)
        else:
            messages.success(request, 'Ejecución registrada. Ahora entrega el examen a RR. HH.')
            return redirect('portal')
    convocados = set(cap.convocatorias.values_list('perfil_id', flat=True))
    return mostrar(request, 'ejecucion.html', {'cap': cap, 'form': form, 'convocados': convocados})


@requiere_perfil
def entregar_examen(request, pk):
    """El capacitador entrega el examen: lo arma en línea (preguntas con su clave, como un formulario; el sistema
    califica solo) o, si prefiere, adjunta el archivo para que RR. HH. lo transcriba (como el piloto)."""
    cap = _a_mi_cargo(request, pk)
    publicado = cap.examen_vigente()
    examen = cap.examenes.filter(estado=Examen.BORRADOR).order_by('-version').first()
    preguntas = op.preguntas_de(examen) if examen else []
    accion = request.POST.get('accion') if request.method == 'POST' else None
    form = EntregarExamenForm(request.POST or None, request.FILES or None) if accion == 'archivo' else \
        EntregarExamenForm()
    if accion == 'archivo':
        if form.is_valid():
            try:
                op.entregar_examen(cap, form.cleaned_data['examen'], actor=request.user, request=request)
            except ValidationError as exc:
                _error(request, exc)
            else:
                messages.success(request, 'Examen entregado a RR. HH.')
                return redirect('portal')
    elif accion in ('borrador', 'entregar'):
        preguntas = _leer_preguntas(request.POST)
        try:
            op.armar_examen_capacitador(cap, preguntas, entregar=accion == 'entregar', actor=request.user,
                                        request=request)
        except ValidationError as exc:
            _error(request, exc)
        else:
            if accion == 'entregar':
                messages.success(request, 'Examen entregado a RR. HH. Lo revisará y lo publicará para el personal.')
                return redirect(f"{op.enlace('portal')}?vista=a_cargo")
            messages.success(request, 'Borrador guardado. Puedes seguir después.')
            return redirect('entregar_examen', cap.pk)
    return mostrar(request, 'entregar_examen.html', {
        'cap': cap, 'form': form, 'publicado': publicado, 'examen': examen, 'filas': _filas_editor(preguntas),
        'tipos': Pregunta.TIPOS, 'n_preguntas': reglas.PREGUNTAS, 'admin': acceso.es_admin(request.user),
        'archivos': cap.evidencias.filter(tipo=Evidencia.EXAMEN_CAPACITADOR),
        'abrir_archivo': accion == 'archivo',
    })


@requiere_perfil
def recuperacion(request, pk):
    """RR. HH. edita todo; el responsable solo confirma que se cumplió."""
    rec = get_object_or_404(Recuperacion.objects.select_related(
        'convocatoria__capacitacion', 'convocatoria__perfil__trabajador', 'responsable__trabajador'), pk=pk)
    admin = acceso.es_admin(request.user)
    if not admin and rec.responsable_id != request.perfil.pk:
        raise Http404
    if admin:
        form = RecuperacionForm(request.POST or None, request.FILES or None, instance=Recuperacion.objects.get(pk=pk))
    else:
        form = ConfirmarRecuperacionForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        datos = dict(form.cleaned_data)
        archivo = datos.pop('archivo', None)
        if not admin:
            datos['estado'] = Recuperacion.RECUPERADA
            if not datos.get('recurso_url'):
                datos.pop('recurso_url', None)
        try:
            op.actualizar_recuperacion(rec, datos=datos, archivo=archivo, actor=request.user, request=request)
        except ValidationError as exc:
            _error(request, exc)
        else:
            messages.success(request, 'Recuperación guardada.')
            return redirect('capacitacion', rec.convocatoria.capacitacion_id) if admin else redirect('portal')
    return mostrar(request, 'recuperacion.html', {'rec': rec, 'form': form, 'admin': admin})


@requiere_perfil
def evidencia(request, pk):
    ev = get_object_or_404(Evidencia.objects.select_related('capacitacion'), pk=pk)
    cap = ev.capacitacion
    permitido = acceso.ve_todo(request.user) or (cap.capacitador_id == request.perfil.pk
                                                 and ev.tipo != Evidencia.RECUPERACION)
    if not permitido and ev.tipo == Evidencia.RECUPERACION:
        permitido = Recuperacion.objects.filter(evidencia=ev, responsable=request.perfil).exists()
    if not permitido:
        raise Http404
    try:
        return FileResponse(archivos.abrir(ev), as_attachment=request.GET.get('ver') != '1', filename=ev.nombre,
                            content_type=ev.tipo_mime)
    except (FileNotFoundError, OSError):
        raise Http404


# --- Avisos (HU-LIMS-90) -------------------------------------------------------------------------------------

@requiere_perfil
def avisos(request):
    solo = request.GET.get('solo') == 'sin_leer'
    qs = request.perfil.avisos.select_related('capacitacion')
    if solo:
        qs = qs.filter(leido_en__isnull=True)
    pagina = Paginator(qs, 30).get_page(request.GET.get('p'))
    return mostrar(request, 'avisos.html', {'pagina': pagina, 'solo': solo})


@requiere_perfil
@require_POST
def aviso_leido(request, pk):
    aviso = get_object_or_404(Aviso, pk=pk, perfil=request.perfil)
    aviso.leido_en = None if aviso.leido_en else timezone.now()
    aviso.save(update_fields=['leido_en'])
    if request.POST.get('abrir') and aviso.enlace:
        return redirect(aviso.enlace)
    volver = request.POST.get('volver')
    return redirect(volver if _siguiente_seguro(volver) else 'avisos')


@requiere_perfil
@require_POST
def avisos_leidos(request):
    request.perfil.avisos.filter(leido_en__isnull=True).update(leido_en=timezone.now())
    return redirect('avisos')


# --- Plan anual (HU-LIMS-82, 83) ------------------------------------------------------------------------------

# Etapas del plan como el piloto (`stage`) y su color.
ETAPAS = ['Programada', 'Por registrar', 'Preparar examen', 'Revisión de RR. HH.', 'En espera', 'En evaluación',
          'Vencida', 'Volver a dictar', 'Eficaz', 'Cancelada']
CLASE_ETAPA = {'Programada': 'azul', 'Por registrar': 'ambar', 'Preparar examen': 'ambar',
               'Revisión de RR. HH.': 'ambar', 'En espera': 'azul', 'En evaluación': 'azul', 'Vencida': 'rojo',
               'Volver a dictar': 'rojo', 'Eficaz': 'verde', 'Cancelada': 'gris'}


# Filtros rápidos del seguimiento (piloto `trackFilters`).
GRUPOS_SEGUIMIENTO = [('todos', 'Todos'), ('sin_responder', 'Sin responder'), ('vencida', 'Vencida'),
                      ('reapertura', 'Solicitan reapertura'), ('eficaz', 'Eficaz'), ('no_eficaz', 'No eficaz'),
                      ('por_retro', 'Por retroalimentar')]


def _grupos_persona(info, pidio):
    r = info['resultado']
    grupos = ['todos']
    if r is None:
        grupos.append('sin_responder')
        if info['estado'] == op.VENCIDA:
            grupos.append('vencida')
        if pidio:
            grupos.append('reapertura')
    elif r.eficaz:
        grupos.append('eficaz')
    else:
        grupos.append('no_eficaz')
        if not r.retroalimentacion.strip():
            grupos.append('por_retro')
    return grupos


def _resumen(cap, hoy):
    """Etapa visible y números de una capacitación del plan."""
    convs = list(cap.convocatorias.all())
    etapa, promedio, respondidos, elegibles = op.estado_capacitacion(cap, hoy, convs)
    completo = bool(elegibles) and respondidos == elegibles
    return {'cap': cap, 'estado': etapa, 'clase': CLASE_ETAPA[etapa],
            'convocados': sum(1 for c in convs if c.convocado), 'asistentes': sum(1 for c in convs if c.asistio),
            'respondidos': respondidos, 'promedio': promedio if completo else None,
            'eficaz': etapa == 'Eficaz', 'reprogramada': bool(cap.reprogramaciones.all()),
            'borrable': cap.estado != Capacitacion.EJECUTADA and not cap.evidencias.all() and not cap.examenes.all()}


def _filas_plan(g, hoy):
    """Capacitaciones del plan con los filtros de la pantalla (también para CSV y expedientes por lote)."""
    anio = int(g.get('anio') or hoy.year)
    mes = int(g.get('mes') or 0)
    vista = g.get('vista') or 'lista'
    qs = (Capacitacion.objects.filter(fecha_programada__year=anio)
          .select_related('capacitador__trabajador')
          .prefetch_related('convocatorias__resultados', 'convocatorias__recuperacion', 'examenes',
                            'reprogramaciones', 'evidencias'))
    if mes and vista not in ('anio', 'semana'):
        qs = qs.filter(fecha_programada__month=mes)
    if g.get('tipo'):
        qs = qs.filter(tipo=g['tipo'])
    if g.get('clase'):
        qs = qs.filter(clasificacion=g['clase'])
    if g.get('capacitador'):
        qs = qs.filter(capacitador_id=g['capacitador'])
    if g.get('q'):
        qs = qs.filter(Q(tema__icontains=g['q']) | Q(capacitador_externo__icontains=g['q'])
                       | Q(capacitador__trabajador__nombre_completo__icontains=g['q']))
    filas = [_resumen(c, hoy) for c in qs]
    if g.get('estado'):
        filas = [f for f in filas if f['estado'] == g['estado']]
    return filas, anio, mes, vista


@requiere_ver_todo
def plan(request):
    hoy = reglas.hoy()
    g = request.GET
    filas, anio, mes, vista = _filas_plan(g, hoy)
    contexto = {
        'filas': filas, 'anio': anio, 'mes': mes, 'vista': vista, 'meses': list(enumerate(MESES, 1)),
        'anios': range(hoy.year - 2, hoy.year + 2), 'tipos': Capacitacion.TIPOS,
        'clases': Capacitacion.CLASIFICACIONES,
        'capacitadores': PerfilCapacitacion.objects.filter(capacitaciones_a_cargo__isnull=False).distinct()
        .select_related('trabajador'),
        'estados': ETAPAS, 'filtros': g, 'hoy': hoy, 'consulta': request.GET.urlencode(),
        'pendientes_reapertura': SolicitudReapertura.objects.filter(estado=SolicitudReapertura.PENDIENTE).count(),
    }
    if vista == 'mes':
        mes_cal = mes or (hoy.month if anio == hoy.year else 1)
        por_dia = defaultdict(list)
        for f in filas:
            por_dia[f['cap'].fecha].append(f)
        semanas = calendar.Calendar(firstweekday=0).monthdatescalendar(anio, mes_cal)
        contexto.update(mes_cal=mes_cal, nombre_mes=MESES[mes_cal - 1],
                        semanas=[[(d, d.month == mes_cal, por_dia.get(d, [])) for d in s] for s in semanas])
    elif vista == 'semana':
        # Piloto: calendario semanal (lunes a domingo), con ‹ › para moverse.
        from datetime import date
        try:
            dia = date.fromisoformat(g.get('dia') or '')
        except ValueError:
            dia = hoy if anio == hoy.year else date(anio, mes or 1, 1)
        lunes = dia - timedelta(days=dia.weekday())
        por_dia = defaultdict(list)
        for f in filas:
            por_dia[f['cap'].fecha].append(f)
        dias = [lunes + timedelta(days=i) for i in range(7)]
        contexto.update(semana=[(d, por_dia.get(d, [])) for d in dias], lunes=lunes,
                        semana_antes=(lunes - timedelta(days=7)).isoformat(),
                        semana_despues=(lunes + timedelta(days=7)).isoformat(),
                        anio_antes=(lunes - timedelta(days=7)).year, anio_despues=(lunes + timedelta(days=7)).year)
    elif vista == 'anio':
        por_mes = defaultdict(list)
        for f in filas:
            por_mes[f['cap'].fecha.month].append(f)
        contexto['por_mes'] = [(n, MESES[n - 1], por_mes.get(n, [])) for n in range(1, 13)]
    return mostrar(request, 'plan.html', contexto)


@requiere_admin
def capacitacion_form(request, pk=None):
    cap = get_object_or_404(Capacitacion, pk=pk) if pk else None
    origen = None
    inicial = {}
    if not cap and request.GET.get('origen'):
        origen = get_object_or_404(Capacitacion, pk=request.GET['origen'])
        inicial = {'tema': origen.tema, 'tipo': origen.tipo, 'duracion_horas': origen.duracion_horas,
                   'capacitador': origen.capacitador_id, 'capacitador_externo': origen.capacitador_externo,
                   'convocados': list(origen.convocatorias.filter(perfil__activo=True)
                                      .values_list('perfil_id', flat=True))}
    form = CapacitacionForm(request.POST or None, instance=cap, initial=inicial)
    if request.method == 'POST' and form.is_valid():
        from .forms import correo_lims
        altas = []
        try:
            with transaction.atomic():
                if form.solo_datos:  # ya dictada o cancelada: solo sus datos
                    nueva = op.guardar_capacitacion(form.save(commit=False), None, actor=request.user,
                                                    request=request)
                    messages.success(request, 'Datos de la capacitación actualizados.')
                    return redirect('capacitacion', nueva.pk)
                # Personal del LIMS elegido que aún no estaba en capacitaciones: se da de alta con su ficha.
                altas = [op.alta_persona(nombre=t.nombre_completo, correo=correo_lims(t), trabajador=t,
                                         actor=request.user, request=request)
                         for t in form.cleaned_data['del_lims']]
                nueva = op.guardar_capacitacion(form.save(commit=False), form.cleaned_data['convocados'] + altas,
                                                actor=request.user, request=request, origen=origen)
        except ValidationError as exc:
            _error(request, exc)
        else:
            messages.success(request, 'Capacitación guardada y personal avisado.')
            if altas:
                messages.info(request, f'Se agregó al personal de capacitaciones: {", ".join(p.nombre for p in altas)}.')
            return redirect('capacitacion', nueva.pk)
    return mostrar(request, 'capacitacion_form.html', {'form': form, 'cap': cap, 'origen': origen,
                                                       'solo_datos': form.solo_datos})


@requiere_admin
@require_POST
def eliminar(request, pk):
    cap = get_object_or_404(Capacitacion, pk=pk)
    tema = cap.tema
    try:
        op.eliminar(cap, motivo=request.POST.get('motivo', ''), actor=request.user, request=request)
    except ValidationError as exc:
        _error(request, exc)
        return redirect('capacitacion', pk)
    messages.success(request, f'Capacitación «{tema}» eliminada.')
    return redirect('plan')


@requiere_perfil
@require_POST
def agregar_fotos(request, pk):
    cap = _a_mi_cargo(request, pk)
    form = FotosForm(request.POST, request.FILES)
    if form.is_valid():
        try:
            op.agregar_fotos(cap, form.cleaned_data['fotos'], actor=request.user, request=request)
        except ValidationError as exc:
            _error(request, exc)
        else:
            n = len(form.cleaned_data['fotos'])
            messages.success(request, f'{n} foto{"s" if n != 1 else ""} agregada{"s" if n != 1 else ""}.')
    else:
        for errores in form.errors.values():
            messages.error(request, ' '.join(errores))
    return redirect('capacitacion', pk) if acceso.ve_todo(request.user) else redirect('portal')


@requiere_admin
@require_POST
def quitar_foto(request, pk):
    ev = get_object_or_404(Evidencia, pk=pk)
    try:
        op.quitar_foto(ev, actor=request.user, request=request)
    except ValidationError as exc:
        _error(request, exc)
    else:
        messages.success(request, 'Foto quitada.')
    return redirect('capacitacion', ev.capacitacion_id)


@requiere_admin
@require_POST
def corregir_evidencia(request, pk):
    """Solo RR. HH. corrige una evidencia ya subida; el capacitador solo sube (pedido del Gerente 2026-12-23)."""
    ev = get_object_or_404(Evidencia, pk=pk)
    form = CorregirEvidenciaForm(request.POST, request.FILES, evidencia=ev)
    if form.is_valid():
        try:
            op.corregir_evidencia(ev, motivo=form.cleaned_data['motivo'], archivo=form.cleaned_data.get('archivo'),
                                  tipo=form.cleaned_data.get('tipo'), actor=request.user, request=request)
        except ValidationError as exc:
            _error(request, exc)
        else:
            messages.success(request, 'Evidencia corregida. El archivo anterior queda guardado en el historial.')
    else:
        for errores in form.errors.values():
            messages.error(request, ' '.join(errores))
    return redirect('capacitacion', ev.capacitacion_id)


@requiere_ver_todo
def capacitacion(request, pk):
    cap = get_object_or_404(Capacitacion.objects.select_related('capacitador__trabajador', 'origen'), pk=pk)
    hoy = reglas.hoy()
    examen = cap.examen_vigente()
    personas = []
    convs = list(cap.convocatorias.select_related('perfil__trabajador', 'recuperacion__responsable__trabajador')
                 .prefetch_related('resultados', 'reaperturas'))
    pedidas = set(SolicitudReapertura.objects.filter(convocatoria__capacitacion=cap,
                                                     estado=SolicitudReapertura.PENDIENTE)
                  .values_list('convocatoria_id', flat=True))
    conteo = {k: 0 for k, _ in GRUPOS_SEGUIMIENTO}
    for conv in convs:
        info = op.situacion(conv, examen, hoy)
        info['recuperacion'] = getattr(conv, 'recuperacion', None)
        info['grupos'] = _grupos_persona(info, conv.pk in pedidas) if examen and op.fecha_base(conv) else []
        for g in info['grupos']:
            conteo[g] += 1
        personas.append(info)
    etapa, promedio, respondidos, elegibles = op.estado_capacitacion(cap, hoy, convs)
    return mostrar(request, 'capacitacion.html', {
        'cap': cap, 'examen': examen, 'personas': personas, 'hoy': hoy, 'promedio': promedio,
        'etapa': etapa, 'clase_etapa': CLASE_ETAPA[etapa], 'respondidos': respondidos, 'elegibles': elegibles,
        'completo': bool(elegibles) and respondidos == elegibles, 'eficaz': etapa == 'Eficaz',
        'volver_a_dictar': etapa == 'Volver a dictar', 'peso_conocimiento': 100 - cap.peso_reaccion, 'repeticiones': cap.repeticiones.all(),
        'grupos': [(k, nombre, conteo[k]) for k, nombre in GRUPOS_SEGUIMIENTO],
        'por_retroalimentar': [i for i in personas if 'no_eficaz' in i['grupos']],
        'evidencias': [(e, CorregirEvidenciaForm(evidencia=e, auto_id=f'ev{e.pk}_%s'))
                       for e in cap.evidencias.all() if e.tipo != Evidencia.FOTO_SESION],
        'fotos': [e for e in cap.evidencias.all() if e.tipo == Evidencia.FOTO_SESION],
        'fotos_form': FotosForm(), 'borrable': op.se_puede_eliminar(cap),
        'reprogramaciones': cap.reprogramaciones.select_related('actor'),
        'borrador': cap.examenes.filter(estado=Examen.BORRADOR).first(),
        'reaperturas': SolicitudReapertura.objects.filter(convocatoria__capacitacion=cap,
                                                          estado=SolicitudReapertura.PENDIENTE)
        .select_related('convocatoria__perfil__trabajador'),
        'eventos': cap.eventos.select_related('actor')[:50], 'ampliar_form': AmpliarForm(),
        'cancelar_form': CancelarForm(),
        'anulados': Resultado.objects.filter(convocatoria__capacitacion=cap, anulado=True).count(),
    })


@requiere_admin
def reprogramar(request, pk):
    cap = get_object_or_404(Capacitacion, pk=pk)
    form = ReprogramarForm(request.POST or None, initial={'fecha_nueva': cap.fecha_programada,
                                                          'hora_nueva': cap.hora_inicio})
    if request.method == 'POST' and form.is_valid():
        try:
            op.reprogramar(cap, actor=request.user, request=request, **form.cleaned_data)
        except ValidationError as exc:
            _error(request, exc)
        else:
            messages.success(request, 'Capacitación reprogramada y personal avisado.')
            return redirect('capacitacion', cap.pk)
    return mostrar(request, 'reprogramar.html', {'cap': cap, 'form': form})


@requiere_admin
@require_POST
def cancelar(request, pk):
    cap = get_object_or_404(Capacitacion, pk=pk)
    form = CancelarForm(request.POST)
    if form.is_valid():
        try:
            op.cancelar(cap, motivo=form.cleaned_data['motivo'], actor=request.user, request=request)
            messages.success(request, 'Capacitación cancelada.')
        except ValidationError as exc:
            _error(request, exc)
    else:
        messages.error(request, 'Indica el motivo de la cancelación.')
    return redirect('capacitacion', cap.pk)


# --- Examen (HU-LIMS-86) ---------------------------------------------------------------------------------------

def _leer_preguntas(post):
    preguntas = []
    for i in range(1, reglas.PREGUNTAS + 1):
        tipo = post.get(f'tipo_{i}') or Pregunta.ALTERNATIVAS
        if tipo not in dict(Pregunta.TIPOS):
            tipo = Pregunta.ALTERNATIVAS
        correcta = post.get(f'correcta_{i}', '')
        if tipo == Pregunta.VF:
            opciones = [{'texto': t, 'correcta': correcta == t} for t in ('Verdadero', 'Falso')]
        else:
            opciones = [{'texto': post.get(f'opcion_{i}_{j}', ''), 'correcta': correcta == str(j)}
                        for j in range(1, reglas.MAX_OPCIONES + 1)]
        preguntas.append({'tipo': tipo, 'texto': post.get(f'texto_{i}', ''),
                          'respuesta_corta': post.get(f'corta_{i}', ''), 'opciones': opciones})
    return preguntas


def _filas_editor(preguntas):
    filas = []
    for i in range(1, reglas.PREGUNTAS + 1):
        p = preguntas[i - 1] if i <= len(preguntas) else {'tipo': Pregunta.ALTERNATIVAS, 'texto': '',
                                                          'respuesta_corta': '', 'opciones': []}
        opciones = [o['texto'] for o in p['opciones']] if p['tipo'] == Pregunta.ALTERNATIVAS else []
        opciones += [''] * (reglas.MAX_OPCIONES - len(opciones))
        correcta = next((str(j) if p['tipo'] == Pregunta.ALTERNATIVAS else o['texto']
                         for j, o in enumerate(p['opciones'], 1) if o['correcta']), '')
        filas.append({'n': i, 'tipo': p['tipo'], 'texto': p['texto'], 'corta': p.get('respuesta_corta', ''),
                      'opciones': list(enumerate(opciones[:reglas.MAX_OPCIONES], 1)), 'correcta': correcta})
    return filas


@requiere_admin
def examen(request, pk):
    cap = get_object_or_404(Capacitacion, pk=pk)
    vigente = cap.examen_vigente()
    borrador = cap.examenes.filter(estado=Examen.BORRADOR).order_by('-version').first()
    base = borrador or vigente
    preguntas = op.preguntas_de(base) if base else []
    respondido = bool(vigente and vigente.resultados.filter(anulado=False).exists())
    pedir_confirmacion = False
    if request.method == 'POST':
        preguntas = _leer_preguntas(request.POST)
        publicar = request.POST.get('accion') == 'publicar'
        try:
            op.guardar_examen(cap, preguntas, publicar=publicar, confirmar=request.POST.get('confirmar') == '1',
                              actor=request.user, request=request)
        except op.PlazoVencido:
            pedir_confirmacion = True
            messages.warning(request, f'El plazo original ya venció. Si publicas, quienes no respondieron tendrán un '
                                      f'nuevo plazo de {cap.dias_ventana} días calendario desde hoy. Si no, el examen '
                                      'queda sin publicar.')
        except op.NecesitaConfirmacion:
            pedir_confirmacion = True
            messages.warning(request, 'Este examen ya tiene respuestas. Si continúas, se archiva la versión actual, '
                                      'sus respuestas dejan de contar y el personal debe responder de nuevo.')
        except ValidationError as exc:
            _error(request, exc)
        else:
            messages.success(request, 'Examen publicado.' if publicar else 'Borrador guardado.')
            return redirect('capacitacion', cap.pk) if publicar else redirect('examen', cap.pk)
    return mostrar(request, 'examen_editor.html', {
        'cap': cap, 'filas': _filas_editor(preguntas), 'vigente': vigente, 'borrador': borrador,
        'respondido': respondido, 'pedir_confirmacion': pedir_confirmacion, 'tipos': Pregunta.TIPOS,
        'examen_capacitador': cap.evidencias.filter(tipo=Evidencia.EXAMEN_CAPACITADOR),
        'armado_por_capacitador': bool(borrador and cap.capacitador_id
                                       and borrador.creado_por_id == cap.capacitador.user.pk),
        'n_preguntas': reglas.PREGUNTAS,
    })


@requiere_perfil
def examen_previa(request, pk):
    cap = _a_mi_cargo(request, pk)
    examen = (cap.examenes.filter(estado=Examen.BORRADOR).order_by('-version').first() or cap.examen_vigente())
    if examen is None:
        raise Http404
    return mostrar(request, 'examen.html', {
        'cap': cap, 'examen': examen, 'preguntas': list(examen.preguntas.prefetch_related('opciones')),
        'criterios': reglas.CRITERIOS_REACCION, 'escala': reglas.ESCALA, 'previa': True,
        'desde_capacitador': request.GET.get('desde') == 'capacitador' or not acceso.es_admin(request.user),
        'peso': cap.peso_reaccion, 'peso_conocimiento': 100 - cap.peso_reaccion,
    })


@requiere_ver_todo
def resultado(request, pk):
    res = get_object_or_404(Resultado.objects.select_related('convocatoria__perfil__trabajador',
                                                             'convocatoria__capacitacion', 'examen'), pk=pk)
    reaccion = list(zip([c[1] for c in reglas.CRITERIOS_REACCION], res.reaccion))
    return mostrar(request, 'resultado.html', {
        'res': res, 'cap': res.convocatoria.capacitacion, 'reaccion': reaccion,
        'peso_conocimiento': 100 - res.convocatoria.capacitacion.peso_reaccion,
        'respuestas': res.respuestas.select_related('pregunta'),
    })


@requiere_admin
@require_POST
def resolver_reapertura(request, pk):
    sol = get_object_or_404(SolicitudReapertura, pk=pk)
    try:
        op.resolver_reapertura(sol, request.POST.get('accion') == 'aprobar', actor=request.user, request=request)
        messages.success(request, 'Solicitud resuelta y persona avisada.')
    except op.Conflicto as exc:
        _error(request, exc)
    return redirect('capacitacion', sol.convocatoria.capacitacion_id)


@requiere_admin
@require_POST
def ampliar(request, pk):
    conv = get_object_or_404(Convocatoria, pk=pk)
    form = AmpliarForm(request.POST)
    if form.is_valid():
        try:
            op.ampliar_plazo(conv, form.cleaned_data['desde'], actor=request.user, request=request)
            messages.success(request, f'Plazo ampliado para {conv.perfil.nombre}.')
        except ValidationError as exc:
            _error(request, exc)
    else:
        messages.error(request, 'Indica la fecha de la nueva apertura.')
    return redirect('capacitacion', conv.capacitacion_id)


# --- Personal (HU-LIMS-81) y bitácora (HU-LIMS-92) --------------------------------------------------------

@requiere_admin
def personal(request):
    filtro = request.GET.get('estado', 'activos')
    qs = PerfilCapacitacion.objects.select_related('trabajador__user', 'trabajador__rol')
    if filtro == 'activos':
        qs = qs.filter(activo=True)
    elif filtro == 'bajas':
        qs = qs.filter(activo=False)
    if request.GET.get('q'):
        q = request.GET['q']
        qs = qs.filter(Q(trabajador__nombre_completo__icontains=q) | Q(correo_acceso__icontains=q)
                       | Q(cargo__icontains=q) | Q(area__icontains=q))
    return mostrar(request, 'personal.html', {'personas': qs, 'filtro': filtro, 'q': request.GET.get('q', '')})


@requiere_admin
def persona_form(request, pk=None):
    perfil = get_object_or_404(PerfilCapacitacion, pk=pk) if pk else None
    inicial = {'correo': perfil.correo_acceso, 'cargo': perfil.cargo, 'area': perfil.area} if perfil else {}
    form = PersonaForm(request.POST or None, editar=bool(perfil), initial=inicial)
    if request.method == 'POST' and form.is_valid():
        d = form.cleaned_data
        try:
            if perfil:
                op.editar_persona(perfil, correo=d['correo'], cargo=d['cargo'], area=d['area'], actor=request.user,
                                  request=request)
            else:
                t = d.get('trabajador')
                op.alta_persona(nombre=(t.nombre_completo if t else d['nombre'].strip()), correo=d['correo'],
                                cargo=d['cargo'], area=d['area'], trabajador=t, actor=request.user, request=request)
        except ValidationError as exc:
            _error(request, exc)
        else:
            messages.success(request, 'Personal guardado.')
            return redirect('personal')
    return mostrar(request, 'persona_form.html', {'form': form, 'persona': perfil})


@requiere_admin
@require_POST
def persona_estado(request, pk):
    perfil = get_object_or_404(PerfilCapacitacion, pk=pk)
    if perfil.pk == request.perfil.pk:
        messages.error(request, 'No puedes darte de baja a ti mismo.')
    else:
        op.cambiar_estado_persona(perfil, request.POST.get('activo') == '1', actor=request.user, request=request)
        messages.success(request, 'Estado actualizado.')
    return redirect('personal')


@requiere_ver_todo
def historial(request):
    qs = EventoCapacitacion.objects.select_related('actor__trabajadorprofile', 'capacitacion')
    if request.GET.get('q'):
        q = request.GET['q']
        qs = qs.filter(Q(accion__icontains=q) | Q(capacitacion__tema__icontains=q) | Q(actor__first_name__icontains=q)
                       | Q(actor__username__icontains=q))
    pagina = Paginator(qs, 50).get_page(request.GET.get('p'))
    return mostrar(request, 'historial.html', {'pagina': pagina, 'q': request.GET.get('q', '')})


# --- Fase 2 del piloto: seguimiento, FOR-008, exportaciones, indicadores, inasistencias y configuración ---------

@requiere_admin
@require_POST
def definir_hora(request, pk):
    from .forms import HoraForm
    cap = get_object_or_404(Capacitacion, pk=pk)
    form = HoraForm(request.POST)
    if form.is_valid():
        try:
            op.definir_hora(cap, form.cleaned_data['hora_inicio'], actor=request.user, request=request)
            messages.success(request, f'Hora definida: {cap.__class__.objects.get(pk=cap.pk).horario}. Personal avisado.')
        except ValidationError as exc:
            _error(request, exc)
    else:
        messages.error(request, 'Indica una hora válida.')
    return redirect('capacitacion', cap.pk)


@requiere_admin
@require_POST
def reabrir(request, pk):
    cap = get_object_or_404(Capacitacion, pk=pk)
    try:
        n = op.reabrir_vencidas(cap, actor=request.user, request=request)
        messages.success(request, f'Plazo nuevo de {cap.dias_ventana} días desde hoy para {n} persona'
                                  f'{"s" if n != 1 else ""}.')
    except ValidationError as exc:
        _error(request, exc)
    return redirect('capacitacion', cap.pk)


@requiere_admin
@require_POST
def retroalimentacion(request, pk):
    res = get_object_or_404(Resultado.objects.select_related('convocatoria'), pk=pk)
    try:
        op.registrar_retroalimentacion(res, request.POST.get('retroalimentacion'), actor=request.user,
                                       request=request)
        messages.success(request, 'Retroalimentación guardada.')
    except ValidationError as exc:
        _error(request, exc)
    return redirect('capacitacion', res.convocatoria.capacitacion_id)


@requiere_ver_todo
def formato(request, pk):
    """VCF-RRHH-FOR-008 de una evaluación, listo para imprimir o guardar como PDF."""
    from django.templatetags.static import static
    from . import expedientes
    res = get_object_or_404(Resultado.objects.select_related(
        'convocatoria__perfil__trabajador', 'convocatoria__capacitacion__capacitador__trabajador', 'examen',
        'convocatoria__recuperacion__responsable__trabajador'), pk=pk)
    return render(request, 'capacitaciones/formato_eficacia.html', {
        **expedientes.contexto_formato(res), 'css_url': static('capacitaciones/formato.css'),
        'js_url': static('capacitaciones/capacitaciones.js'), 'logo_src': static('img/LogoF.png'),
        'volver': reverse('capacitacion', args=[res.convocatoria.capacitacion_id])})


def _descarga(contenido, nombre, tipo):
    from django.http import HttpResponse
    r = HttpResponse(contenido, content_type=tipo)
    r['Content-Disposition'] = f'attachment; filename="{nombre}"'
    return r


def _tabla(filas, nombre, ext, hoja):
    """La misma tabla en CSV (;, BOM) o en Excel."""
    from . import expedientes
    if ext == 'xlsx':
        return _descarga(expedientes.xlsx_bytes(filas, hoja), f'{nombre}.xlsx', expedientes.XLSX)
    return _descarga(expedientes.csv_bytes(filas), f'{nombre}.csv', 'text/csv; charset=utf-8')


@requiere_ver_todo
def resultados_csv(request, pk, ext='csv'):
    from . import expedientes
    cap = get_object_or_404(Capacitacion, pk=pk)
    return _tabla(expedientes.filas_resultados(cap), f'Resultados-{cap.pk}', ext, 'Resultados')


@requiere_ver_todo
def plan_csv(request, ext='csv'):
    from . import expedientes
    filas, anio, mes, _ = _filas_plan(request.GET, reglas.hoy())
    return _tabla(expedientes.filas_plan(filas), f'Plan-VICAF-{anio}{f"-{mes:02d}" if mes else ""}', ext, 'Plan')


@requiere_admin
def expediente(request, pk):
    """Expediente digital de una capacitación (uso interno: datos personales y clave del examen)."""
    from . import auditoria, expedientes
    cap = get_object_or_404(Capacitacion, pk=pk)
    contenido = expedientes.zip_de(expedientes.archivos_expediente(cap))
    auditoria.registrar(request.user, 'Descarga de expediente', 'capacitacion', cap.pk, capacitacion=cap,
                        request=request)
    return _descarga(contenido, f'VICAF-{cap.pk}-{reglas.hoy():%Y-%m-%d}.zip', 'application/zip')


@requiere_admin
@require_POST
def expedientes_lote(request):
    """Expedientes de lo filtrado en el plan: se arman en Celery (regla 7) y llegan como aviso con enlace."""
    from .tasks import armar_expedientes
    filas, anio, mes, _ = _filas_plan(request.POST, reglas.hoy())  # filtros del formulario del plan
    ids = [f['cap'].pk for f in filas if f['cap'].estado != Capacitacion.PROGRAMADA]
    if not ids:
        messages.error(request, 'No hay capacitaciones ejecutadas con esos filtros.')
    else:
        rango = f'{anio}' + (f'-{mes:02d}' if mes else '')
        transaction.on_commit(lambda: armar_expedientes.delay(ids, request.perfil.pk, rango))
        messages.success(request, f'Preparando {len(ids)} expedientes. Te llegará un aviso en la campana con el '
                                  'enlace de descarga.')
    datos = request.POST.copy()
    datos.pop('csrfmiddlewaretoken', None)
    return redirect(reverse('plan') + '?' + datos.urlencode())


@requiere_admin
def descargar_lote(request, nombre):
    """ZIP armado por `armar_expedientes`: solo lo baja quien lo pidió."""
    from correo.almacen import obtener_almacen
    if not re.fullmatch(r'[0-9a-f]{32}', nombre):
        raise Http404
    ruta = f'capacitaciones/lotes/{request.perfil.pk}/{nombre}.zip'
    almacen = obtener_almacen()
    if not almacen.exists(ruta):
        raise Http404
    return FileResponse(almacen.open(ruta, 'rb'), as_attachment=True, filename=f'VICAF-Expedientes-{nombre[:8]}.zip')


# Indicadores (piloto `dashboard`): grupos por capacitación y por participante.
METRICAS = [
    ('all', 'Plan anual'), ('late', 'Ejecución atrasada'), ('held', 'Ejecutadas'), ('prepare', 'Falta examen'),
    ('review', 'Por revisar en RR. HH.'), ('open', 'Por responder'), ('expired', 'Evaluaciones vencidas'),
    ('feedback', 'Retroalimentación pendiente'), ('repeat', 'Volver a dictar'), ('passed', 'Eficaces'),
]
POR_PARTICIPANTE = {'open', 'expired', 'feedback'}


def _arco(pct):
    """Arco SVG del anillo (sin estilos en línea: la CSP no los admite)."""
    import math
    r = 42
    largo = 2 * math.pi * r
    return {'largo': f'{largo:.2f}', 'lleno': f'{largo * pct / 100:.2f}'}


def _anillo(titulo, n, d, color):
    pct = (100 * n / d) if d else 0
    return {'titulo': titulo, 'n': n, 'd': d, 'pct': f'{pct:.1f}'.replace('.', ',').replace(',0', ''),
            'color': color, **_arco(pct)}


@requiere_ver_todo
def indicadores(request):
    return mostrar(request, 'indicadores.html', datos_indicadores(request.GET))


def datos_indicadores(g, hoy=None):
    """Indicadores del año/mes/tipo de `g` (también los sirve la API de la app)."""
    hoy = hoy or reglas.hoy()
    anios = sorted({d.year for d in Capacitacion.objects.values_list('fecha_programada', flat=True)} | {hoy.year})
    anio = int(g.get('anio') or hoy.year)
    mes = int(g.get('mes') or 0)
    tipo = g.get('tipo') or ''
    metrica = g.get('metrica') if g.get('metrica') in dict(METRICAS) else 'all'
    caps = (Capacitacion.objects.filter(fecha_programada__year=anio).exclude(estado=Capacitacion.CANCELADA)
            .select_related('capacitador__trabajador')
            .prefetch_related('convocatorias__recuperacion', 'convocatorias__perfil__trabajador', 'repeticiones'))
    if tipo:  # como el piloto: Gestión o Técnica
        caps = caps.filter(clasificacion=tipo)
    todas = list(caps)
    filas = [c for c in todas if not mes or c.fecha_programada.month == mes]
    sets = {k: [] for k, _ in METRICAS}
    total = respondidas = 0
    for cap in filas:
        etapa, promedio, respondidos, elegibles = op.estado_capacitacion(cap, hoy)
        sets['all'].append((cap, etapa))
        if cap.estado == Capacitacion.PROGRAMADA:
            if cap.fecha_programada < hoy:
                sets['late'].append((cap, f'Programada el {cap.cuando}'))
            continue
        sets['held'].append((cap, f'{cap.fecha_real:%d/%m/%Y}'))
        examen = cap.examen_vigente()
        if examen is None:
            sets['review' if etapa == 'Revisión de RR. HH.' else 'prepare'].append((cap, etapa))
            continue
        for conv in cap.convocatorias.all():
            if not op.fecha_base(conv):
                continue
            total += 1
            info = op.situacion(conv, examen, hoy)
            r = info['resultado']
            if r:
                respondidas += 1
                if not r.eficaz and not r.retroalimentacion.strip():
                    sets['feedback'].append((cap, f'{conv.perfil.nombre} · {r.nota}/5'))
            elif info['estado'] in (op.ABIERTA, op.VENCIDA):
                clave = 'expired' if info['estado'] == op.VENCIDA else 'open'
                sets[clave].append((cap, f'{conv.perfil.nombre} · Hasta {info["fin"]:%d/%m/%Y}'))
        if etapa == 'Eficaz':
            sets['passed'].append((cap, f'{promedio}/5'))
        elif etapa == 'Volver a dictar':
            sets['repeat'].append((cap, f'{promedio}/5' + (' · Repetición programada'
                                                           if cap.repeticiones.all() else '')))
    completadas = len(sets['passed']) + len(sets['repeat'])
    anillos = [_anillo('Ejecuciones registradas', len(sets['held']), len(filas), '#253776'),
               _anillo('Respuestas recibidas', respondidas, total, '#f6a31c'),
               _anillo('Capacitaciones eficaces', len(sets['passed']), completadas, '#157766')]
    # Asistencia y recuperaciones (piloto `absenceStats`): sesiones ejecutadas con convocatoria.
    convocados = faltas = recuperadas = exoneradas = 0
    for cap in filas:
        if cap.estado != Capacitacion.EJECUTADA:
            continue
        for conv in cap.convocatorias.all():
            if not conv.convocado:
                continue
            convocados += 1
            if conv.asistio is False:
                faltas += 1
                rec = getattr(conv, 'recuperacion', None)
                recuperadas += bool(rec and rec.estado == Recuperacion.RECUPERADA)
                exoneradas += bool(rec and rec.estado == Recuperacion.EXONERADA)
    # Plan por mes (o por tipo si se eligió un mes): programadas y ejecutadas.
    if mes:
        grupos = [(t, nombre) for t, nombre in Capacitacion.CLASIFICACIONES if not tipo or t == tipo]
        valores = [(nombre, [c for c in filas if c.clasificacion == t], f'?anio={anio}&mes={mes}&tipo={t}')
                   for t, nombre in grupos]
    else:
        valores = [(MESES[n - 1][:3], [c for c in filas if c.fecha_programada.month == n],
                    f'?anio={anio}&mes={n}&tipo={tipo}') for n in range(1, 13)]
    maximo = max([len(v[1]) for v in valores] + [1])
    barras = []
    for i, (nombre, lista, enlace) in enumerate(valores):
        prog, ejec = len(lista), sum(1 for c in lista if c.estado == Capacitacion.EJECUTADA)
        x = 10 + i * (560 / len(valores))
        ancho = max(8.0, 560 / len(valores) / 2 - 6)
        barras.append({'nombre': nombre, 'enlace': enlace, 'prog': prog, 'ejec': ejec,
                       'x1': f'{x:.1f}', 'x2': f'{x + ancho + 2:.1f}', 'ancho': f'{ancho:.1f}',
                       'xt': f'{x + ancho + 1:.1f}',
                       'h1': f'{140 * prog / maximo:.1f}', 'y1': f'{150 - 140 * prog / maximo:.1f}',
                       'h2': f'{140 * ejec / maximo:.1f}', 'y2': f'{150 - 140 * ejec / maximo:.1f}'})
    pendientes = lambda claves: [(k, dict(METRICAS)[k], len(sets[k]),  # noqa: E731
                                  max(len(sets[c]) for c in claves) or 1) for k in claves]
    # Motivos de postergación (piloto `reasonChart`): cambios a una fecha posterior, según la fecha postergada.
    posterg = (Reprogramacion.objects.filter(fecha_anterior__year=anio, fecha_nueva__gt=F('fecha_anterior'),
                                             capacitacion__in=[c.pk for c in todas])
               .exclude(categoria=Reprogramacion.CORRECCION).select_related('capacitacion'))
    if mes:
        posterg = posterg.filter(fecha_anterior__month=mes)
    posterg = list(posterg)
    motivos = []
    for clave, nombre in Reprogramacion.CATEGORIAS:
        items = [r for r in posterg if r.categoria == clave]
        if items:
            motivos.append({'nombre': nombre, 'items': items, 'n': len(items),
                            'pct': f'{100 * len(items) / len(posterg):.1f}'.replace('.', ',')})
    motivos.sort(key=lambda m: -m['n'])
    return {
        'anios': anios, 'anio': anio, 'mes': mes, 'tipo': tipo, 'meses': list(enumerate(MESES, 1)),
        'nombre_mes': MESES[mes - 1] if mes else 'Todo el año', 'tipos': Capacitacion.CLASIFICACIONES,
        'anillos': anillos, 'barras': barras, 'por_mes': not mes,
        'asistencia': {'convocados': convocados, 'asistieron': convocados - faltas, 'faltas': faltas,
                       'recuperadas': recuperadas, 'exoneradas': exoneradas,
                       'por_recuperar': faltas - recuperadas - exoneradas,
                       'pct': round(100 * (convocados - faltas) / convocados) if convocados else None},
        'por_capacitacion': pendientes(['late', 'prepare', 'review', 'repeat']),
        'por_participante': pendientes(['open', 'expired', 'feedback']),
        'metricas': [(k, nombre, len(sets[k])) for k, nombre in METRICAS], 'metrica': metrica,
        'nombre_metrica': dict(METRICAS)[metrica], 'casos': sets[metrica],
        'casos_participante': metrica in POR_PARTICIPANTE,
        'motivos': motivos, 'n_posterg': len(posterg), 'n_afectadas': len({r.capacitacion_id for r in posterg}),
        'filtro_base': f'anio={anio}&mes={mes or ""}&tipo={tipo}',
    }


ESTADOS_INASISTENCIA = ['Pendiente', 'Programada', 'Atrasada', 'Recuperada', 'Exonerada']


def _inasistencias(request, hoy, g=None):
    from . import expedientes
    g = request.GET if g is None else g
    qs = (Convocatoria.objects.filter(convocado=True, asistio=False, capacitacion__estado=Capacitacion.EJECUTADA)
          .select_related('perfil__trabajador', 'capacitacion', 'recuperacion__responsable__trabajador')
          .order_by('-capacitacion__fecha_real', 'perfil__trabajador__nombre_completo'))
    if g.get('anio'):
        qs = qs.filter(capacitacion__fecha_real__year=g['anio'])
    if g.get('mes'):
        qs = qs.filter(capacitacion__fecha_real__month=g['mes'])
    if g.get('q'):
        qs = qs.filter(Q(perfil__trabajador__nombre_completo__icontains=g['q']) | Q(capacitacion__tema__icontains=g['q']))
    filas = []
    for conv in qs:
        rec = getattr(conv, 'recuperacion', None)
        estado = expedientes.estado_inasistencia(rec, hoy)
        just = rec.get_justificacion_display() if rec and rec.justificacion else 'Por justificar'
        if g.get('estado') and g['estado'] not in (estado, just):
            continue
        filas.append({'conv': conv, 'rec': rec, 'estado': estado, 'justificacion': just,
                      'detalle': expedientes.texto_recuperacion(rec)})
    return filas


@requiere_admin
def inasistencias(request):
    hoy = reglas.hoy()
    filas = _inasistencias(request, hoy)
    rec = sum(1 for f in filas if f['estado'] == 'Recuperada')
    exo = sum(1 for f in filas if f['estado'] == 'Exonerada')
    anios = sorted({d.year for d in Capacitacion.objects.exclude(fecha_real=None).values_list('fecha_real', flat=True)})
    return mostrar(request, 'inasistencias.html', {
        'filas': filas, 'recuperadas': rec, 'exoneradas': exo, 'por_recuperar': len(filas) - rec - exo,
        'anios': anios, 'meses': list(enumerate(MESES, 1)), 'filtros': request.GET,
        'estados': ESTADOS_INASISTENCIA + [j for _, j in Recuperacion.JUSTIFICACIONES if j != 'Sin justificar']
        + ['Por justificar'], 'consulta': request.GET.urlencode(),
    })


@requiere_admin
def inasistencias_csv(request, ext='csv'):
    from . import expedientes
    return _tabla(expedientes.filas_inasistencias(_inasistencias(request, reglas.hoy())), 'Inasistencias', ext,
                  'Inasistencias')


@requiere_admin
def configuracion(request):
    from .forms import ConfiguracionForm
    from .models import ConfiguracionCapacitacion
    cfg = ConfiguracionCapacitacion.actual()
    form = ConfiguracionForm(request.POST or None, instance=cfg)
    if request.method == 'POST' and form.is_valid():
        anterior = {k: str(getattr(ConfiguracionCapacitacion.actual(), k)) for k in form.fields}
        cfg = form.save(commit=False)
        cfg.actualizado_por = request.user
        cfg.save()
        from . import auditoria
        auditoria.registrar(request.user, 'Configuración de evaluaciones', 'configuracion', cfg.pk, request=request,
                            cambios={k: [anterior[k], str(getattr(cfg, k))] for k in form.fields
                                     if anterior[k] != str(getattr(cfg, k))})
        messages.success(request, 'Configuración guardada. Se aplica a los exámenes que se publiquen por primera vez.')
        return redirect('configuracion')
    return mostrar(request, 'configuracion.html', {'form': form, 'cfg': cfg, 'conocimiento': 100 - cfg.peso_reaccion})
