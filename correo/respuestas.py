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


def segundos_para_deshacer():
    """Lapso en que «Deshacer» puede frenar un envío (HU-LIMS-62): el envío espera ese tiempo en la cola."""
    from django.conf import settings
    return max(0, int(getattr(settings, 'CORREO_DESHACER_SEGUNDOS', 10)))


def encolar_envio(b, usuario, cita_html=''):
    """Borrador -> Bandeja de salida y tarea Celery `enviar_mensaje` (cola 'correo').

    `cita_html`: el mensaje citado, que se agrega al final del cuerpo.
    Deja el evento en la bitácora del hilo. Llamar dentro de lo que ya validó
    el acceso (rol «gestiona» o más) y los destinatarios.

    La tarea sale con un retraso de `segundos_para_deshacer()`: mientras tanto
    `deshacer_envio` puede devolver el mensaje a Borradores tal como estaba.
    """
    from .tasks import enviar_mensaje  # evita la importación circular con tasks

    with transaction.atomic():
        b.cuerpo_antes_de_enviar = b.cuerpo_html
        b.cuerpo_html = b.cuerpo_html + cita_html
        _, b.cuerpo_texto, b.vista_previa = preparar_cuerpo(html=b.cuerpo_html)
        b.estado_envio = Mensaje.EN_COLA
        b.intentos = 0
        b.carpeta = carpeta(b.cuenta, 'salida')
        b.fecha = timezone.now()
        b.save()
        indexar(b)
        tipo = EventoMensaje.RESPONDIO if b.in_reply_to else (EventoMensaje.REENVIO if b.references else EventoMensaje.ENVIO)
        registrar_evento(b.hilo, tipo, usuario, b, para=[d['correo'] for d in b.para])
        type(b.hilo).objects.filter(pk=b.hilo_id).update(ultimo_mensaje_en=b.fecha)
        if not b.hilo.asunto:
            type(b.hilo).objects.filter(pk=b.hilo_id).update(asunto=normalizar_asunto(b.asunto))
        # La fecha va como «turno»: si se deshace y se vuelve a enviar, la tarea vieja ya no lo envía.
        turno = b.fecha.isoformat()
        espera = segundos_para_deshacer()
        transaction.on_commit(lambda: enviar_mensaje.apply_async((b.pk, turno), countdown=espera))
    return b


class NoSePuedeDeshacer(Exception):
    """El mensaje ya salió, se está enviando o no lo envió esta persona."""


def deshacer_envio(mensaje, usuario):
    """Bandeja de salida -> Borradores, con lo escrito y los adjuntos (HU-LIMS-62).

    Solo quien lo envió y solo antes del primer intento de envío. El bloqueo de
    fila es el mismo de la tarea: o la tarea lo envía o se deshace, nunca las dos.
    Devuelve el borrador; si ya no se puede, lanza NoSePuedeDeshacer con el motivo.
    """
    from django.db import DatabaseError

    with transaction.atomic():
        try:
            m = Mensaje.objects.select_for_update(nowait=True).select_related('cuenta', 'hilo').get(pk=mensaje.pk)
        except DatabaseError:
            raise NoSePuedeDeshacer('El mensaje ya se está enviando.')
        if m.creado_por_id != usuario.pk:
            raise NoSePuedeDeshacer('Solo quien envió el mensaje puede deshacer el envío.')
        if m.estado_envio != Mensaje.EN_COLA or m.intentos:
            raise NoSePuedeDeshacer('El mensaje ya se envió; no se puede deshacer.')
        m.cuerpo_html = m.cuerpo_antes_de_enviar
        m.cuerpo_antes_de_enviar = ''
        _, m.cuerpo_texto, m.vista_previa = preparar_cuerpo(html=m.cuerpo_html)
        m.estado_envio = Mensaje.BORRADOR
        m.carpeta = carpeta(m.cuenta, 'borradores')
        m.fecha = timezone.now()
        m.save()
        indexar(m)
        # El envío nunca salió: se quita de la bitácora y queda que se deshizo.
        EventoMensaje.objects.filter(
            mensaje=m, tipo__in=[EventoMensaje.ENVIO, EventoMensaje.RESPONDIO, EventoMensaje.REENVIO],
        ).delete()
        registrar_evento(m.hilo, EventoMensaje.DESHIZO, usuario, m)
    return m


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
