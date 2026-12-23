"""Redactar, responder, reenviar, adjuntos, cotizaciones del LIMS y envío.

El envío real es el Paso 5: aquí el mensaje pasa a la Bandeja de salida y la
tarea Celery `enviar_mensaje` usa ServicioEnvioSimulado.
"""
import re
import uuid

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone, formats
from django.template.loader import render_to_string
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST

from servicios.models import Cotizacion
from trabajadores.permissions import trabajador_tiene_permiso

from .cuentas import GESTIONA, cuentas_de, exigir_cuenta, exigir_mensaje, permite, roles_de
from .enlaces import adjunto_de_token, url_adjunto
from .firma_bloque import envolver, para_vista, quitar_firma_vieja, separar
from .mensajeria import (
    agregar_adjunto, actualizar_tiene_adjuntos, carpeta, crear_mensaje, direcciones, nuevo_message_id,
    preparar_cuerpo,
)
from .busqueda import indexar
from .respuestas import (  # noqa: F401 (firma_por_defecto y _fmt se importan desde aquí)
    NoSePuedeDeshacer, _fmt, cita_html as _cita_html, copiar_adjuntos, cuentas_para_enviar, datos_respuesta,
    deshacer_envio, encolar_envio, firma_por_defecto, firmas_de, original_de, segundos_para_deshacer,
)
from .directorio import sugerir
from . import seguimiento
from .models import Adjunto, AccesoCuenta, CuentaCorreo, EventoMensaje, Firma, Mensaje, PlantillaRespuesta
from .sanitizar import reemplazar_cid, sanitizar_html
from .tasks import adjuntar_cotizacion, enviar_mensaje
from .middleware import CSP_CORREO
from .views_correo import _csp_cuerpo, contexto_bandeja_cuenta, correo_requerido

# Ventana flotante (HU-LIMS-60): solo estas respuestas se dejan mostrar dentro de
# un marco, y solo del mismo origen; el resto del correo sigue con 'none'.
CSP_FLOTANTE = CSP_CORREO.replace("frame-ancestors 'none'", "frame-ancestors 'self'")

MAX_BYTES = settings.CORREO_MAX_ADJUNTOS_BYTES


def _es_flotante(request):
    return (request.POST.get('flotante') or request.GET.get('flotante')) == '1'


def _enmarcable(respuesta):
    respuesta['Content-Security-Policy'] = CSP_FLOTANTE
    respuesta['X-Frame-Options'] = 'SAMEORIGIN'
    return respuesta


def _ir_al_borrador(request, b):
    url = reverse('borrador', args=[b.pk])
    return redirect(url + '?flotante=1' if _es_flotante(request) else url)


def _flotante_listo(request, accion, texto, cuenta, pk, deshacer=False):
    """Fin de una ventana flotante: la página avisa a la bandeja (redactar_flotante_listo.js).

    Con `deshacer`, el aviso de la bandeja trae «Deshacer» por `segundos_para_deshacer()` (HU-LIMS-62)."""
    return _enmarcable(render(request, 'correo/redactar_flotante_listo.html', {
        'accion': accion, 'texto': texto, 'pk': pk, 'volver': reverse('bandeja_cuenta', args=[cuenta.slug]),
        'deshacer_url': reverse('borrador_deshacer', args=[pk]) if deshacer else '',
        'segundos': segundos_para_deshacer(),
    }))


TEXTO_ENVIADO = 'Mensaje enviado.'
TEXTO_EN_SALIDA = 'Mensaje en la Bandeja de salida. Se enviará en unos segundos.'


def _texto_enviado():
    return TEXTO_ENVIADO if segundos_para_deshacer() else TEXTO_EN_SALIDA


PARTE = re.compile(r'(?:"[^"]*"|<[^>]*>|[^,;"<])+')


_original = original_de


# ------------------------------------------------------------- crear borrador

