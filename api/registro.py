"""Registro de la probeta en la app (Entrega B, HU-APP-33 a 38).

[Decisión Gerente 2026-12-10] La app hace EXACTAMENTE lo de escritorio. Para no copiar ninguna regla, cada
escritura pasa por las mismas funciones de `proyectos/views_compresion.py` con el mismo formulario (mismos
nombres de campo que `compresion_registro.html`):

- guardar / autoguardar / terminar → `_registrar` (FOR-009 completo con `_aplicar_todo`, cálculos de
  `calculos_compresion.py` en el servidor, sesión abierta y fecha de la sesión al terminar, `_cerrar_linea`,
  trazabilidad en `CambioResultado`);
- fotos → `subir_foto_compresion` (recorte fijo por tipo con `procesar_foto`) y `foto_compresion`;
- sesión de ensayo → `abrir_sesion_ensayo` (mismo `AbrirSesionForm`: equipos con calibración vigente,
  comprobación funcional, T/HR corregidas) y `cerrar_sesion_ensayo`.

La app manda `application/x-www-form-urlencoded` o `multipart/form-data` y esta capa solo pone el usuario del
token en la petición de Django y convierte los mensajes de la pantalla en JSON. Video, revisión con marcas,
aprobación y editor del informe siguen en PC.
"""
import json

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from proyectos import formularios_ensayo, views_compresion as vc
from proyectos.calculos_compresion import DatosInsuficientes, verificar_diametro
from proyectos.forms_compresion import AbrirSesionForm
from proyectos.models import Equipo, FotoEnsayo, PlantillaFormulario, ResultadoEnsayo, SesionEnsayo
from proyectos.unidades import KN_POR_UNIDAD
from trabajadores.permissions import trabajador_tiene_permiso, ve_todos_los_ensayos

from .serializers import ErrorSerializer

TAG = 'LIMS · Registro de la probeta'
ERROR_400 = OpenApiResponse(ErrorSerializer, description='Pedido no válido; el mensaje se muestra tal cual.')
PERMISO_REGISTRAR = vc.PERMISO_REGISTRAR


def _exigir(user, codigo, texto):
    if not trabajador_tiene_permiso(user, codigo):
        raise PermissionDenied(texto)


def _django(request):
    """La petición de Django con el usuario del token: así las vistas de escritorio la atienden igual."""
    dj = request._request
    dj.user = request.user
    return dj


def _mensajes(dj):
    """(errores, avisos) que la vista de escritorio dejó para mostrar."""
    lista = list(messages.get_messages(dj))
    errores = [str(m.message) for m in lista if m.level >= messages.ERROR]
    avisos = [str(m.message) for m in lista if m.level < messages.ERROR]
    return errores, avisos


def _iso(v):
    return v.isoformat() if v else None


def _dec(v):
    return None if v is None else str(v)


def _resultado_calculado(ensayo):
    if ensayo is None or not ensayo.es_compresion:
        return None, None
    try:
        r = ensayo.calcular()
    except DatosInsuficientes as exc:
        return None, str(exc)
    return {
        'diametro_prom': _dec(r.diametro_prom), 'longitud_prom': _dec(r.longitud_prom), 'area': _dec(r.area),
        'relacion_ld': _dec(r.relacion_ld), 'factor': _dec(r.factor), 'resistencia_mpa': _dec(r.resistencia_mpa),
        'resistencia_kgcm2': _dec(r.resistencia_kgcm2), 'porcentaje': _dec(r.porcentaje), 'densidad': _dec(r.densidad),
    }, None


def _sesion_json(s):
    if s is None:
        return None
    return {
        'id': s.pk, 'fecha': _iso(s.fecha), 'resumen': vc._resumen_sesion(s), 'datos': vc._datos_sesion(s),
        'terminadas': s.ensayos.count(),
    }


