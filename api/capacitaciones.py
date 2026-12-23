"""Capacitaciones del personal en la app (HU-APP-40 a 45).

[Decisión Gerente 2026-12-23] La app tiene lo mismo que capacitaciones.<dominio> en escritorio para quien entra
con usuario y clave del LIMS y tiene un perfil de capacitaciones activo (el personal «solo capacitaciones» sigue
en la web con su código). Esta capa no tiene reglas propias: cada escritura pasa por `capacitaciones/operaciones.py`
con los mismos formularios de `capacitaciones/forms.py`, y quién ve qué sale de `capacitaciones/acceso.py`:

- 403 `sin_perfil` si el usuario no está en el personal de capacitaciones;
- 404 si la convocatoria, la recuperación o la evidencia no es suya; 403 si su rol no alcanza
  (`capacitaciones.administrar` para RR. HH., `capacitaciones.ver` para ver el plan).

Los archivos que en la web se descargan (CSV/Excel, FOR-008, expediente ZIP, lote, evidencias en PDF) se abren
en el navegador del celular con el mismo enlace firmado de un solo uso (60 s) del acceso directo del LIMS
(`capacitaciones/enlaces.py`): la misma vista de la web arma el archivo.
"""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.urls import Resolver404, resolve, reverse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from capacitaciones import acceso, archivos, operaciones as op, reglas
from capacitaciones import views as web
from capacitaciones.avisos import sin_leer
from capacitaciones.forms import (AmpliarForm, CancelarForm, CapacitacionForm, ConfiguracionForm, CorregirEvidenciaForm,
                                  ConfirmarRecuperacionForm, EjecucionForm, EntregarExamenForm, FotosForm, HoraForm,
                                  PersonaForm, RecuperacionForm, ReprogramarForm, correo_lims, personal_lims_sin_perfil)
from capacitaciones.middleware import URLCONF
from capacitaciones.models import (Capacitacion, ConfiguracionCapacitacion, Convocatoria, EventoCapacitacion,
                                   Evidencia, Examen, PerfilCapacitacion, Pregunta, Recuperacion, Reprogramacion,
                                   Resultado, SolicitudReapertura)

TAG = 'Capacitaciones'
ESQUEMA = extend_schema(tags=[TAG], request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)


class SinPerfil(APIException):
    status_code = 403
    default_detail = 'No estás en el personal de capacitaciones. Pide a RR. HH. que te dé de alta.'
    default_code = 'sin_perfil'


# --- Utilidades ---------------------------------------------------------------------------------------------

def _perfil(request):
    perfil = acceso.perfil_de(request.user)
    if perfil is None:
        raise SinPerfil()
    request.perfil = perfil
    return perfil


def _exigir_admin(request):
    _perfil(request)
    if not acceso.es_admin(request.user):
        raise PermissionDenied('Solo RR. HH. (permiso «Administrar capacitaciones»).')


def _exigir_ver_todo(request):
    _perfil(request)
    if not acceso.ve_todo(request.user):
        raise PermissionDenied('No tienes permiso para ver el plan de capacitaciones.')


def _errores(exc, status_code=400):
    """ValidationError / Conflicto / formulario → {"detail": "...", "errores": {...}}."""
    if hasattr(exc, 'errors') and hasattr(exc, 'is_valid'):  # formulario de Django
        errores = {campo: [str(m) for m in msgs] for campo, msgs in exc.errors.items()}
        primero = next((m[0] for m in errores.values() if m), 'Revisa los datos.')
        return Response({'detail': primero, 'errores': errores}, status=status_code)
    if isinstance(exc, ValidationError):
        mensajes = exc.messages
        return Response({'detail': ' '.join(mensajes), 'errores': {'__all__': mensajes}}, status=status_code)
    return Response({'detail': str(exc)}, status=status.HTTP_409_CONFLICT)


def _fecha(d):
    return d.isoformat() if d else None


def _hora(h):
    return h.strftime('%H:%M') if h else None


def _dec(v):
    return None if v is None else float(v)


def _persona(p):
    if p is None:
        return None
    return {'id': p.pk, 'nombre': p.nombre, 'cargo': p.cargo, 'area': p.area, 'correo': p.correo_acceso,
            'activo': p.activo}


def _cap_corta(cap):
    return {
        'id': cap.pk, 'tema': cap.tema, 'tipo': cap.tipo, 'tipo_visible': cap.get_tipo_display(),
        'clasificacion': cap.clasificacion, 'clasificacion_visible': cap.get_clasificacion_display(),
        'estado': cap.estado, 'estado_visible': cap.get_estado_display(),
        'fecha_programada': _fecha(cap.fecha_programada), 'fecha_real': _fecha(cap.fecha_real),
        'fecha': _fecha(cap.fecha), 'hora_inicio': _hora(cap.hora_inicio), 'horario': cap.horario,
        'cuando': cap.cuando, 'duracion_horas': _dec(cap.duracion_horas),
        'capacitador': _persona(cap.capacitador) if cap.capacitador_id else None,
        'capacitador_externo': cap.capacitador_externo, 'nombre_capacitador': cap.nombre_capacitador,
    }


def _evidencia(ev):
    return {'id': ev.pk, 'tipo': ev.tipo, 'tipo_visible': ev.get_tipo_display(), 'nombre': ev.nombre,
            'tipo_mime': ev.tipo_mime, 'tamano': ev.tamano, 'es_imagen': ev.tipo_mime.startswith('image/'),
            'creado': ev.creado,
            'tipos_corregir': ([{'valor': k, 'texto': v} for k, v in Evidencia.TIPOS if k in op.TIPOS_INTERCAMBIABLES]
                               if ev.tipo in op.TIPOS_INTERCAMBIABLES else [])}


def _resultado(r):
    if r is None:
        return None
    return {'id': r.pk, 'nota': _dec(r.nota), 'eficaz': r.eficaz, 'aciertos': r.aciertos, 'enviado_en': r.enviado_en,
            'version': r.examen.version, 'retroalimentacion': r.retroalimentacion, 'anulado': r.anulado}


def _recuperacion(rec):
    if rec is None:
        return None
    return {'id': rec.pk, 'estado': rec.estado, 'estado_visible': rec.get_estado_display(),
            'justificacion': rec.justificacion, 'justificacion_visible': rec.get_justificacion_display(),
            'modalidad': rec.modalidad, 'modalidad_visible': rec.get_modalidad_display(),
            'responsable': _persona(rec.responsable) if rec.responsable_id else None,
            'fecha_prevista': _fecha(rec.fecha_prevista), 'fecha_efectiva': _fecha(rec.fecha_efectiva),
            'recurso_url': rec.recurso_url, 'observacion': rec.observacion,
            'evidencia': _evidencia(rec.evidencia) if rec.evidencia_id else None}