@correo_requerido
def redactar(request):
    """Crea el borrador (nuevo, respuesta, responder a todos o reenvío) y abre el editor."""
    g = request.GET
    original = None
    modo = 'nuevo'
    for clave in ('responder', 'responder_todos', 'reenviar'):
        if (g.get(clave) or '').isdigit():
            original = exigir_mensaje(request.user, int(g[clave]), GESTIONA)
            modo = clave
            break

    if original is not None:
        cuenta = original.cuenta
    else:
        disponibles = cuentas_para_enviar(request.user)
        cuenta = next((c for c in disponibles if c.slug == g.get('cuenta')), disponibles[0] if disponibles else None)
        if cuenta is None:
            raise PermissionDenied('No gestionas ninguna cuenta de correo.')
        cuenta = exigir_cuenta(request.user, cuenta.slug, GESTIONA)

    para, cc, asunto, in_reply_to, references, adjuntos = [], [], '', '', '', []
    if original is not None:
        datos = datos_respuesta(original, modo, cuenta)
        para, cc, asunto = datos['para'], datos['cc'], datos['asunto']
        in_reply_to, references, adjuntos = datos['in_reply_to'], datos['references'], datos['adjuntos']
    elif g.get('para'):
        para = direcciones(g['para'])

    firma = firma_por_defecto(request.user, cuenta, respuesta=modo != 'nuevo')
    cuerpo_inicial = '<p><br></p>'
    if original is not None and (g.get('plantilla') or '').isdigit():
        plantilla = PlantillaRespuesta.objects.filter(pk=int(g['plantilla']), activa=True).first()
        if plantilla is not None:
            cuerpo_inicial = seguimiento.plantilla_para(original.hilo, plantilla)['html'] + '<p><br></p>'
    with transaction.atomic():
        borrador = crear_mensaje(
            cuenta, 'borradores', de=cuenta.direccion, de_nombre=cuenta.nombre, para=para, cc=cc, asunto=asunto,
            html=cuerpo_inicial + firma, in_reply_to=in_reply_to, references=references, leido=True,
            estado=Mensaje.BORRADOR, creado_por=request.user, hilo=original.hilo if original else None,
            message_id=nuevo_message_id(cuenta),
        )
        copiar_adjuntos(borrador, adjuntos)
    return _ir_al_borrador(request, borrador)


def _exigir_borrador(user, pk):
    borrador = exigir_mensaje(user, pk, GESTIONA)
    if borrador.estado_envio != Mensaje.BORRADOR:
        raise Http404('Ese mensaje ya no es un borrador.')
    return borrador


def _adjuntos_json(borrador):
    lista = [
        {'id': a.pk, 'nombre': a.nombre, 'tamano': a.tamano, 'url': url_adjunto(a)}
        for a in borrador.adjuntos.filter(incrustado=False)
    ]
    total = borrador.adjuntos.aggregate(t=Sum('tamano'))['t'] or 0
    return {'adjuntos': lista, 'total': total, 'maximo': MAX_BYTES}


def _html_para_editor(borrador):
    """cid: -> enlaces firmados, para que el editor muestre las imágenes."""
    por_cid = {a.content_id: a for a in borrador.adjuntos.exclude(content_id='')}
    return reemplazar_cid(borrador.cuerpo_html, lambda cid: url_adjunto(por_cid[cid]) if cid in por_cid else None)


_URL_ADJ = re.compile(r'src="[^"]*/a/([^"/]+)/"')

# Enlaces escritos o pegados como texto: al guardar quedan como enlace (como en Gmail).
_URL_SUELTA = re.compile(r'(?<![\w/@.])((?:https?://|www\.)[^\s<>"]+)', re.IGNORECASE)
_ETIQUETA = re.compile(r'(<[^>]+>)')


def enlazar_urls(html):
    """Convierte en <a href> las direcciones web sueltas del texto (no toca las que ya son enlace)."""
    partes = _ETIQUETA.split(html or '')
    dentro_de_a = 0
    for i, parte in enumerate(partes):
        if i % 2:
            etiqueta = parte.lower()
            if re.match(r'<a[\s>]', etiqueta):
                dentro_de_a += 1
            elif etiqueta.startswith('</a'):
                dentro_de_a = max(0, dentro_de_a - 1)
            continue
        if dentro_de_a or ('http' not in parte.lower() and 'www.' not in parte.lower()):
            continue

        def enlace(m):
            url = m.group(1)
            cola = ''
            while url and url[-1] in '.,;:!?)]}\'':
                if url[-1] == ')' and url.count('(') >= url.count(')'):
                    break
                cola = url[-1] + cola
                url = url[:-1]
            if url.endswith('&amp') or not url:
                return m.group(0)
            href = url if url.lower().startswith('http') else 'https://' + url
            return f'<a href="{href}">{url}</a>{cola}'
        partes[i] = _URL_SUELTA.sub(enlace, parte)
    return ''.join(partes)


