"""Vistas de capacitaciones.<dominio>: ingreso con código, portal del trabajador y administración de RR. HH."""
import calendar
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import login, logout
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import acceso, archivos, operaciones as op, reglas
from .acceso import requiere_admin, requiere_perfil, requiere_ver_todo
from .avisos import sin_leer
from .forms import (AmpliarForm, CancelarForm, CapacitacionForm, CodigoForm, ConfirmarRecuperacionForm,
                    EjecucionForm, EntregarExamenForm, IngresarForm, PersonaForm, RecuperacionForm, ReprogramarForm)
from .models import (Aviso, Capacitacion, Convocatoria, EventoCapacitacion, Evidencia, Examen, PerfilCapacitacion,
                     Pregunta, Recuperacion, Resultado, SolicitudReapertura)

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
               .annotate(n_examenes=Count('examenes'),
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
                                   asistentes=list(form.cleaned_data['asistentes']), foto=form.cleaned_data['foto'],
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
    cap = _a_mi_cargo(request, pk)
    form = EntregarExamenForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        try:
            op.entregar_examen(cap, form.cleaned_data['examen'], actor=request.user, request=request)
        except ValidationError as exc:
            _error(request, exc)
        else:
            messages.success(request, 'Examen entregado a RR. HH.')
            return redirect('portal')
    return mostrar(request, 'entregar_examen.html', {'cap': cap, 'form': form})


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

def _resumen(cap, hoy):
    """Estado visible y números de una capacitación del plan."""
    convs = list(cap.convocatorias.all())
    examen = next((e for e in cap.examenes.all() if e.estado == Examen.PUBLICADO), None)
    validos = [r for c in convs for r in c.resultados.all() if examen and r.examen_id == examen.pk and not r.anulado]
    convocados = sum(1 for c in convs if c.convocado)
    asistentes = sum(1 for c in convs if c.asistio)
    if cap.estado == Capacitacion.CANCELADA:
        estado, clase = 'Cancelada', 'gris'
    elif cap.estado == Capacitacion.PROGRAMADA:
        estado, clase = ('Por registrar', 'ambar') if cap.fecha_programada < hoy else ('Programada', 'azul')
    elif not examen:
        estado, clase = 'Sin examen', 'ambar'
    elif validos and len(validos) >= asistentes:
        estado, clase = 'Evaluada', 'verde'
    else:
        estado, clase = 'En evaluación', 'azul'
    promedio = (sum(r.nota for r in validos) / len(validos)).quantize(Decimal('0.01')) if validos else None
    return {'cap': cap, 'estado': estado, 'clase': clase, 'convocados': convocados, 'asistentes': asistentes,
            'respondidos': len(validos), 'promedio': promedio,
            'eficaz': promedio is not None and promedio >= cap.umbral,
            'reprogramada': bool(cap.reprogramaciones.all())}


@requiere_ver_todo
def plan(request):
    hoy = reglas.hoy()
    g = request.GET
    anio = int(g.get('anio') or hoy.year)
    mes = int(g.get('mes') or 0)
    vista = g.get('vista') or 'lista'
    qs = (Capacitacion.objects.filter(fecha_programada__year=anio)
          .select_related('capacitador__trabajador')
          .prefetch_related('convocatorias__resultados', 'examenes', 'reprogramaciones'))
    if mes and vista != 'anio':
        qs = qs.filter(fecha_programada__month=mes)
    if g.get('tipo'):
        qs = qs.filter(tipo=g['tipo'])
    if g.get('capacitador'):
        qs = qs.filter(capacitador_id=g['capacitador'])
    if g.get('q'):
        qs = qs.filter(Q(tema__icontains=g['q']) | Q(capacitador_externo__icontains=g['q'])
                       | Q(capacitador__trabajador__nombre_completo__icontains=g['q']))
    filas = [_resumen(c, hoy) for c in qs]
    if g.get('estado'):
        filas = [f for f in filas if f['estado'] == g['estado']]
    contexto = {
        'filas': filas, 'anio': anio, 'mes': mes, 'vista': vista, 'meses': list(enumerate(MESES, 1)),
        'anios': range(hoy.year - 2, hoy.year + 2), 'tipos': Capacitacion.TIPOS,
        'capacitadores': PerfilCapacitacion.objects.filter(capacitaciones_a_cargo__isnull=False).distinct()
        .select_related('trabajador'),
        'estados': ['Programada', 'Por registrar', 'Sin examen', 'En evaluación', 'Evaluada', 'Cancelada'],
        'filtros': g, 'hoy': hoy,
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
    if cap and cap.estado != Capacitacion.PROGRAMADA:
        messages.error(request, 'Solo se edita una capacitación programada.')
        return redirect('capacitacion', cap.pk)
    inicial = {}
    if not cap and request.GET.get('origen'):
        origen = get_object_or_404(Capacitacion, pk=request.GET['origen'])
        inicial = {'tema': origen.tema, 'tipo': origen.tipo, 'duracion_horas': origen.duracion_horas,
                   'capacitador': origen.capacitador_id, 'capacitador_externo': origen.capacitador_externo,
                   'convocados': list(origen.convocatorias.filter(perfil__activo=True)
                                      .values_list('perfil_id', flat=True))}
    form = CapacitacionForm(request.POST or None, instance=cap, initial=inicial)
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                altas = [op.alta_persona(nombre=op.nombre_desde_correo(c), correo=c, actor=request.user,
                                         request=request) for c in form.cleaned_data['nuevos']]
                nueva = op.guardar_capacitacion(form.save(commit=False), form.cleaned_data['convocados'] + altas,
                                                actor=request.user, request=request, origen=origen)
        except ValidationError as exc:
            _error(request, exc)
        else:
            messages.success(request, 'Capacitación guardada y personal avisado.')
            if altas:
                messages.warning(request, f'Se dio de alta a {len(altas)} persona{"s" if len(altas) > 1 else ""} '
                                          f'nueva{"s" if len(altas) > 1 else ""} por su correo: '
                                          + ', '.join(p.correo_acceso for p in altas)
                                          + '. Completa su nombre y cargo en Personal.')
            return redirect('capacitacion', nueva.pk)
    return mostrar(request, 'capacitacion_form.html', {'form': form, 'cap': cap, 'origen': origen})


@requiere_ver_todo
def capacitacion(request, pk):
    cap = get_object_or_404(Capacitacion.objects.select_related('capacitador__trabajador', 'origen'), pk=pk)
    hoy = reglas.hoy()
    examen = cap.examen_vigente()
    personas = []
    for conv in (cap.convocatorias.select_related('perfil__trabajador', 'recuperacion__responsable__trabajador')
                 .prefetch_related('resultados', 'reaperturas')):
        info = op.situacion(conv, examen, hoy)
        info['recuperacion'] = getattr(conv, 'recuperacion', None)
        personas.append(info)
    validos = [i['resultado'] for i in personas if i['resultado'] and not i['resultado'].anulado]
    promedio = (sum(r.nota for r in validos) / len(validos)).quantize(Decimal('0.01')) if validos else None
    return mostrar(request, 'capacitacion.html', {
        'cap': cap, 'examen': examen, 'personas': personas, 'hoy': hoy, 'promedio': promedio,
        'eficaz': promedio is not None and promedio >= cap.umbral,
        'evidencias': cap.evidencias.all(), 'reprogramaciones': cap.reprogramaciones.select_related('actor'),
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
    form = ReprogramarForm(request.POST or None)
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
                        for j in range(1, 5)]
        preguntas.append({'tipo': tipo, 'texto': post.get(f'texto_{i}', ''),
                          'respuesta_corta': post.get(f'corta_{i}', ''), 'opciones': opciones})
    return preguntas


def _filas_editor(preguntas):
    filas = []
    for i in range(1, reglas.PREGUNTAS + 1):
        p = preguntas[i - 1] if i <= len(preguntas) else {'tipo': Pregunta.ALTERNATIVAS, 'texto': '',
                                                          'respuesta_corta': '', 'opciones': []}
        opciones = [o['texto'] for o in p['opciones']] if p['tipo'] == Pregunta.ALTERNATIVAS else []
        opciones += [''] * (4 - len(opciones))
        correcta = next((str(j) if p['tipo'] == Pregunta.ALTERNATIVAS else o['texto']
                         for j, o in enumerate(p['opciones'], 1) if o['correcta']), '')
        filas.append({'n': i, 'tipo': p['tipo'], 'texto': p['texto'], 'corta': p.get('respuesta_corta', ''),
                      'opciones': list(enumerate(opciones[:4], 1)), 'correcta': correcta})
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
    })


@requiere_admin
def examen_previa(request, pk):
    cap = get_object_or_404(Capacitacion, pk=pk)
    examen = (cap.examenes.filter(estado=Examen.BORRADOR).order_by('-version').first() or cap.examen_vigente())
    if examen is None:
        raise Http404
    return mostrar(request, 'examen.html', {
        'cap': cap, 'examen': examen, 'preguntas': list(examen.preguntas.prefetch_related('opciones')),
        'criterios': reglas.CRITERIOS_REACCION, 'escala': reglas.ESCALA, 'previa': True,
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