def _situacion(info):
    conv = info['conv']
    examen = info.get('examen')
    return {
        'convocatoria_id': conv.pk, 'estado': info['estado'], 'inicio': _fecha(info['inicio']),
        'fin': _fecha(info['fin']), 'convocado': conv.convocado, 'asistio': conv.asistio,
        'examen_version': examen.version if examen else None, 'resultado': _resultado(info['resultado']),
        'reapertura': ({'estado': info['reapertura'].estado, 'estado_visible': info['reapertura'].get_estado_display()}
                       if info.get('reapertura') else None),
    }


def _preguntas_editor(preguntas):
    """Las 10 preguntas del editor (vacías si faltan), con la clave: `correcta` = índice de la opción (desde 1)
    para alternativas o «Verdadero»/«Falso»."""
    filas = []
    for f in web._filas_editor(preguntas):
        filas.append({'n': f['n'], 'tipo': f['tipo'], 'texto': f['texto'], 'respuesta_corta': f['corta'],
                      'opciones': [t for _, t in f['opciones']], 'correcta': f['correcta']})
    return filas


def _leer_preguntas(datos):
    """Preguntas en JSON de la app → mismo formato que `views._leer_preguntas` (POST del editor web)."""
    post = {}
    for i, p in enumerate((datos.get('preguntas') or [])[:reglas.PREGUNTAS], 1):
        post[f'tipo_{i}'] = p.get('tipo') or Pregunta.ALTERNATIVAS
        post[f'texto_{i}'] = p.get('texto') or ''
        post[f'corta_{i}'] = p.get('respuesta_corta') or ''
        post[f'correcta_{i}'] = str(p.get('correcta') or '')
        for j, texto in enumerate((p.get('opciones') or [])[:reglas.MAX_OPCIONES], 1):
            post[f'opcion_{i}_{j}'] = texto or ''
    return web._leer_preguntas(post)


def _examen_publico(examen):
    """Preguntas para quien responde, sin la clave. Se responde con el `id` de la opción (alternativas y V/F) o con
    el texto (respuesta corta), como el formulario web."""
    return [{'id': p.pk, 'orden': p.orden, 'tipo': p.tipo, 'texto': p.texto,
             'opciones': [{'id': o.pk, 'texto': o.texto} for o in p.opciones.all()]}
            for p in examen.preguntas.prefetch_related('opciones')]


# --- Inicio y portal (HU-APP-40) -----------------------------------------------------------------------------

class InicioView(APIView):
    """Quién soy en capacitaciones y qué puedo hacer."""

    @ESQUEMA
    def get(self, request):
        perfil = _perfil(request)
        return Response({
            'perfil': _persona(perfil), 'es_admin': acceso.es_admin(request.user),
            've_todo': acceso.ve_todo(request.user), 'avisos_sin_leer': sin_leer(perfil),
            'reaperturas_pendientes': (SolicitudReapertura.objects.filter(estado=SolicitudReapertura.PENDIENTE).count()
                                       if acceso.es_admin(request.user) else 0),
            'criterios_reaccion': [{'clave': k, 'texto': t} for k, t in reglas.CRITERIOS_REACCION],
            'escala': [{'valor': v, 'texto': t} for v, t in reglas.ESCALA],
            'preguntas': reglas.PREGUNTAS, 'max_opciones': reglas.MAX_OPCIONES,
        })


class PortalView(APIView):
    """Pendientes, mis capacitaciones, a mi cargo, recuperaciones y resultados (= portal web)."""

    @ESQUEMA
    def get(self, request):
        perfil = _perfil(request)
        hoy = reglas.hoy()
        convs = (perfil.convocatorias.exclude(capacitacion__estado=Capacitacion.CANCELADA)
                 .select_related('capacitacion__capacitador__trabajador', 'recuperacion__responsable__trabajador')
                 .order_by('-capacitacion__fecha_programada'))
        mias = []
        for conv in convs:
            info = op.situacion(conv, hoy=hoy)
            fila = _situacion(info)
            fila['capacitacion'] = _cap_corta(conv.capacitacion)
            fila['recuperacion'] = _recuperacion(getattr(conv, 'recuperacion', None))
            mias.append(fila)
        a_cargo = (perfil.capacitaciones_a_cargo.exclude(estado=Capacitacion.CANCELADA)
                   .annotate(n_examenes=Count('examenes', filter=Q(examenes__entregado_en__isnull=False)
                                              | ~Q(examenes__estado=Examen.BORRADOR), distinct=True),
                             n_publicados=Count('examenes', filter=Q(examenes__estado=Examen.PUBLICADO), distinct=True),
                             n_borradores=Count('examenes', filter=Q(examenes__estado=Examen.BORRADOR,
                                                                     examenes__entregado_en__isnull=True),
                                                distinct=True),
                             n_entregados=Count('evidencias', filter=Q(evidencias__tipo=Evidencia.EXAMEN_CAPACITADOR)),
                             n_fotos=Count('evidencias', filter=Q(evidencias__tipo=Evidencia.FOTO_SESION)))
                   .select_related('capacitador__trabajador').order_by('-fecha_programada'))
        cargo = []
        for c in a_cargo:
            fila = _cap_corta(c)
            tarea = (c.estado == Capacitacion.PROGRAMADA and c.fecha_programada <= hoy
                     or c.estado == Capacitacion.EJECUTADA and not c.n_entregados and not c.n_examenes)
            fila.update({'examen_entregado': bool(c.n_examenes or c.n_entregados),
                         'examen_publicado': bool(c.n_publicados), 'examen_borrador': bool(c.n_borradores),
                         'fotos': c.n_fotos, 'es_tarea': tarea,
                         'puede_registrar': c.estado == Capacitacion.PROGRAMADA})
            cargo.append(fila)
        recuperaciones = (Recuperacion.objects.filter(responsable=perfil)
                          .exclude(estado__in=[Recuperacion.RECUPERADA, Recuperacion.EXONERADA])
                          .select_related('convocatoria__perfil__trabajador', 'convocatoria__capacitacion'))
        recs = [{**_recuperacion(r), 'persona': r.convocatoria.perfil.nombre,
                 'capacitacion': _cap_corta(r.convocatoria.capacitacion)} for r in recuperaciones]
        pendientes = [m for m in mias if m['estado'] in (op.ABIERTA, op.VENCIDA, op.ESPERANDO)]
        tareas = [c for c in cargo if c['es_tarea']]
        return Response({
            'pendientes': pendientes, 'mias': mias, 'a_cargo': cargo, 'tareas': tareas, 'recuperaciones': recs,
            'resultados': [m for m in mias if m['resultado']],
            'n_pendientes': sum(1 for m in pendientes if m['estado'] != op.ESPERANDO) + len(tareas) + len(recs),
            'avisos_sin_leer': sin_leer(perfil),
        })


def _mi_convocatoria(request, pk):
    perfil = _perfil(request)
    return get_object_or_404(Convocatoria.objects.select_related('capacitacion', 'perfil__trabajador__user'),
                             pk=pk, perfil=perfil)