def _html_desde_editor(borrador, html):
    """Enlaces firmados de imágenes propias -> cid: (los enlaces vencen)."""
    propios = {a.pk: a for a in borrador.adjuntos.filter(incrustado=True)}

    def cambiar(m):
        pk = adjunto_de_token(m.group(1))
        if pk in propios:
            return f'src="cid:{propios[pk].content_id}"'
        return m.group(0)
    return _URL_ADJ.sub(cambiar, sanitizar_html(enlazar_urls(html)))


def _actualizar_firma_vieja(user, b):
    """Borrador con la firma como tabla dentro del texto: la quita y pone la firma por defecto como bloque."""
    if separar(b.cuerpo_html)[1]:
        return
    limpio, hubo = quitar_firma_vieja(b.cuerpo_html)
    if hubo:
        nueva = firma_por_defecto(user, b.cuenta, respuesta=bool(b.in_reply_to))
        b.cuerpo_html, b.cuerpo_texto, b.vista_previa = preparar_cuerpo(html=limpio + nueva)
        b.cuerpo_html = limpio + nueva
        b.save(update_fields=['cuerpo_html', 'cuerpo_texto', 'vista_previa'])


@correo_requerido
def borrador(request, pk):
    b = _exigir_borrador(request.user, pk)
    disponibles = cuentas_para_enviar(request.user)
    _actualizar_firma_vieja(request.user, b)
    original = _original(b)
    puede_cotizar = trabajador_tiene_permiso(request.user, 'cotizaciones.ver')
    if _es_flotante(request):
        return _enmarcable(render(request, 'correo/redactar_flotante.html', {
            **_contexto_redactor(request, b, disponibles, original, puede_cotizar), 'flotante': True,
        }))
    # Como en Outlook: la lista de la cuenta a la izquierda y el correo nuevo en el
    # panel de lectura. ?completo=1 lo abre a pantalla completa.
    contexto = contexto_bandeja_cuenta(request, b.cuenta)
    contexto.update(_contexto_redactor(request, b, disponibles, original, puede_cotizar))
    contexto.update({
        'completo': request.GET.get('completo') == '1',
        'redactando': True,
    })
    return render(request, 'correo/redactar.html', contexto)


def _contexto_redactor(request, b, disponibles, original, puede_cotizar):
    """Lo que necesita correo/_redactor.html (pantalla y ventana flotante)."""
    return {
        'b': b,
        'cuentas_envio': disponibles,
        'cuenta_actual': b.cuenta,
        'para': _fmt(b.para), 'cc': _fmt(b.cc), 'cco': _fmt(b.cco),
        'cuerpo_editor': separar(_html_para_editor(b))[0],
        'tiene_firma_bloque': bool(separar(b.cuerpo_html)[1]),
        'original': original,
        'modo': 'responder' if b.in_reply_to else ('reenviar' if b.references else 'nuevo'),
        'firmas': firmas_de(request.user, disponibles),
        'plantillas': list(PlantillaRespuesta.objects.filter(activa=True)),
        'hilo_borrador': b.hilo_id,
        'adjuntos': _adjuntos_json(b),
        'puede_cotizar': puede_cotizar,
    }


@require_POST
@correo_requerido
def firma_bloque_cambiar(request, pk):
    """Pone (firma_id) o quita (quitar=1) la firma con plantilla del borrador."""
    b = _exigir_borrador(request.user, pk)
    editable, _ = separar(b.cuerpo_html)
    nueva = ''
    if not request.POST.get('quitar'):
        firma_id = request.POST.get('firma_id', '')
        firma = firmas_de(request.user, cuentas_para_enviar(request.user)).filter(
            pk=int(firma_id) if firma_id.isdigit() else 0).first()
        if firma is None or not firma.es_bloque:
            raise Http404('Firma no disponible.')
        nueva = envolver(firma.html)
    b.cuerpo_html, b.cuerpo_texto, b.vista_previa = preparar_cuerpo(html=editable + nueva)
    b.fecha = timezone.now()
    b.save()
    indexar(b)
    return JsonResponse({'ok': True, 'hay': bool(nueva)})


@xframe_options_sameorigin
@correo_requerido
def firma_bloque_vista(request, pk):
    """La firma del borrador en un marco aparte (con su CSP; sin pasar por el editor)."""
    b = _exigir_borrador(request.user, pk)
    html = para_vista(separar(b.cuerpo_html)[1], f'{request.scheme}://{request.get_host()}')
    respuesta = HttpResponse(render_to_string('correo/cuerpo.html', {'html': html}))
    respuesta['Content-Security-Policy'] = _csp_cuerpo(request, imagenes=True)
    return respuesta