def estado_registro(user, detalle):
    """Lo que dibuja `compresion_registro.html`, en JSON (lista blanca)."""
    ensayo = vc._ensayo_de(detalle)
    ejecutor = vc._ejecutor(user, detalle)
    propio = vc._perfil(user)
    a_nombre_de = ejecutor if ejecutor is not None and ejecutor != propio else None
    plantilla = ensayo.plantilla if ensayo else ResultadoEnsayo.plantilla_para(detalle)
    es_compresion = plantilla == ResultadoEnsayo.PLANTILLA_COMPRESION
    fotos = {f.tipo: f for f in ensayo.fotos.all()} if ensayo else {}
    slots = []
    for codigo, etiqueta in FotoEnsayo.tipos_de(plantilla):
        ancho, alto = FotoEnsayo.PROPORCIONES[codigo]
        foto = fotos.get(codigo)
        slots.append({
            'tipo': codigo, 'etiqueta': etiqueta, 'ancho': ancho, 'alto': alto,
            'foto_id': foto.pk if foto else None,
            'version': int(foto.subido_en.timestamp()) if foto and foto.subido_en else None,
        })
    slots.sort(key=lambda s: FotoEnsayo.ORDEN_TOMA.index(s['tipo']))
    esquema = (ensayo.esquema if ensayo is not None else None) or {}
    if ensayo is None and not es_compresion:
        formulario = PlantillaFormulario.para_detalle(detalle)
        esquema = formulario.como_esquema() if formulario else {}
    datos = (ensayo.datos if ensayo is not None else None) or {}
    muestra = detalle.muestra
    resultado, error_calculo = _resultado_calculado(ensayo)
    diametro = verificar_diametro(ensayo.d1, ensayo.d2) if ensayo else None
    sesion = SesionEnsayo.abierta_de(ejecutor)
    terminado = bool(ensayo and ensayo.terminado)
    return {
        'id': detalle.pk,
        'codigo': muestra.codigo_laboratorio,
        'solicitud': detalle.solicitud.codigo_solicitud,
        'ensayo_nombre': detalle.descripcion_ensayo, 'norma': detalle.norma,
        'tecnico': detalle.tecnico_asignado.nombre_completo if detalle.tecnico_asignado_id else '',
        'a_nombre_de': a_nombre_de.nombre_completo if a_nombre_de else None,
        'a_nombre_de_id': a_nombre_de.pk if a_nombre_de else None,
        'codigo_cliente_oficial': detalle.solicitud.cotizacion.cliente.codigo_confidencial or '',
        'plantilla': plantilla, 'es_compresion': es_compresion,
        'estado': ensayo.estado if ensayo else None,
        'terminado': terminado, 'solo_lectura': terminado,
        'observacion_revision': (ensayo.observacion_revision if ensayo else '') or '',
        'marcas_revision': (ensayo.marcas_revision or {}) if ensayo else {},
        'fecha_minima': _iso(vc._fecha_minima(detalle)), 'hoy': _iso(timezone.localdate()),
        'hoja': {
            'recepcion': f"{muestra.recepcion.fecha_recepcion:%d/%m/%Y}" if muestra.recepcion_id else '',
            'testigo': muestra.nro_item,
        },
        # Datos que da el cliente (DatosClienteProbetaForm, prefijo «muestra-»).
        'muestra': {
            'codigo_cliente': muestra.codigo_cliente or '', 'elemento_estructural': muestra.elemento_estructural or '',
            'fc_diseno': _dec(muestra.fc_diseno), 'fecha_fabricacion': _iso(muestra.fecha_fabricacion),
            'hora_moldeo': muestra.hora_moldeo.strftime('%H:%M') if muestra.hora_moldeo else None,
            'edad_ensayo_dias': muestra.edad_ensayo_dias,
            'ubicacion_proyecto': (muestra.recepcion.ubicacion_proyecto or '') if muestra.recepcion_id else '',
        },
        'valores': {
            'fecha_ensayo': _iso(ensayo.fecha_ensayo) if ensayo else None,
            'hora_ensayo': ensayo.hora_ensayo.strftime('%H:%M') if ensayo and ensayo.hora_ensayo else None,
            **{c: (_dec(getattr(ensayo, c)) if ensayo else None) for c in ResultadoEnsayo.CAMPOS_MEDIDOS},
            'carga_unidad': (ensayo.carga_unidad if ensayo else '') or 'kN',
            'carga_original': _dec(ensayo.carga_original) if ensayo else None,
            'tipo_fractura': ensayo.tipo_fractura if ensayo else None,
            'tipos_defecto': ensayo.lista_defectos if ensayo else [],
            'defectos': (ensayo.defectos if ensayo else '') or '',
            'verif_perpendicularidad': ensayo.verif_perpendicularidad if ensayo else None,
            'verif_planitud': ensayo.verif_planitud if ensayo else None,
            'video_grabado': bool(ensayo and ensayo.video_grabado),
            'observaciones': (ensayo.observaciones if ensayo else '') or '',
            'resumen': (ensayo.resumen if ensayo else '') or '',
        },
        'campos_formulario': [
            {**c, 'valor': datos.get(c['clave'], ''), 'mostrar': formularios_ensayo.mostrar(c, datos.get(c['clave']))}
            for c in esquema.get('campos', [])
        ],
        'instrucciones_formulario': esquema.get('instrucciones', ''),
        'resultado': resultado, 'error_calculo': error_calculo,
        'verificacion_diametro': {'diferencia': _dec(diametro[0]), 'cumple': diametro[1]} if diametro else None,
        'aviso_edad': (ensayo.aviso_tolerancia_edad if ensayo else '') or '',
        'faltan': ensayo.faltantes_para_terminar() if ensayo and not terminado else None,
        'fotos': slots,
        'sesion': _sesion_json(sesion),
        'sesion_ensayo': _sesion_json(ensayo.sesion) if ensayo and ensayo.sesion_id else None,
        'opciones': {
            'unidades_carga': list(KN_POR_UNIDAD), 'fracturas': list(range(1, 7)),
            'tipos_defecto': [{'clave': c, 'etiqueta': e} for c, e in ResultadoEnsayo.TIPOS_DEFECTO],
            'fc_unidades': [{'clave': 'kgcm2', 'etiqueta': 'kg/cm²'}, {'clave': 'mpa', 'etiqueta': 'MPa'}],
        },
        'cambios': [{
            'etiqueta': c.etiqueta, 'anterior': c.anterior, 'nuevo': c.nuevo,
            'usuario': (c.usuario.get_full_name() or c.usuario.get_username()) if c.usuario_id else '',
            'fecha': timezone.localtime(c.registrado_en).isoformat() if c.registrado_en else None,
        } for c in (ensayo.cambios.select_related('usuario') if ensayo else [])],
    }