class DarExamenView(APIView):
    """GET la evaluación abierta (sin la clave); POST las respuestas (la nota la calcula el servidor)."""

    @ESQUEMA
    def get(self, request, pk):
        conv = _mi_convocatoria(request, pk)
        info = op.situacion(conv)
        if info['estado'] != op.ABIERTA:
            texto = 'Ya enviaste esta evaluación.' if info['estado'] == op.RESPONDIDA else 'La evaluación no está abierta.'
            return Response({'detail': texto, 'estado': info['estado']}, status=status.HTTP_409_CONFLICT)
        examen = info['examen']
        cap = conv.capacitacion
        return Response({
            'capacitacion': _cap_corta(cap), 'situacion': _situacion(info), 'version': examen.version,
            'preguntas': _examen_publico(examen), 'peso_reaccion': cap.peso_reaccion,
            'peso_conocimiento': 100 - cap.peso_reaccion, 'umbral': _dec(cap.umbral),
            'criterios_reaccion': [{'clave': k, 'texto': t} for k, t in reglas.CRITERIOS_REACCION],
            'escala': [{'valor': v, 'texto': t} for v, t in reglas.ESCALA],
        })

    @ESQUEMA
    def post(self, request, pk):
        conv = _mi_convocatoria(request, pk)
        d = request.data
        try:
            reaccion = [int(x) for x in (d.get('reaccion') or [])]
            res = op.enviar_respuestas(
                conv, version=int(d.get('version') or 0), reaccion=reaccion,
                respuestas={str(k): str(v) for k, v in (d.get('respuestas') or {}).items()},
                implementacion=d.get('implementacion') or '', request=request)
        except op.Conflicto as exc:
            return _errores(exc)
        except ValidationError as exc:
            return _errores(exc)
        except (TypeError, ValueError):
            return Response({'detail': 'Revisa tus respuestas.'}, status=400)
        return Response({'resultado': _resultado(res)}, status=201)


class ReaperturaView(APIView):
    @ESQUEMA
    def post(self, request, pk):
        conv = _mi_convocatoria(request, pk)
        try:
            op.solicitar_reapertura(conv, request=request)
        except (ValidationError, op.Conflicto) as exc:
            return _errores(exc)
        return Response({'detail': 'Pediste la reapertura. RR. HH. te avisará.'}, status=201)


# --- Capacitador (HU-APP-41, 42) -------------------------------------------------------------------------------

def _a_mi_cargo(request, pk):
    perfil = _perfil(request)
    cap = get_object_or_404(Capacitacion.objects.select_related('capacitador__trabajador'), pk=pk)
    if cap.capacitador_id != perfil.pk and not acceso.es_admin(request.user):
        raise PermissionDenied('No estás a cargo de esta capacitación.')
    return cap


class EjecucionView(APIView):
    """GET datos para registrar (convocados, personal activo); POST multipart: fecha_real, asistentes[], fotos[],
    registro (mismo `EjecucionForm` de la web)."""
    parser_classes = [MultiPartParser, FormParser]

    @ESQUEMA
    def get(self, request, pk):
        cap = _a_mi_cargo(request, pk)
        convocados = set(cap.convocatorias.values_list('perfil_id', flat=True))
        return Response({
            'capacitacion': _cap_corta(cap), 'puede_registrar': cap.estado == Capacitacion.PROGRAMADA,
            'hoy': _fecha(reglas.hoy()),
            'personas': [{**_persona(p), 'convocado': p.pk in convocados}
                         for p in PerfilCapacitacion.objects.filter(activo=True).select_related('trabajador')],
        })

    @ESQUEMA
    def post(self, request, pk):
        cap = _a_mi_cargo(request, pk)
        if cap.estado != Capacitacion.PROGRAMADA:
            return Response({'detail': 'La ejecución ya está registrada.'}, status=409)
        form = EjecucionForm(request.data, request.FILES, capacitacion=cap)
        if not form.is_valid():
            return _errores(form)
        try:
            op.registrar_ejecucion(cap, fecha_real=form.cleaned_data['fecha_real'],
                                   asistentes=list(form.cleaned_data['asistentes']), fotos=form.cleaned_data['fotos'],
                                   registro=form.cleaned_data['registro'], actor=request.user, request=request)
        except (ValidationError, op.Conflicto) as exc:
            return _errores(exc)
        return Response({'detail': 'Ejecución registrada. Ahora entrega el examen a RR. HH.'}, status=201)


class FotosView(APIView):
    """POST multipart `fotos` (varias): más fotos de la sesión (capacitador o RR. HH.)."""
    parser_classes = [MultiPartParser]

    @ESQUEMA
    def post(self, request, pk):
        cap = _a_mi_cargo(request, pk)
        form = FotosForm(request.data, request.FILES)
        if not form.is_valid():
            return _errores(form)
        try:
            op.agregar_fotos(cap, form.cleaned_data['fotos'], actor=request.user, request=request)
        except ValidationError as exc:
            return _errores(exc)
        n = len(form.cleaned_data['fotos'])
        return Response({'detail': f'{n} foto{"s" if n != 1 else ""} agregada{"s" if n != 1 else ""}.'}, status=201)


class ExamenCapacitadorView(APIView):
    """El capacitador arma el examen en línea (10 preguntas con su clave) o adjunta el archivo.
    POST JSON {accion: borrador|entregar, preguntas: [...]} o multipart {accion: archivo, examen: archivo}."""
    parser_classes = [JSONParser, MultiPartParser]

    @ESQUEMA
    def get(self, request, pk):
        cap = _a_mi_cargo(request, pk)
        publicado = cap.examen_vigente()
        borrador = cap.examenes.filter(estado=Examen.BORRADOR).order_by('-version').first()
        return Response({
            'capacitacion': _cap_corta(cap), 'publicado': bool(publicado),
            'borrador': ({'version': borrador.version, 'entregado_en': borrador.entregado_en} if borrador else None),
            'preguntas': _preguntas_editor(op.preguntas_de(borrador) if borrador else []),
            'tipos': [{'valor': v, 'texto': t} for v, t in Pregunta.TIPOS],
            'archivos': [_evidencia(e) for e in cap.evidencias.filter(tipo=Evidencia.EXAMEN_CAPACITADOR)],
            'puede_entregar': cap.estado == Capacitacion.EJECUTADA and not publicado,
        })

    @ESQUEMA
    def post(self, request, pk):
        cap = _a_mi_cargo(request, pk)
        accion = request.data.get('accion')
        if accion == 'archivo':
            form = EntregarExamenForm(request.data, request.FILES)
            if not form.is_valid():
                return _errores(form)
            try:
                op.entregar_examen(cap, form.cleaned_data['examen'], actor=request.user, request=request)
            except ValidationError as exc:
                return _errores(exc)
            return Response({'detail': 'Examen entregado a RR. HH.'}, status=201)
        if accion not in ('borrador', 'entregar'):
            return Response({'detail': 'Acción no válida.'}, status=400)
        try:
            op.armar_examen_capacitador(cap, _leer_preguntas(request.data), entregar=accion == 'entregar',
                                        actor=request.user, request=request)
        except ValidationError as exc:
            return _errores(exc)
        if accion == 'entregar':
            return Response({'detail': 'Examen entregado a RR. HH. Lo revisará y lo publicará para el personal.'})
        return Response({'detail': 'Borrador guardado. Puedes seguir después.'})