def _guardar_campos(request, b):
    """Aplica lo que mandó el formulario al borrador. Devuelve lista de errores."""
    p = request.POST
    errores = []
    cuenta_id = p.get('cuenta')
    if cuenta_id and str(cuenta_id).isdigit() and int(cuenta_id) != b.cuenta_id:
        nueva = exigir_cuenta(request.user, pk=int(cuenta_id), rol=GESTIONA)
        if b.in_reply_to or b.references:
            errores.append('Una respuesta o reenvío sale de la misma cuenta del correo original.')
        else:
            b.cuenta = nueva
            b.carpeta = carpeta(nueva, 'borradores')
            b.de, b.de_nombre = nueva.direccion, nueva.nombre
    for campo in ('para', 'cc', 'cco'):
        if campo in p:
            # Separa por coma o punto y coma, salvo dentro de "comillas" o <correo>.
            sueltos = [t.strip() for t in PARTE.findall(p.get(campo, '')) if t.strip()]
            lista = direcciones(', '.join(sueltos))
            for t in sueltos:
                correo = (re.search(r'<([^>]+)>', t) or [None, t])[1].strip()
                try:
                    validate_email(correo)
                except ValidationError:
                    errores.append(f'«{t}» no es un correo válido.')
            setattr(b, campo, lista)
    if 'asunto' in p:
        b.asunto = p.get('asunto', '')[:500]
    if 'cuerpo_html' in p:
        limpio, _ = separar(_html_desde_editor(b, p.get('cuerpo_html', '')))  # el editor nunca manda la firma
        limpio += envolver(separar(b.cuerpo_html)[1])  # la firma del borrador se conserva
        b.cuerpo_html, b.cuerpo_texto, b.vista_previa = preparar_cuerpo(html=limpio)
        b.cuerpo_html = limpio
    b.fecha = timezone.now()
    b.save()
    indexar(b)
    return errores


@require_POST
@correo_requerido
def guardar(request, pk):
    b = _exigir_borrador(request.user, pk)
    errores = _guardar_campos(request, b)
    hora = formats.time_format(timezone.localtime(b.fecha), 'H:i')
    if request.headers.get('x-requested-with') == 'fetch':
        return JsonResponse({'ok': True, 'guardado': hora, 'avisos': errores})
    messages.success(request, f'Borrador guardado a las {hora}.')
    return _ir_al_borrador(request, b)


@require_POST
@correo_requerido
def enviar(request, pk):
    b = _exigir_borrador(request.user, pk)
    errores = _guardar_campos(request, b)
    if not (b.para or b.cc or b.cco):
        errores.append('Agrega al menos un destinatario.')
    total = b.adjuntos.aggregate(t=Sum('tamano'))['t'] or 0
    if total > MAX_BYTES:
        errores.append('Los adjuntos superan los 25 MB.')
    if errores:
        for e in errores:
            messages.error(request, e)
        return _ir_al_borrador(request, b)

    encolar_envio(b, request.user, _cita_html(b, _original(b)))
    deshacer = segundos_para_deshacer() > 0
    if _es_flotante(request):
        return _flotante_listo(request, 'enviado', _texto_enviado(), b.cuenta, b.pk, deshacer=deshacer)
    # El aviso de la bandeja lleva «Deshacer» (correo/_app.html lee la marca `deshacer:<pk>`).
    messages.success(request, _texto_enviado(), extra_tags=f'deshacer:{b.pk}' if deshacer else '')
    return redirect('bandeja_cuenta', b.cuenta.slug)


@require_POST
@correo_requerido
def deshacer(request, pk):
    """«Deshacer» del aviso de envío (HU-LIMS-62): el mensaje vuelve a Borradores tal como estaba."""
    m = exigir_mensaje(request.user, pk, GESTIONA)
    por_fetch = request.headers.get('x-requested-with') == 'fetch'
    try:
        b = deshacer_envio(m, request.user)
    except NoSePuedeDeshacer as e:
        if por_fetch:
            return JsonResponse({'ok': False, 'error': str(e)}, status=409)
        messages.error(request, str(e))
        return redirect('bandeja_cuenta', m.cuenta.slug)
    texto = 'Envío deshecho. El mensaje volvió a Borradores.'
    if por_fetch:
        return JsonResponse({'ok': True, 'pk': b.pk, 'texto': texto, 'url': reverse('borrador', args=[b.pk])})
    messages.success(request, texto)
    return redirect('borrador', b.pk)


