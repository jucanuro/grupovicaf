"""Reglas de responder, reenviar y poner en la cola de salida.

Las usan el correo web (views_redactar) y la API de la app móvil (api/correo):
una sola copia de la lógica, así la app responde exactamente como la web.
"""
import html as html_lib

from django.db import transaction
from django.db.models import Q
from django.utils import formats, timezone

from .busqueda import indexar
from .firma_bloque import envolver
from .mensajeria import actualizar_tiene_adjuntos, carpeta, normalizar_asunto, preparar_cuerpo, registrar_evento
from .cuentas import GESTIONA, cuentas_de, permite, roles_de
from .models import Adjunto, EventoMensaje, Firma, Mensaje

RESPONDER, RESPONDER_TODOS, REENVIAR = 'responder', 'responder_todos', 'reenviar'
MODOS = (RESPONDER, RESPONDER_TODOS, REENVIAR)


def datos_respuesta(original, modo, cuenta=None):
    """Destinatarios, asunto y cabeceras de una respuesta o reenvío de `original`.

    Devuelve {'para', 'cc', 'asunto', 'in_reply_to', 'references', 'adjuntos'}.
    «Propia» es solo la cuenta desde la que se responde (por defecto, la del
    original): los demás @grupovicaf.com (compañeros, otras cuentas) son
    destinatarios normales y salen en la respuesta.
    """
    cuenta = cuenta or original.cuenta
    propias = {cuenta.direccion.lower()}
    para, cc, adjuntos, in_reply_to = [], [], [], ''
    references = f'{original.references} {original.message_id}'.strip()
    if modo in (RESPONDER, RESPONDER_TODOS):
        # Un mensaje enviado por esta cuenta se responde a sus destinatarios; los demás, a quien lo escribió.
        enviado_por_la_cuenta = original.de.lower() in propias
        para = list(original.para) if enviado_por_la_cuenta else [{'nombre': original.de_nombre, 'correo': original.de}]
        if modo == RESPONDER_TODOS:
            ya = {p['correo'].lower() for p in para}
            para += [p for p in original.para if p['correo'].lower() not in propias and p['correo'].lower() not in ya]
            cc = [p for p in original.cc if p['correo'].lower() not in propias and p['correo'].lower() not in ya]
        asunto = f'RE: {normalizar_asunto(original.asunto)}'
        in_reply_to = original.message_id
    elif modo == REENVIAR:
        asunto = f'RV: {normalizar_asunto(original.asunto)}'
        adjuntos = list(original.adjuntos.all())
    else:
        raise ValueError(f'Modo no válido: {modo}')
    return {'para': para, 'cc': cc, 'asunto': asunto, 'in_reply_to': in_reply_to,
            'references': references, 'adjuntos': adjuntos}


def encolar_envio(b, usuario, cita_html=''):
    """Borrador -> Bandeja de salida y tarea Celery `enviar_mensaje` (cola 'correo').

    `cita_html`: el mensaje citado, que se agrega al final del cuerpo.
    Deja el evento en la bitácora del hilo. Llamar dentro de lo que ya validó
    el acceso (rol «gestiona» o más) y los destinatarios.
    """
    from .tasks import enviar_mensaje  # evita la importación circular con tasks

    with transaction.atomic():
        b.cuerpo_html = b.cuerpo_html + cita_html
        _, b.cuerpo_texto, b.vista_previa = preparar_cuerpo(html=b.cuerpo_html)
        b.estado_envio = Mensaje.EN_COLA
        b.carpeta = carpeta(b.cuenta, 'salida')
        b.fecha = timezone.now()
        b.save()
        indexar(b)
        tipo = EventoMensaje.RESPONDIO if b.in_reply_to else (EventoMensaje.REENVIO if b.references else EventoMensaje.ENVIO)
        registrar_evento(b.hilo, tipo, usuario, b, para=[d['correo'] for d in b.para])
        type(b.hilo).objects.filter(pk=b.hilo_id).update(ultimo_mensaje_en=b.fecha)
        if not b.hilo.asunto:
            type(b.hilo).objects.filter(pk=b.hilo_id).update(asunto=normalizar_asunto(b.asunto))
        transaction.on_commit(lambda: enviar_mensaje.delay(b.pk))
    return b