class RecuperacionView(APIView):
    """RR. HH. edita todo; el responsable solo confirma que se cumplió (como la web)."""
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def _rec(self, request, pk):
        perfil = _perfil(request)
        rec = get_object_or_404(Recuperacion.objects.select_related(
            'convocatoria__capacitacion', 'convocatoria__perfil__trabajador', 'responsable__trabajador'), pk=pk)
        admin = acceso.es_admin(request.user)
        if not admin and rec.responsable_id != perfil.pk:
            raise Http404
        return rec, admin

    @ESQUEMA
    def get(self, request, pk):
        rec, admin = self._rec(request, pk)
        return Response({
            **_recuperacion(rec), 'admin': admin, 'persona': rec.convocatoria.perfil.nombre,
            'capacitacion': _cap_corta(rec.convocatoria.capacitacion),
            'opciones': {'estados': _choices(Recuperacion.ESTADOS),
                         'justificaciones': _choices(Recuperacion.JUSTIFICACIONES),
                         'modalidades': _choices(Recuperacion.MODALIDADES)},
        })

    @ESQUEMA
    def post(self, request, pk):
        rec, admin = self._rec(request, pk)
        if admin:
            form = RecuperacionForm(request.data, request.FILES, instance=Recuperacion.objects.get(pk=pk))
        else:
            form = ConfirmarRecuperacionForm(request.data, request.FILES)
        if not form.is_valid():
            return _errores(form)
        datos = dict(form.cleaned_data)
        archivo = datos.pop('archivo', None)
        if not admin:
            datos['estado'] = Recuperacion.RECUPERADA
            if not datos.get('recurso_url'):
                datos.pop('recurso_url', None)
        try:
            op.actualizar_recuperacion(rec, datos=datos, archivo=archivo, actor=request.user, request=request)
        except ValidationError as exc:
            return _errores(exc)
        return Response({'detail': 'Recuperación guardada.'})


class EvidenciaView(APIView):
    """GET el archivo (fotos en la app); POST la corrige (RR. HH.); DELETE quita una foto de la sesión (queda una)."""

    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(tags=[TAG], responses={(200, 'application/octet-stream'): OpenApiTypes.BINARY})
    def get(self, request, pk):
        perfil = _perfil(request)
        ev = get_object_or_404(Evidencia.objects.select_related('capacitacion'), pk=pk)
        cap = ev.capacitacion
        permitido = acceso.ve_todo(request.user) or (cap.capacitador_id == perfil.pk
                                                     and ev.tipo != Evidencia.RECUPERACION)
        if not permitido and ev.tipo == Evidencia.RECUPERACION:
            permitido = Recuperacion.objects.filter(evidencia=ev, responsable=perfil).exists()
        if not permitido:
            raise Http404
        try:
            return FileResponse(archivos.abrir(ev), filename=ev.nombre, content_type=ev.tipo_mime)
        except (FileNotFoundError, OSError):
            raise Http404

    @ESQUEMA
    def post(self, request, pk):
        """Solo RR. HH. corrige una evidencia ya subida (multipart: motivo, archivo y/o tipo); nada se borra."""
        _exigir_admin(request)
        ev = get_object_or_404(Evidencia, pk=pk)
        form = CorregirEvidenciaForm(request.data, request.FILES, evidencia=ev)
        if not form.is_valid():
            return _errores(form)
        try:
            ev = op.corregir_evidencia(ev, motivo=form.cleaned_data['motivo'], archivo=form.cleaned_data.get('archivo'),
                                       tipo=form.cleaned_data.get('tipo'), actor=request.user, request=request)
        except ValidationError as exc:
            return _errores(exc)
        return Response({'detail': 'Evidencia corregida. El archivo anterior queda guardado en el historial.',
                         'evidencia': _evidencia(ev)})

    @ESQUEMA
    def delete(self, request, pk):
        _exigir_admin(request)
        ev = get_object_or_404(Evidencia, pk=pk)
        try:
            op.quitar_foto(ev, actor=request.user, request=request)
        except ValidationError as exc:
            return _errores(exc)
        return Response(status=204)


# --- Avisos (HU-LIMS-90) -----------------------------------------------------------------------------------

def _destino_aviso(enlace):
    """Pantalla de la app para el enlace web del aviso: {pantalla, id}."""
    if not enlace:
        return None
    try:
        r = resolve(enlace.split('?')[0], urlconf=URLCONF)
    except Resolver404:
        return None
    pk = r.kwargs.get('pk')
    return {'pantalla': r.url_name, 'id': pk}


class AvisosView(APIView):
    @ESQUEMA
    def get(self, request):
        perfil = _perfil(request)
        qs = perfil.avisos.select_related('capacitacion')
        if request.query_params.get('solo') == 'sin_leer':
            qs = qs.filter(leido_en__isnull=True)
        total = qs.count()
        desde = max(int(request.query_params.get('desde') or 0), 0)
        items = [{'id': a.pk, 'tipo': a.tipo, 'titulo': a.titulo, 'texto': a.texto, 'creado': a.creado,
                  'leido': a.leido_en is not None, 'capacitacion_id': a.capacitacion_id,
                  'destino': _destino_aviso(a.enlace)} for a in qs[desde:desde + 30]]
        return Response({'total': total, 'sin_leer': sin_leer(perfil), 'avisos': items})


class AvisoLeidoView(APIView):
    """POST cambia leído/no leído (como la campana web)."""

    @ESQUEMA
    def post(self, request, pk):
        perfil = _perfil(request)
        aviso = get_object_or_404(perfil.avisos, pk=pk)
        if 'leido' in request.data:
            aviso.leido_en = timezone.now() if request.data.get('leido') else None
        else:
            aviso.leido_en = None if aviso.leido_en else timezone.now()
        aviso.save(update_fields=['leido_en'])
        return Response({'leido': aviso.leido_en is not None, 'sin_leer': sin_leer(perfil)})


class AvisosLeidosView(APIView):
    @ESQUEMA
    def post(self, request):
        perfil = _perfil(request)
        perfil.avisos.filter(leido_en__isnull=True).update(leido_en=timezone.now())
        return Response({'sin_leer': 0})


# --- Plan y ficha de RR. HH. (HU-APP-43) ----------------------------------------------------------------------

def _choices(lista):
    return [{'valor': v, 'texto': t} for v, t in lista]


def _fila_plan(f):
    return {**_cap_corta(f['cap']), 'etapa': f['estado'], 'clase': f['clase'], 'convocados': f['convocados'],
            'asistentes': f['asistentes'], 'respondidos': f['respondidos'], 'promedio': _dec(f['promedio']),
            'eficaz': f['eficaz'], 'reprogramada': f['reprogramada'], 'borrable': f['borrable']}