@require_POST
@correo_requerido
def descartar(request, pk):
    b = _exigir_borrador(request.user, pk)
    cuenta = b.cuenta
    pk = b.pk
    b.delete()
    if _es_flotante(request):
        return _flotante_listo(request, 'descartado', 'Borrador descartado.', cuenta, pk)
    messages.success(request, 'Borrador descartado.')
    return redirect('bandeja_cuenta', cuenta.slug)


@require_POST
@correo_requerido
def reintentar(request, pk):
    m = exigir_mensaje(request.user, pk, GESTIONA)
    if m.estado_envio != Mensaje.FALLIDO:
        messages.info(request, 'Ese mensaje no está pendiente de reintento.')
    else:
        Mensaje.objects.filter(pk=m.pk).update(estado_envio=Mensaje.EN_COLA, ultimo_error='')
        transaction.on_commit(lambda: enviar_mensaje.delay(m.pk))
        messages.success(request, 'Reintentando el envío.')
    return redirect('carpeta', m.cuenta.slug, m.carpeta_id)


# ------------------------------------------------------------------ adjuntos

@correo_requerido
def adjuntos(request, pk):
    b = _exigir_borrador(request.user, pk)
    if request.method == 'GET':
        return JsonResponse(_adjuntos_json(b))
    archivo = request.FILES.get('archivo')
    if archivo is None:
        return JsonResponse({'error': 'No llegó ningún archivo.'}, status=400)
    total = b.adjuntos.aggregate(t=Sum('tamano'))['t'] or 0
    if total + archivo.size > MAX_BYTES:
        return JsonResponse({'error': 'Supera el límite de 25 MB por correo.'}, status=400)
    incrustado = request.POST.get('incrustado') == '1'
    if incrustado and not (archivo.content_type or '').startswith('image/'):
        return JsonResponse({'error': 'Solo se pueden insertar imágenes.'}, status=400)
    adj = agregar_adjunto(
        b, archivo.name, archivo.content_type, archivo.read(),
        content_id=f'{uuid.uuid4().hex}@vicaf' if incrustado else '', incrustado=incrustado,
    )
    datos = _adjuntos_json(b)
    datos.update({'id': adj.pk, 'url': url_adjunto(adj)})
    return JsonResponse(datos)


@require_POST
@correo_requerido
def adjunto_quitar(request, pk, adjunto_id):
    b = _exigir_borrador(request.user, pk)
    b.adjuntos.filter(pk=adjunto_id).delete()
    actualizar_tiene_adjuntos(b)
    return JsonResponse(_adjuntos_json(b))


@require_POST
@correo_requerido
def adjuntar_cotizacion_vista(request, pk):
    b = _exigir_borrador(request.user, pk)
    if not trabajador_tiene_permiso(request.user, 'cotizaciones.ver'):
        raise PermissionDenied
    cot_id = request.POST.get('cotizacion', '')
    if not cot_id.isdigit() or not Cotizacion.objects.filter(pk=cot_id, es_plantilla=False).exists():
        return JsonResponse({'error': 'Cotización no encontrada.'}, status=400)
    transaction.on_commit(lambda: adjuntar_cotizacion.delay(b.pk, int(cot_id), request.user.pk))
    return JsonResponse({'ok': True, 'pendiente': True})


# ---------------------------------------------------------------------- APIs

@correo_requerido
def api_contactos(request):
    """Autocompletado de Para/CC/CCO (ver correo/directorio.py). Sin `q`: recientes."""
    excluir = (request.GET.get('excluir') or '').split(',')
    return JsonResponse({'resultados': sugerir(request.user, request.GET.get('q', '')[:100], excluir=excluir[:100])})


@correo_requerido
def api_cotizaciones(request):
    if not trabajador_tiene_permiso(request.user, 'cotizaciones.ver'):
        raise PermissionDenied
    q = (request.GET.get('q') or '').strip()
    cotizaciones = Cotizacion.objects.filter(es_plantilla=False).select_related('cliente')
    if q:
        cotizaciones = cotizaciones.filter(
            Q(numero_oferta__icontains=q) | Q(cliente__razon_social__icontains=q) | Q(asunto_servicio__icontains=q)
        )
    datos = [{
        'id': c.pk, 'numero': c.numero_oferta or f'#{c.pk}', 'cliente': c.cliente.razon_social,
        'asunto': c.asunto_servicio, 'fecha': c.fecha_generacion.strftime('%d/%m/%Y'), 'estado': c.estado,
    } for c in cotizaciones.order_by('-fecha_generacion', '-pk')[:15]]
    return JsonResponse({'resultados': datos})