class RegistroView(APIView):
    parser_classes = [FormParser, MultiPartParser]

    @extend_schema(
        tags=[TAG], operation_id='lims_registro', summary='Registro de una probeta / ensayo (HU-APP-33)',
        description='Lo que muestra `/proyectos/resultados/<id>/` en escritorio: datos del cliente, FOR-009, cálculos del '
                    'servidor, verificación del diámetro, faltantes para terminar, las 6 fotos, la sesión y la trazabilidad. '
                    'El técnico solo ve sus líneas (404).',
        responses={200: OpenApiResponse(description='Estado del registro.')},
    )
    def get(self, request, pk):
        _exigir(request.user, PERMISO_REGISTRAR, 'No tienes permiso para registrar ensayos.')
        detalle = vc._detalle_o_404(request.user, pk)
        return Response(estado_registro(request.user, detalle))

    @extend_schema(
        tags=[TAG], operation_id='lims_registro_guardar', summary='Guardar, autoguardar o terminar (HU-APP-34/36)',
        description='Formulario con los mismos nombres de escritorio (`fecha_ensayo`, `masa_g`, `d1`…`carga_kn`, '
                    '`carga_unidad`, `carga_original`, `tipo_fractura`, `tipos_defecto`, `defectos`, `verif_*`, '
                    '`video_grabado`, `observaciones`, `muestra-*`, `ubicacion_proyecto`, `dato_<clave>`, `resumen`) y '
                    '`accion`: autoguardar (tolerante: salta lo inválido y lo avisa en `omitidos`), guardar o terminar. '
                    'Lo atiende `views_compresion._registrar`, la misma función de la pantalla.',
        request={'application/x-www-form-urlencoded': {'type': 'object'}},
        responses={200: OpenApiResponse(description='Resultado y el registro actualizado.'), 400: ERROR_400},
    )
    def post(self, request, pk):
        _exigir(request.user, PERMISO_REGISTRAR, 'No tienes permiso para registrar ensayos.')
        dj = _django(request)
        accion = dj.POST.get('accion', 'guardar')
        if accion == 'reabrir':
            return Response({'detail': 'Reabrir un ensayo terminado se hace en escritorio.'}, status=400)
        respuesta = vc._registrar(dj, pk)
        detalle = vc._detalle_o_404(request.user, pk)
        if isinstance(respuesta, JsonResponse):  # autoguardar
            cuerpo = json.loads(respuesta.content)
            if respuesta.status_code != 200:
                return Response({'detail': cuerpo.get('error', 'No se pudo guardar.')}, status=respuesta.status_code)
            return Response({**cuerpo, 'registro': estado_registro(request.user, detalle)})
        errores, avisos = _mensajes(dj)
        if errores:
            return Response({'detail': ' '.join(errores), 'errores': errores,
                             'registro': estado_registro(request.user, detalle)}, status=400)
        estado = estado_registro(request.user, detalle)
        return Response({'ok': True, 'mensaje': ' '.join(avisos), 'terminado': estado['terminado'], 'registro': estado})