def _datos_capacitacion(request):
    """JSON de la app → datos del `CapacitacionForm` (mismos nombres de campo que la web)."""
    d = request.data
    datos = {k: d.get(k) for k in ('tema', 'clasificacion', 'tipo', 'duracion_horas', 'fecha_programada',
                                   'capacitador', 'capacitador_externo', 'por_correo') if d.get(k) is not None}
    datos['convocados'] = [str(x) for x in (d.get('convocados') or [])]
    datos['del_lims'] = [str(x) for x in (d.get('del_lims') or [])]
    if d.get('todos'):
        datos['todos'] = 'on'
    return datos


class OpcionesView(APIView):
    """Listas para los formularios de RR. HH.: personal activo, personal del LIMS sin perfil, tipos y categorías."""

    @ESQUEMA
    def get(self, request):
        _exigir_ver_todo(request)
        return Response({
            'personas': [_persona(p) for p in PerfilCapacitacion.objects.filter(activo=True).select_related('trabajador')],
            'del_lims': [{'id': t.pk, 'nombre': t.nombre_completo, 'correo': correo_lims(t),
                          'cargo': t.rol.nombre if t.rol_id else ''} for t in personal_lims_sin_perfil()],
            'tipos': _choices(Capacitacion.TIPOS), 'clasificaciones': _choices(Capacitacion.CLASIFICACIONES),
            'categorias_reprogramacion': _choices(Reprogramacion.CATEGORIAS), 'etapas': web.ETAPAS,
            'meses': [{'valor': n, 'texto': t} for n, t in enumerate(web.MESES, 1)],
            'tipos_pregunta': _choices(Pregunta.TIPOS),
        })


class PlanView(APIView):
    """GET el plan (mismos filtros que la web: anio, mes, tipo, clase, capacitador, q, estado);
    POST programa una capacitación nueva (RR. HH.)."""

    @ESQUEMA
    def get(self, request):
        _exigir_ver_todo(request)
        hoy = reglas.hoy()
        g = request.query_params.copy()
        g.setdefault('vista', 'lista')
        filas, anio, mes, _ = web._filas_plan(g, hoy)
        return Response({
            'anio': anio, 'mes': mes, 'hoy': _fecha(hoy), 'filas': [_fila_plan(f) for f in filas],
            'reaperturas_pendientes': SolicitudReapertura.objects.filter(estado=SolicitudReapertura.PENDIENTE).count(),
            'capacitadores': [_persona(p) for p in PerfilCapacitacion.objects.filter(
                capacitaciones_a_cargo__isnull=False).distinct().select_related('trabajador')],
        })

    @ESQUEMA
    def post(self, request):
        _exigir_admin(request)
        origen = None
        if request.data.get('origen'):
            origen = get_object_or_404(Capacitacion, pk=request.data['origen'])
        return _guardar_capacitacion(request, None, origen)


def _guardar_capacitacion(request, cap, origen=None):
    form = CapacitacionForm(_datos_capacitacion(request), instance=cap)
    if not form.is_valid():
        return _errores(form)
    altas = []
    try:
        with transaction.atomic():
            if form.solo_datos:
                nueva = op.guardar_capacitacion(form.save(commit=False), None, actor=request.user, request=request)
            else:
                altas = [op.alta_persona(nombre=t.nombre_completo, correo=correo_lims(t), trabajador=t,
                                         actor=request.user, request=request)
                         for t in form.cleaned_data['del_lims']]
                nueva = op.guardar_capacitacion(form.save(commit=False), form.cleaned_data['convocados'] + altas,
                                                actor=request.user, request=request, origen=origen)
    except ValidationError as exc:
        return _errores(exc)
    texto = 'Datos de la capacitación actualizados.' if form.solo_datos else 'Capacitación guardada y personal avisado.'
    if altas:
        texto += f' Se agregó al personal de capacitaciones: {", ".join(p.nombre for p in altas)}.'
    return Response({'id': nueva.pk, 'detail': texto}, status=201 if cap is None else 200)


class CapacitacionView(APIView):
    """GET la ficha (seguimiento, evidencias, reprogramaciones, bitácora); PUT edita (RR. HH.)."""

    @extend_schema(tags=[TAG], responses=OpenApiTypes.OBJECT, operation_id='capacitaciones_ficha')
    def get(self, request, pk):
        _exigir_ver_todo(request)
        cap = get_object_or_404(Capacitacion.objects.select_related('capacitador__trabajador', 'origen'), pk=pk)
        hoy = reglas.hoy()
        examen = cap.examen_vigente()
        convs = list(cap.convocatorias.select_related('perfil__trabajador', 'recuperacion__responsable__trabajador')
                     .prefetch_related('resultados', 'reaperturas'))
        pedidas = {s.convocatoria_id: s.pk for s in SolicitudReapertura.objects.filter(
            convocatoria__capacitacion=cap, estado=SolicitudReapertura.PENDIENTE)}
        conteo = {k: 0 for k, _ in web.GRUPOS_SEGUIMIENTO}
        personas = []
        for conv in convs:
            info = op.situacion(conv, examen, hoy)
            grupos = web._grupos_persona(info, conv.pk in pedidas) if examen and op.fecha_base(conv) else []
            for g in grupos:
                conteo[g] += 1
            personas.append({**_situacion(info), 'persona': _persona(conv.perfil), 'grupos': grupos,
                             'reapertura_pendiente_id': pedidas.get(conv.pk),
                             'recuperacion': _recuperacion(getattr(conv, 'recuperacion', None))})
        etapa, promedio, respondidos, elegibles = op.estado_capacitacion(cap, hoy, convs)
        evidencias = list(cap.evidencias.all())
        borrador = cap.examenes.filter(estado=Examen.BORRADOR).order_by('-version').first()
        return Response({
            **_cap_corta(cap), 'etapa': etapa, 'clase_etapa': web.CLASE_ETAPA[etapa], 'promedio': _dec(promedio),
            'respondidos': respondidos, 'elegibles': elegibles,
            'completo': bool(elegibles) and respondidos == elegibles, 'umbral': _dec(cap.umbral),
            'peso_reaccion': cap.peso_reaccion, 'dias_ventana': cap.dias_ventana, 'meses_espera': cap.meses_espera,
            'origen': ({'id': cap.origen_id, 'tema': cap.origen.tema} if cap.origen_id else None),
            'repeticiones': [{'id': r.pk, 'tema': r.tema, 'fecha': _fecha(r.fecha)} for r in cap.repeticiones.all()],
            'examen': ({'version': examen.version, 'publicado_en': examen.publicado_en} if examen else None),
            'borrador': ({'version': borrador.version, 'entregado_en': borrador.entregado_en} if borrador else None),
            'personas': personas,
            'grupos': [{'clave': k, 'nombre': n, 'n': conteo[k]} for k, n in web.GRUPOS_SEGUIMIENTO],
            'fotos': [_evidencia(e) for e in evidencias if e.tipo == Evidencia.FOTO_SESION],
            'evidencias': [_evidencia(e) for e in evidencias if e.tipo != Evidencia.FOTO_SESION],
            'reprogramaciones': [{'fecha_anterior': _fecha(r.fecha_anterior), 'fecha_nueva': _fecha(r.fecha_nueva),
                                  'hora_anterior': _hora(r.hora_anterior), 'hora_nueva': _hora(r.hora_nueva),
                                  'categoria': r.get_categoria_display(), 'motivo': r.motivo, 'detalle': r.detalle,
                                  'actor': (r.actor.get_full_name() or r.actor.username) if r.actor else '',
                                  'momento': r.momento}
                                 for r in cap.reprogramaciones.select_related('actor')],
            'eventos': [_evento(e) for e in cap.eventos.select_related('actor')[:50]],
            'anulados': Resultado.objects.filter(convocatoria__capacitacion=cap, anulado=True).count(),
            'puede': {
                'editar': acceso.es_admin(request.user),
                'reprogramar': acceso.es_admin(request.user) and cap.estado == Capacitacion.PROGRAMADA,
                'cancelar': acceso.es_admin(request.user) and cap.estado == Capacitacion.PROGRAMADA,
                'eliminar': acceso.es_admin(request.user) and op.se_puede_eliminar(cap),
                'fotos': cap.estado == Capacitacion.EJECUTADA,
                'examen': acceso.es_admin(request.user) and cap.estado != Capacitacion.CANCELADA,
                'reabrir': acceso.es_admin(request.user) and conteo.get('vencida', 0) > 0,
            },
            'motivo_no_eliminable': op.motivo_no_eliminable(cap),
        })

    @ESQUEMA
    def put(self, request, pk):
        _exigir_admin(request)
        return _guardar_capacitacion(request, get_object_or_404(Capacitacion, pk=pk))