def firma_por_defecto(user, cuenta, respuesta):
    """Firma de la cuenta (compartida) si tiene; si no, la personal predeterminada.
    La firma con plantilla va como bloque aparte (ver firma_bloque.py)."""
    firma = cuenta.firma_predeterminada
    if not cuenta.firma_predeterminada_id:
        campo = 'para_respuestas' if respuesta else 'para_nuevos'
        firma = Firma.objects.filter(usuario=user, **{campo: True}).first()
    if not firma:
        return ''
    return envolver(firma.html) if firma.es_bloque else firma.html


def _fmt(personas):
    """«Nombre <correo>, …»; el nombre va entre comillas si trae comas u otros separadores."""
    def una(p):
        nombre = (p.get('nombre') or '').replace('"', '').strip()
        if not nombre:
            return p['correo']
        if any(c in nombre for c in ',;<>@'):
            nombre = f'"{nombre}"'
        return f'{nombre} <{p["correo"]}>'
    return ', '.join(una(p) for p in personas)


def cita_html(borrador, original):
    """Encabezado y cita del mensaje original al pie de una respuesta o reenvío."""
    if original is None:
        return ''
    fecha = formats.date_format(timezone.localtime(original.fecha), 'DATETIME_FORMAT')
    de = html_lib.escape(f'{original.de_nombre} <{original.de}>' if original.de_nombre else original.de)
    if borrador.in_reply_to:
        encabezado = f'<p>El {fecha}, {de} escribió:</p>'
    else:
        encabezado = (
            '<p>---------- Mensaje reenviado ----------<br>'
            f'<b>De:</b> {de}<br><b>Fecha:</b> {fecha}<br>'
            f'<b>Asunto:</b> {html_lib.escape(original.asunto)}<br>'
            f'<b>Para:</b> {html_lib.escape(_fmt(original.para))}</p>'
        )
    return f'{encabezado}<blockquote style="margin:0 0 0 8px;padding-left:12px;border-left:3px solid #E5E8EE">' \
           f'{original.cuerpo_html}</blockquote>'


def copiar_adjuntos(borrador, adjuntos):
    """El reenvío conserva los adjuntos (mismo archivo, sin copiarlo)."""
    for a in adjuntos:
        Adjunto.objects.create(
            mensaje=borrador, nombre=a.nombre, tipo_mime=a.tipo_mime, tamano=a.tamano, archivo=a.archivo.name,
            sha256=a.sha256, content_id=a.content_id, incrustado=a.incrustado,
        )
    if adjuntos:
        actualizar_tiene_adjuntos(borrador)


def original_de(borrador):
    """Mensaje citado (respuesta o reenvío) a partir de In-Reply-To/References."""
    ultimo_id = (borrador.in_reply_to or '').strip() or ((borrador.references or '').split() or [''])[-1]
    if not ultimo_id:
        return None
    return Mensaje.objects.filter(cuenta=borrador.cuenta, message_id=ultimo_id).exclude(pk=borrador.pk).first()


def cuentas_para_enviar(user):
    """Cuentas desde las que el usuario puede escribir (rol «gestiona» o más)."""
    roles = roles_de(user)
    return [c for c in cuentas_de(user) if permite(roles.get(c.pk), GESTIONA)]


def firmas_de(user, cuentas):
    """Firmas personales del usuario y las compartidas de esas cuentas."""
    return Firma.objects.filter(Q(usuario=user) | Q(cuenta__in=cuentas)).select_related('cuenta').order_by('cuenta_id', 'nombre')