class FotoRegistroView(APIView):
    parser_classes = [MultiPartParser]

    @extend_schema(
        tags=[TAG], operation_id='lims_registro_foto', summary='Subir una de las 6 fotos (HU-APP-35)',
        description='Multipart con `foto` (JPEG/PNG). El servidor la recorta a la proporción fija del tipo y la achica, '
                    'como escritorio (`subir_foto_compresion`); si ya había una, la reemplaza y queda en la trazabilidad.',
        request={'multipart/form-data': {'type': 'object', 'properties': {'foto': {'type': 'string', 'format': 'binary'}}}},
        responses={200: OpenApiResponse(description='`faltan` para terminar y el registro.'), 400: ERROR_400},
    )
    def post(self, request, pk, tipo):
        _exigir(request.user, PERMISO_REGISTRAR, 'No tienes permiso para registrar ensayos.')
        respuesta = vc.subir_foto_compresion(_django(request), pk, tipo)
        cuerpo = json.loads(respuesta.content)
        if respuesta.status_code != 200:
            return Response({'detail': cuerpo.get('error', 'No se pudo subir la foto.')}, status=respuesta.status_code)
        detalle = vc._detalle_o_404(request.user, pk)
        return Response({'ok': True, 'faltan': cuerpo.get('faltan', []), 'registro': estado_registro(request.user, detalle)})


class FotoView(APIView):
    @extend_schema(tags=[TAG], operation_id='lims_foto', summary='La imagen de una foto del ensayo',
                   description='La misma regla de `foto_compresion`: quien revisa ve todas; el técnico, las de sus líneas.',
                   responses={(200, 'image/jpeg'): OpenApiResponse(description='JPEG.')})
    def get(self, request, pk):
        return vc.foto_compresion(_django(request), pk)