def _evento(e):
    actor = ''
    if e.actor_id:
        perfil = getattr(e.actor, 'trabajadorprofile', None)
        actor = (perfil.nombre_completo if perfil else '') or e.actor.get_full_name() or e.actor.username
    return {'id': e.pk, 'accion': e.accion, 'entidad': e.entidad, 'momento': e.momento, 'actor': actor,
            'cambios': e.cambios, 'capacitacion': ({'id': e.capacitacion_id, 'tema': e.capacitacion.tema}
                                                   if e.capacitacion_id else None)}


def _accion_admin(request, pk, funcion):
    _exigir_admin(request)
    cap = get_object_or_404(Capacitacion, pk=pk)
    try:
        texto = funcion(cap)
    except (ValidationError, op.Conflicto) as exc:
        return _errores(exc)
    return Response({'detail': texto})


class ReprogramarView(APIView):
    @ESQUEMA
    def post(self, request, pk):
        def hacer(cap):
            form = ReprogramarForm(request.data)
            if not form.is_valid():
                raise ValidationError([m for msgs in form.errors.values() for m in msgs])
            op.reprogramar(cap, actor=request.user, request=request, **form.cleaned_data)
            return 'Capacitación reprogramada y personal avisado.'
        return _accion_admin(request, pk, hacer)


class HoraView(APIView):
    @ESQUEMA
    def post(self, request, pk):
        def hacer(cap):
            form = HoraForm(request.data)
            if not form.is_valid():
                raise ValidationError('Indica una hora válida.')
            cap = op.definir_hora(cap, form.cleaned_data['hora_inicio'], actor=request.user, request=request)
            return f'Hora definida: {cap.horario}. Personal avisado.'
        return _accion_admin(request, pk, hacer)


class CancelarView(APIView):
    """Anula la capacitación (conserva evidencias y examen). Pide motivo."""

    @ESQUEMA
    def post(self, request, pk):
        def hacer(cap):
            form = CancelarForm(request.data)
            if not form.is_valid():
                raise ValidationError('Indica el motivo de la cancelación.')
            op.cancelar(cap, motivo=form.cleaned_data['motivo'], actor=request.user, request=request)
            return 'Capacitación cancelada.'
        return _accion_admin(request, pk, hacer)


class EliminarView(APIView):
    """Solo lo creado por error (regla estricta del Gerente 2026-12-23): `op.eliminar` decide."""

    @ESQUEMA
    def post(self, request, pk):
        def hacer(cap):
            tema = cap.tema
            op.eliminar(cap, motivo=request.data.get('motivo', ''), actor=request.user, request=request)
            return f'Capacitación «{tema}» eliminada.'
        return _accion_admin(request, pk, hacer)


class ReabrirView(APIView):
    @ESQUEMA
    def post(self, request, pk):
        def hacer(cap):
            n = op.reabrir_vencidas(cap, actor=request.user, request=request)
            return f'Plazo nuevo de {cap.dias_ventana} días desde hoy para {n} persona{"s" if n != 1 else ""}.'
        return _accion_admin(request, pk, hacer)


class ExamenAdminView(APIView):
    """Editor de RR. HH.: GET las 10 preguntas con clave; POST {accion: guardar|publicar, preguntas, confirmar}.
    409 `necesita_confirmacion` o `plazo_vencido` como la web."""

    @ESQUEMA
    def get(self, request, pk):
        _exigir_admin(request)
        cap = get_object_or_404(Capacitacion.objects.select_related('capacitador__trabajador'), pk=pk)
        vigente = cap.examen_vigente()
        borrador = cap.examenes.filter(estado=Examen.BORRADOR).order_by('-version').first()
        base = borrador or vigente
        return Response({
            'capacitacion': _cap_corta(cap), 'preguntas': _preguntas_editor(op.preguntas_de(base) if base else []),
            'vigente': ({'version': vigente.version, 'publicado_en': vigente.publicado_en} if vigente else None),
            'borrador': ({'version': borrador.version, 'entregado_en': borrador.entregado_en} if borrador else None),
            'respondido': bool(vigente and vigente.resultados.filter(anulado=False).exists()),
            'armado_por_capacitador': bool(borrador and cap.capacitador_id
                                           and borrador.creado_por_id == cap.capacitador.user.pk),
            'archivos_capacitador': [_evidencia(e) for e in cap.evidencias.filter(tipo=Evidencia.EXAMEN_CAPACITADOR)],
            'tipos': _choices(Pregunta.TIPOS), 'puede_publicar': cap.estado == Capacitacion.EJECUTADA,
        })

    @ESQUEMA
    def post(self, request, pk):
        _exigir_admin(request)
        cap = get_object_or_404(Capacitacion, pk=pk)
        publicar = request.data.get('accion') == 'publicar'
        try:
            op.guardar_examen(cap, _leer_preguntas(request.data), publicar=publicar,
                              confirmar=bool(request.data.get('confirmar')), actor=request.user, request=request)
        except op.PlazoVencido:
            return Response({'codigo': 'plazo_vencido', 'detail': (
                f'El plazo original ya venció. Si publicas, quienes no respondieron tendrán un nuevo plazo de '
                f'{cap.dias_ventana} días calendario desde hoy. Si no, el examen queda sin publicar.')}, status=409)
        except op.NecesitaConfirmacion:
            return Response({'codigo': 'necesita_confirmacion', 'detail': (
                'Este examen ya tiene respuestas. Si continúas, se archiva la versión actual, sus respuestas dejan de '
                'contar y el personal debe responder de nuevo.')}, status=409)
        except ValidationError as exc:
            return _errores(exc)
        return Response({'detail': 'Examen publicado.' if publicar else 'Borrador guardado.'})


class ResultadoView(APIView):
    """Detalle de una evaluación (reacción, respuestas, retroalimentación)."""

    @ESQUEMA
    def get(self, request, pk):
        _exigir_ver_todo(request)
        res = get_object_or_404(Resultado.objects.select_related('convocatoria__perfil__trabajador',
                                                                 'convocatoria__capacitacion', 'examen'), pk=pk)
        cap = res.convocatoria.capacitacion
        return Response({
            **_resultado(res), 'persona': _persona(res.convocatoria.perfil), 'capacitacion': _cap_corta(cap),
            'reaccion': [{'criterio': c[1], 'valor': v} for c, v in zip(reglas.CRITERIOS_REACCION, res.reaccion)],
            'implementacion': res.implementacion, 'peso_reaccion': cap.peso_reaccion,
            'peso_conocimiento': 100 - cap.peso_reaccion, 'umbral': _dec(cap.umbral),
            'respuestas': [{'pregunta': r.pregunta.texto, 'valor': r.valor, 'correcta': r.correcta}
                           for r in res.respuestas.select_related('pregunta')],
            'retroalimentado_en': res.retroalimentado_en,
            'puede_retroalimentar': acceso.es_admin(request.user) and not res.eficaz and not res.anulado,
        })


class RetroalimentacionView(APIView):
    @ESQUEMA
    def post(self, request, pk):
        _exigir_admin(request)
        res = get_object_or_404(Resultado, pk=pk)
        try:
            op.registrar_retroalimentacion(res, request.data.get('retroalimentacion'), actor=request.user,
                                           request=request)
        except ValidationError as exc:
            return _errores(exc)
        return Response({'detail': 'Retroalimentación guardada.'})


class ResolverReaperturaView(APIView):
    @ESQUEMA
    def post(self, request, pk):
        _exigir_admin(request)
        sol = get_object_or_404(SolicitudReapertura, pk=pk)
        try:
            op.resolver_reapertura(sol, request.data.get('accion') == 'aprobar', actor=request.user, request=request)
        except op.Conflicto as exc:
            return _errores(exc)
        return Response({'detail': 'Solicitud resuelta y persona avisada.'})


class AmpliarView(APIView):
    @ESQUEMA
    def post(self, request, pk):
        _exigir_admin(request)
        conv = get_object_or_404(Convocatoria.objects.select_related('perfil__trabajador'), pk=pk)
        form = AmpliarForm(request.data)
        if not form.is_valid():
            return Response({'detail': 'Indica la fecha de la nueva apertura.'}, status=400)
        try:
            op.ampliar_plazo(conv, form.cleaned_data['desde'], actor=request.user, request=request)
        except ValidationError as exc:
            return _errores(exc)
        return Response({'detail': f'Plazo ampliado para {conv.perfil.nombre}.'})


# --- Personal, historial, indicadores, inasistencias y configuración (HU-APP-45) ------------------------------

class PersonalView(APIView):
    """GET ?estado=activos|bajas|todos&q=; POST alta (trabajador del LIMS o nombre + correo)."""

    @ESQUEMA
    def get(self, request):
        _exigir_admin(request)
        filtro = request.query_params.get('estado', 'activos')
        qs = PerfilCapacitacion.objects.select_related('trabajador__user', 'trabajador__rol')
        if filtro == 'activos':
            qs = qs.filter(activo=True)
        elif filtro == 'bajas':
            qs = qs.filter(activo=False)
        q = request.query_params.get('q')
        if q:
            qs = qs.filter(Q(trabajador__nombre_completo__icontains=q) | Q(correo_acceso__icontains=q)
                           | Q(cargo__icontains=q) | Q(area__icontains=q))
        return Response({'personas': [{**_persona(p), 'usa_lims': p.user.has_usable_password(),
                                       'fecha_baja': _fecha(p.fecha_baja), 'yo': p.pk == request.perfil.pk}
                                      for p in qs],
                         'del_lims': [{'id': t.pk, 'nombre': t.nombre_completo, 'correo': correo_lims(t)}
                                      for t in personal_lims_sin_perfil()]})

    @ESQUEMA
    def post(self, request):
        _exigir_admin(request)
        form = PersonaForm(request.data)
        if not form.is_valid():
            return _errores(form)
        d = form.cleaned_data
        t = d.get('trabajador')
        try:
            p = op.alta_persona(nombre=(t.nombre_completo if t else d['nombre'].strip()), correo=d['correo'],
                                cargo=d['cargo'], area=d['area'], trabajador=t, actor=request.user, request=request)
        except ValidationError as exc:
            return _errores(exc)
        return Response({'persona': _persona(p), 'detail': 'Personal guardado.'}, status=201)


class PersonaView(APIView):
    """PUT edita correo, cargo y área; POST {activo: bool} da de baja o reactiva."""

    @ESQUEMA
    def put(self, request, pk):
        _exigir_admin(request)
        perfil = get_object_or_404(PerfilCapacitacion, pk=pk)
        form = PersonaForm(request.data, editar=True)
        if not form.is_valid():
            return _errores(form)
        d = form.cleaned_data
        try:
            op.editar_persona(perfil, correo=d['correo'], cargo=d['cargo'], area=d['area'], actor=request.user,
                              request=request)
        except ValidationError as exc:
            return _errores(exc)
        return Response({'detail': 'Personal guardado.'})

    @extend_schema(tags=[TAG], request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT,
                   operation_id='capacitaciones_persona_estado')
    def post(self, request, pk):
        _exigir_admin(request)
        perfil = get_object_or_404(PerfilCapacitacion, pk=pk)
        if perfil.pk == request.perfil.pk:
            return Response({'detail': 'No puedes darte de baja a ti mismo.'}, status=400)
        op.cambiar_estado_persona(perfil, bool(request.data.get('activo')), actor=request.user, request=request)
        return Response({'detail': 'Estado actualizado.'})


class HistorialView(APIView):
    @ESQUEMA
    def get(self, request):
        _exigir_ver_todo(request)
        qs = EventoCapacitacion.objects.select_related('actor__trabajadorprofile', 'capacitacion')
        q = request.query_params.get('q')
        if q:
            qs = qs.filter(Q(accion__icontains=q) | Q(capacitacion__tema__icontains=q)
                           | Q(actor__first_name__icontains=q) | Q(actor__username__icontains=q))
        total = qs.count()
        desde = max(int(request.query_params.get('desde') or 0), 0)
        return Response({'total': total, 'eventos': [_evento(e) for e in qs[desde:desde + 50]]})