class SesionView(APIView):
    parser_classes = [FormParser]

    @extend_schema(
        tags=[TAG], operation_id='lims_sesion', summary='Sesión de ensayo: la abierta o lo necesario para abrirla (HU-APP-37)',
        description='`tecnico` (solo quien ve todos los ensayos) abre a nombre del técnico asignado, como escritorio. '
                    'Trae los equipos con calibración vigente por campo, la comprobación funcional y los tipos sin equipo.',
        parameters=[OpenApiParameter('tecnico', int)],
        responses={200: OpenApiResponse(description='Sesión.')},
    )
    def get(self, request):
        _exigir(request.user, PERMISO_REGISTRAR, 'No tienes permiso para registrar ensayos.')
        dj = _django(request)
        perfil = vc._perfil_elegido(dj, request.query_params.get('tecnico'))
        if perfil is None:
            return Response({'detail': 'Tu usuario no tiene ficha de trabajador; pide que la creen para abrir sesiones.'},
                            status=400)
        abierta = SesionEnsayo.abierta_de(perfil)
        form = AbrirSesionForm(initial={'fecha': timezone.localdate()})
        etiquetas = dict(Equipo.TIPOS)
        return Response({
            'tecnico': perfil.nombre_completo, 'propia': perfil == vc._perfil(request.user),
            'sesion': _sesion_json(abierta),
            'hoy': _iso(timezone.localdate()),
            'equipos': [{
                'campo': campo, 'tipo': tipo, 'etiqueta': etiquetas[tipo],
                'opciones': [{'id': e.pk, 'texto': str(e)} for e in form.fields[campo].queryset],
                'inicial': form.initial.get(campo),
            } for campo, tipo in SesionEnsayo.EQUIPOS + SesionEnsayo.ACCESORIOS],
            'comprobacion': [{'campo': 'comp_' + clave, 'equipo': equipo, 'pregunta': pregunta}
                             for clave, equipo, pregunta, _ in SesionEnsayo.COMPROBACION],
            'faltan_tipos': [etiquetas[tipo] for campo, tipo in SesionEnsayo.EQUIPOS + SesionEnsayo.ACCESORIOS
                             if not form.fields[campo].queryset.exists()],
            've_todos': ve_todos_los_ensayos(request.user),
        })


class AbrirSesionView(APIView):
    parser_classes = [FormParser]

    @extend_schema(
        tags=[TAG], operation_id='lims_sesion_abrir', summary='Abrir la sesión de ensayo (HU-APP-37)',
        description='Mismo formulario que escritorio (`AbrirSesionForm`): fecha (no futura), temperatura_inicial, '
                    'humedad_inicial, los 8 equipos/accesorios, neopreno_usos y comp_<clave> = 1/0. Si un equipo no '
                    'pasa la comprobación o su calibración venció, no se abre. `?tecnico=` abre a nombre del técnico.',
        parameters=[OpenApiParameter('tecnico', int)],
        request={'application/x-www-form-urlencoded': {'type': 'object'}},
        responses={200: OpenApiResponse(description='La sesión abierta.'), 400: ERROR_400},
    )
    def post(self, request):
        _exigir(request.user, PERMISO_REGISTRAR, 'No tienes permiso para registrar ensayos.')
        dj = _django(request)
        dj.META['HTTP_X_REQUESTED_WITH'] = 'XMLHttpRequest'
        dj.__dict__.pop('headers', None)  # `request.headers` se arma una vez desde META: se rehace con el aviso AJAX
        respuesta = vc.abrir_sesion_ensayo(dj)
        if not isinstance(respuesta, JsonResponse):
            errores, _ = _mensajes(dj)
            return Response({'detail': ' '.join(errores) or 'No se pudo abrir la sesión.'}, status=400)
        cuerpo = json.loads(respuesta.content)
        if respuesta.status_code != 200:
            errores = cuerpo.get('errores') or []
            return Response({'detail': ' '.join(errores) or 'No se pudo abrir la sesión.', 'errores': errores,
                             'campos': cuerpo.get('campos', [])}, status=respuesta.status_code)
        return Response({'ok': True, 'resumen': cuerpo.get('resumen'), 'datos': cuerpo.get('datos')})


class CerrarSesionView(APIView):
    parser_classes = [FormParser]

    @extend_schema(
        tags=[TAG], operation_id='lims_sesion_cerrar', summary='Cerrar la sesión de ensayo (HU-APP-37)',
        description='Condiciones finales `temperatura_final` y `humedad_final` (`CerrarSesionForm`); `tecnico` para cerrar '
                    'la del técnico a cuyo nombre se registró.',
        request={'application/x-www-form-urlencoded': {'type': 'object'}},
        responses={200: OpenApiResponse(description='Mensaje.'), 400: ERROR_400},
    )
    def post(self, request):
        _exigir(request.user, PERMISO_REGISTRAR, 'No tienes permiso para registrar ensayos.')
        dj = _django(request)
        vc.cerrar_sesion_ensayo(dj)
        errores, avisos = _mensajes(dj)
        if errores:
            return Response({'detail': ' '.join(errores)}, status=400)
        return Response({'ok': True, 'mensaje': ' '.join(avisos)})