class IndicadoresView(APIView):
    """Los mismos números de la pantalla Indicadores (`views.datos_indicadores`)."""

    @ESQUEMA
    def get(self, request):
        _exigir_ver_todo(request)
        d = web.datos_indicadores(request.query_params)
        return Response({
            'anios': d['anios'], 'anio': d['anio'], 'mes': d['mes'], 'tipo': d['tipo'], 'nombre_mes': d['nombre_mes'],
            'anillos': [{'titulo': a['titulo'], 'n': a['n'], 'd': a['d'], 'pct': a['pct'], 'color': a['color']}
                        for a in d['anillos']],
            'barras': [{'nombre': b['nombre'], 'programadas': b['prog'], 'ejecutadas': b['ejec']} for b in d['barras']],
            'por_mes': d['por_mes'], 'asistencia': d['asistencia'],
            'por_capacitacion': [{'clave': k, 'nombre': n, 'n': c} for k, n, c, _ in d['por_capacitacion']],
            'por_participante': [{'clave': k, 'nombre': n, 'n': c} for k, n, c, _ in d['por_participante']],
            'metricas': [{'clave': k, 'nombre': n, 'n': c} for k, n, c in d['metricas']], 'metrica': d['metrica'],
            'nombre_metrica': d['nombre_metrica'],
            'casos': [{'capacitacion': _cap_corta(cap), 'detalle': detalle} for cap, detalle in d['casos']],
            'motivos': [{'nombre': m['nombre'], 'n': m['n'], 'pct': m['pct'],
                         'items': [{'capacitacion_id': r.capacitacion_id, 'tema': r.capacitacion.tema,
                                    'fecha_anterior': _fecha(r.fecha_anterior), 'fecha_nueva': _fecha(r.fecha_nueva),
                                    'motivo': r.motivo} for r in m['items']]} for m in d['motivos']],
            'n_posterg': d['n_posterg'], 'n_afectadas': d['n_afectadas'],
            'tipos': _choices(Capacitacion.CLASIFICACIONES),
        })


class InasistenciasView(APIView):
    @ESQUEMA
    def get(self, request):
        _exigir_admin(request)
        filas = web._inasistencias(request, reglas.hoy(), g=request.query_params)
        rec = sum(1 for f in filas if f['estado'] == 'Recuperada')
        exo = sum(1 for f in filas if f['estado'] == 'Exonerada')
        return Response({
            'filas': [{'convocatoria_id': f['conv'].pk, 'persona': _persona(f['conv'].perfil),
                       'capacitacion': _cap_corta(f['conv'].capacitacion), 'estado': f['estado'],
                       'justificacion': f['justificacion'], 'detalle': f['detalle'],
                       'recuperacion': _recuperacion(f['rec'])} for f in filas],
            'recuperadas': rec, 'exoneradas': exo, 'por_recuperar': len(filas) - rec - exo,
            'estados': web.ESTADOS_INASISTENCIA + [j for _, j in Recuperacion.JUSTIFICACIONES if j != 'Sin justificar']
            + ['Por justificar'],
        })


class ConfiguracionView(APIView):
    @ESQUEMA
    def get(self, request):
        _exigir_admin(request)
        cfg = ConfiguracionCapacitacion.actual()
        return Response(self._datos(cfg))

    def _datos(self, cfg):
        return {'peso_reaccion': cfg.peso_reaccion, 'peso_conocimiento': 100 - cfg.peso_reaccion,
                'umbral': _dec(cfg.umbral), 'meses_espera': cfg.meses_espera, 'dias_ventana': cfg.dias_ventana,
                'dias_recordatorio': cfg.dias_recordatorio,
                'recordatorios': _choices(ConfiguracionForm.RECORDATORIOS), 'actualizado': cfg.actualizado}

    @ESQUEMA
    def put(self, request):
        _exigir_admin(request)
        from capacitaciones import auditoria
        cfg = ConfiguracionCapacitacion.actual()
        form = ConfiguracionForm(request.data, instance=cfg)
        if not form.is_valid():
            return _errores(form)
        anterior = {k: str(getattr(ConfiguracionCapacitacion.actual(), k)) for k in form.fields}
        cfg = form.save(commit=False)
        cfg.actualizado_por = request.user
        cfg.save()
        auditoria.registrar(request.user, 'Configuración de evaluaciones', 'configuracion', cfg.pk, request=request,
                            cambios={k: [anterior[k], str(getattr(cfg, k))] for k in form.fields
                                     if anterior[k] != str(getattr(cfg, k))})
        return Response({**self._datos(cfg), 'detail': 'Configuración guardada. Se aplica a los exámenes que se '
                                                       'publiquen por primera vez.'})


class ExpedientesLoteView(APIView):
    """Expedientes ZIP de lo filtrado en el plan: Celery los arma y llega un aviso con el enlace (como la web)."""

    @ESQUEMA
    def post(self, request):
        _exigir_admin(request)
        from capacitaciones.tasks import armar_expedientes
        datos = {k: str(v) for k, v in request.data.items() if v not in (None, '')}
        datos.setdefault('vista', 'lista')
        filas, anio, mes, _ = web._filas_plan(datos, reglas.hoy())
        ids = [f['cap'].pk for f in filas if f['cap'].estado != Capacitacion.PROGRAMADA]
        if not ids:
            return Response({'detail': 'No hay capacitaciones ejecutadas con esos filtros.'}, status=400)
        rango = f'{anio}' + (f'-{mes:02d}' if mes else '')
        perfil_pk = request.perfil.pk
        transaction.on_commit(lambda: armar_expedientes.delay(ids, perfil_pk, rango))
        return Response({'detail': f'Preparando {len(ids)} expedientes. Te llegará un aviso con el enlace de descarga.'},
                        status=202)


# Descargas que se abren en el navegador del celular. Lista blanca de pantallas de la web; los permisos los vuelve a
# revisar la vista de la web al abrirla.
DESCARGAS = {'resultados_csv', 'resultados_xlsx', 'plan_csv', 'plan_xlsx', 'expediente', 'formato',
             'inasistencias_csv', 'inasistencias_xlsx', 'descargar_lote', 'evidencia', 'examen_previa'}


class EnlaceView(APIView):
    """POST {destino: "/plan/5/expediente.zip"} → enlace firmado de un solo uso (60 s) que abre esa descarga en el
    navegador con la sesión de capacitaciones (mismo mecanismo que el icono del LIMS)."""

    @ESQUEMA
    def post(self, request):
        _perfil(request)
        from capacitaciones.enlaces import crear_enlace, url_capacitaciones
        destino = str(request.data.get('destino') or '')
        try:
            nombre = resolve(destino.split('?')[0], urlconf=URLCONF).url_name
        except Resolver404:
            nombre = None
        if nombre not in DESCARGAS or not destino.startswith('/') or destino.startswith('//'):
            return Response({'detail': 'Descarga no permitida.'}, status=400)
        token = crear_enlace(request.user, destino)
        return Response({'url': url_capacitaciones(request, reverse('entrar', urlconf=URLCONF), t=token),
                         'segundos': 60})