class ResultadosSolicitudView(APIView):
    """«Resultados de la solicitud» de escritorio (`/proyectos/resultados/solicitud/<id>/`) en JSON."""

    @extend_schema(
        tags=[TAG], operation_id='lims_solicitud_resultados', summary='Resultados de la solicitud (pasos, líneas, sesión)',
        description='Lo mismo que la pantalla de escritorio (`views_compresion.datos_resultados_solicitud`): los 4 pasos, '
                    'avance, cada línea con su estado y fotos (abre su registro en `lims/resultados/<id>/`), las sesiones '
                    'de ensayo de los técnicos y los datos del cliente que faltan. 403 si no tienes líneas en ella.',
        responses={200: OpenApiResponse(description='Pasos, líneas y sesiones.')},
    )
    def get(self, request, pk):
        _exigir(request.user, 'ensayos.ver', 'No tienes permiso para ver ensayos.')
        solicitud = vc.get_object_or_404(vc.SolicitudEnsayo.objects.select_related('cotizacion__cliente'), pk=pk)
        d = vc.datos_resultados_solicitud(request.user, solicitud)
        if d is None:
            raise PermissionDenied('No tienes asignado ningún ensayo de esta solicitud.')
        propio = vc._perfil(request.user)
        lineas = []
        for x in d['detalles']:
            e = x.ensayo
            m = x.muestra
            lineas.append({
                'id': x.pk,
                'codigo': m.codigo_laboratorio if m else '',
                'tipo_muestra': m.tipo_muestra.nombre if m and m.tipo_muestra_id else '',
                'descripcion': (m.descripcion or '') if m else '',
                'ensayo': x.descripcion_ensayo, 'norma': x.norma or '',
                'tecnico': x.tecnico_asignado.nombre_completo if x.tecnico_asignado_id else '',
                'a_nombre': x.a_nombre,
                'plantilla': x.plantilla,
                'fotos': x.n_fotos, 'fotos_total': x.total_fotos,
                'estado': x.estado_texto, 'color': x.estado_color,
                'grupo': x.grupo, 'grupo_texto': x.grupo_texto,
                'empezado': e is not None, 'terminado': bool(e and e.terminado),
            })
        return Response({
            'id': solicitud.pk, 'codigo': solicitud.codigo_solicitud, 'estado': solicitud.estado,
            'cliente': solicitud.cotizacion.cliente.razon_social if solicitud.cotizacion_id else '',
            'cotizacion': solicitud.cotizacion.numero_oferta if solicitud.cotizacion_id else '',
            'pasos': [{'n': p['n'], 'titulo': p['titulo'], 'detalle': p['detalle'], 'hecho': bool(p['hecho']),
                       'actual': p['actual']} for p in d['pasos']],
            'paso_actual': d['paso_actual'],
            'terminadas': d['terminadas'], 'aprobadas': d['aprobadas'], 'total': d['total'], 'porcentaje': d['porcentaje'],
            'ocultas': d['ocultas'],
            'puede_registrar': d['puede_registrar'], 'puede_iniciar': d['puede_iniciar'],
            'hay_compresion_pendiente': d['hay_compresion_pendiente'],
            'faltan_datos_cliente': d['faltan_datos_cliente'],
            'resumen_grupos': d['resumen_grupos'],
            'sesiones': [{
                'tecnico_id': s['tecnico'].pk, 'tecnico': s['tecnico'].nombre_completo,
                'propia': s['tecnico'] == propio, 'sesion': _sesion_json(s['sesion']),
            } for s in d['sesiones']],
            'lineas': lineas,
        })
