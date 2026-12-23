"""Recepción de correo real: un .eml (RFC 5322) entra a la cuenta VICAF destinataria.

La usan:
- `python manage.py recibir_eml archivo.eml` (p. ej. un correo exportado de cPanel/Outlook);
- el puente de Mailpit en desarrollo (`correo.mailpit`);
- en el Paso 4, el webhook de Cloudflare Email Routing (mismo método `recibir`).

Reglas:
- un Mensaje por cada cuenta VICAF activa entre los destinatarios (Para, CC,
  Delivered-To, X-Original-To y los RCPT TO del sobre);
- idempotente: el mismo .eml (sha256) o el mismo Message-ID no entra dos veces
  en la misma cuenta;
- el HTML se sanitiza en `crear_mensaje` (nh3); los scripts nunca se guardan;
- las imágenes con Content-ID quedan como incrustadas (cid:) y el resto como adjuntos.
"""
import hashlib
import logging
import mimetypes
import re
from datetime import timedelta, timezone as dt_timezone
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .mensajeria import crear_mensaje
from .models import AccesoCuenta, Carpeta, CuentaCorreo, Mensaje, ReglaBloqueo, ReglaPermitido
from .servicios import ServicioRecepcion

logger = logging.getLogger(__name__)


class CorreoRechazado(Exception):
    """El .eml no se puede recibir (demasiado grande, sin cuenta VICAF destinataria…)."""


def _texto(valor):
    try:
        return str(valor or '').strip()
    except Exception:  # cabecera mal codificada: se conserva lo legible
        return ''


def _personas(*valores):
    vistos, resultado = set(), []
    for nombre, correo in getaddresses([_texto(v) for v in valores if v]):
        correo = (correo or '').strip().lower()
        if '@' in correo and correo not in vistos:
            vistos.add(correo)
            resultado.append({'nombre': (nombre or '').strip(), 'correo': correo})
    return resultado


def _fecha(msg):
    try:
        fecha = msg['Date'].datetime if msg['Date'] is not None else None
    except Exception:
        fecha = None
    if fecha is None:
        return timezone.now()
    if timezone.is_naive(fecha):
        fecha = fecha.replace(tzinfo=dt_timezone.utc)
    # Un remitente con el reloj adelantado no debe quedar siempre arriba.
    return min(fecha, timezone.now())


def _es_spam(msg):
    bandera = _texto(msg.get('X-Spam-Flag')).lower()
    estado = _texto(msg.get('X-Spam-Status')).lower()
    return bandera == 'yes' or estado.startswith('yes')


def _suplanta_dominio(msg, remitente):
    """True si dice venir de nuestro dominio pero no lo respalda ninguna firma.

    Lo legítimo de @grupovicaf.com sale por SES y trae DKIM (d=grupovicaf.com o
    amazonses.com). Un estafador que escribe «De: algo@grupovicaf.com» no la tiene.
    También cuenta un SPF/DKIM/DMARC fallido declarado en Authentication-Results.
    Solo actúa con CORREO_FILTRAR_SUPLANTACION=True (en dev no hay DKIM).
    """
    if not getattr(settings, 'CORREO_FILTRAR_SUPLANTACION', False):
        return False
    dominio = remitente['correo'].rpartition('@')[2]
    if dominio not in settings.CORREO_DOMINIOS:
        return False
    resultados = ' '.join(_texto(v).lower() for v in (msg.get_all('Authentication-Results') or []))
    resultados += ' ' + _texto(msg.get('Received-SPF')).lower()
    # «none» no es un fallo (p. ej. spf=none cuando el correo sale por SES): lo que manda es el DKIM de abajo.
    if any(f'{m}={r}' in resultados for m in ('spf', 'dkim', 'dmarc') for r in ('fail', 'softfail')):
        return True
    firmas = ' '.join(_texto(v).lower().replace(' ', '') for v in (msg.get_all('DKIM-Signature') or []))
    respaldado = any(f'd={d}' in firmas for d in (*settings.CORREO_DOMINIOS, 'amazonses.com'))
    return not respaldado


def _bloqueado(remitente):
    """Regla de bloqueo activa (dirección exacta o dominio, incluidos subdominios)."""
    correo = remitente['correo']
    dominio = correo.rpartition('@')[2]
    for regla in ReglaBloqueo.objects.filter(activa=True):
        if regla.tipo == ReglaBloqueo.CORREO and regla.valor == correo:
            return True
        if regla.tipo == ReglaBloqueo.DOMINIO and (dominio == regla.valor or dominio.endswith('.' + regla.valor)):
            return True
    return False


def _de_confianza(remitente):
    """Lista de confianza del admin, cliente activo del LIMS o alguien a quien ya le escribimos."""
    correo = remitente['correo']
    dominio = correo.rpartition('@')[2]
    for regla in ReglaPermitido.objects.filter(activa=True):
        if regla.tipo == ReglaPermitido.CORREO and regla.valor == correo:
            return True
        if regla.tipo == ReglaPermitido.DOMINIO and (dominio == regla.valor or dominio.endswith('.' + regla.valor)):
            return True
    from clientes.models import Cliente  # correo de contacto de un cliente activo del LIMS (dirección exacta)
    if Cliente.objects.filter(activo=True, correo_contacto__iexact=correo).exists():
        return True
    previos = Mensaje.objects.filter(carpeta__tipo=Carpeta.ENVIADOS, para__icontains=correo).values_list('para', flat=True)[:20]
    return any((p.get('correo') or '').lower() == correo for para in previos for p in para if isinstance(p, dict))


def _fraccion_cjk(texto):
    letras = [c for c in texto if c.isalpha()]
    if not letras:
        return 0.0
    cjk = sum(1 for c in letras if '\u3040' <= c <= '\u9fff' or '\uac00' <= c <= '\ud7af')
    return cjk / len(letras)


EXTENSIONES_PELIGROSAS = ('.exe', '.js', '.html', '.htm', '.scr', '.iso', '.bat', '.cmd', '.vbs', '.jar', '.lnk', '.msi')
_PLANTILLA = re.compile(r'\{\{\s*[\w.]+\s*\}\}|%%\s*\w+\s*%%|\[\[\s*\w+\s*\]\]')
_ENLACE_IP = re.compile(r'https?://\d{1,3}(?:\.\d{1,3}){3}(?:[:/]|\b)')


def _tiene_dkim(msg):
    return bool(msg.get_all('DKIM-Signature'))


def _sin_verificar(msg, remitente):
    """Remitente externo sin firma DKIM: solo se avisa al leerlo."""
    dominio = remitente['correo'].rpartition('@')[2]
    return dominio not in settings.CORREO_DOMINIOS and not _tiene_dkim(msg)


def _puntaje_phishing(msg, remitente, html='', texto='', adjuntos=()):
    """Señales típicas de phishing masivo; con 2 o más puntos va a No deseado."""
    puntos = 0
    dominio = remitente['correo'].rpartition('@')[2]
    nombre = remitente['nombre'].lower()
    # Nombre «Grupovicaf» en un remitente que no es nuestro dominio.
    if 'vicaf' in nombre and dominio not in settings.CORREO_DOMINIOS:
        puntos += 3
    resultados = ' '.join(_texto(v).lower() for v in (msg.get_all('Authentication-Results') or []))
    resultados += ' ' + _texto(msg.get('Received-SPF')).lower()
    if any(f'{m}={r}' in resultados for m in ('spf', 'dkim', 'dmarc') for r in ('fail', 'softfail')):
        puntos += 2
    if not _tiene_dkim(msg):
        puntos += 1
    # Chino/japonés/coreano en el asunto, el nombre o el cuerpo: aquí nadie escribe así (+2 solo basta
    # para No deseado; los clientes y remitentes de confianza se salvan antes de llegar aquí).
    texto_visible = re.sub(r'<[^>]+>', ' ', texto or html or '')[:4000]
    if (_fraccion_cjk(_texto(msg.get('Subject')) + ' ' + remitente['nombre']) > 0.3
            or _fraccion_cjk(texto_visible) > 0.3):
        puntos += 2
    contenido = f'{_texto(msg.get("Subject"))} {texto} {html}'
    # Plantilla de spam sin rellenar: {{EMAIL}}, %%nombre%%…
    if _PLANTILLA.search(contenido):
        puntos += 2
    # Adjunto ejecutable o página/script que se abre localmente.
    if any((a[0] or '').lower().endswith(EXTENSIONES_PELIGROSAS) for a in adjuntos):
        puntos += 2
    # Enlaces a una IP en vez de un dominio.
    if _ENLACE_IP.search(contenido):
        puntos += 1
    return puntos


def _cuerpo_y_adjuntos(msg):
    """(html, texto, [(nombre, mime, bytes, content_id, incrustado)])."""
    parte_html = msg.get_body(preferencelist=('html',))
    parte_texto = msg.get_body(preferencelist=('plain',))
    html = texto = ''
    try:
        html = parte_html.get_content() if parte_html is not None else ''
    except Exception:
        html = ''
    try:
        texto = parte_texto.get_content() if parte_texto is not None else ''
    except Exception:
        texto = ''
    cuerpos = {id(p) for p in (parte_html, parte_texto) if p is not None}

    adjuntos = []
    for n, parte in enumerate(msg.walk(), start=1):
        if parte.is_multipart() or id(parte) in cuerpos:
            continue
        contenido = parte.get_payload(decode=True)
        if contenido is None:
            continue
        mime = parte.get_content_type()
        disposicion = parte.get_content_disposition()
        content_id = _texto(parte.get('Content-ID')).strip('<>')
        nombre = parte.get_filename()
        if not nombre:
            extension = mimetypes.guess_extension(mime) or '.bin'
            nombre = f'adjunto-{n}{extension}'
        incrustado = bool(content_id) and mime.startswith('image/') and disposicion != 'attachment'
        adjuntos.append((nombre, mime, contenido, content_id, incrustado))
    return html, texto, adjuntos


VENTANA_COPIA_PROPIA = timedelta(minutes=10)


def enviado_original(cuenta, *, message_id='', asunto='', fecha=None):
    """El Mensaje que esta cuenta envió y del que `message_id`/asunto/fecha son la copia que volvió.

    Cuando la cuenta va en Para, CC o CCO de su propio correo, SES lo entrega y vuelve por Cloudflare
    con el Message-ID que puso SES (no el nuestro) y otro .eml: sin esto entraba como recibido a la
    Bandeja de entrada y los enviados se mezclaban con lo recibido. Se reconoce por el id de SES
    (`id_proveedor`) o, si no se guardó, por el mismo asunto y la fecha de envío (la cabecera Date que
    pusimos, que SES conserva).
    """
    from .envio import clave_id

    salientes = Mensaje.objects.filter(cuenta=cuenta).exclude(estado_envio__in=(Mensaje.RECIBIDO, Mensaje.BORRADOR))
    clave = clave_id(message_id)
    if clave:
        previo = salientes.filter(id_proveedor=clave).first()
        if previo:
            return previo
    if fecha is None:
        return None
    return (salientes.filter(asunto=asunto, fecha__gte=fecha - VENTANA_COPIA_PROPIA,
                             fecha__lte=fecha + VENTANA_COPIA_PROPIA).order_by('-fecha').first())


class RecepcionEML(ServicioRecepcion):
    def recibir(self, crudo: bytes, destinatarios=()):
        if not crudo:
            raise CorreoRechazado('El correo está vacío.')
        if len(crudo) > settings.CORREO_MAX_ENTRANTE_BYTES:
            raise CorreoRechazado('El correo supera el tamaño máximo permitido.')
        msg = BytesParser(policy=policy.default).parsebytes(crudo)

        para = _personas(msg.get('To'))
        cc = _personas(msg.get('Cc'))
        sobre = _personas(msg.get('Delivered-To'), msg.get('X-Original-To'), ', '.join(destinatarios or ()))
        direcciones = {p['correo'] for p in para + cc + sobre}
        cuentas = list(CuentaCorreo.objects.filter(activa=True, direccion__in=direcciones))
        if not cuentas:
            raise CorreoRechazado('Ningún destinatario es una cuenta de correo VICAF activa.')

        remitente = (_personas(msg.get('From')) or [{'nombre': '', 'correo': 'desconocido@desconocido.invalid'}])[0]
        message_id = _texto(msg.get('Message-ID'))
        html, texto, adjuntos = _cuerpo_y_adjuntos(msg)
        fecha = _fecha(msg)
        suplantado = _suplanta_dominio(msg, remitente)
        bloqueado = _bloqueado(remitente)
        confianza = not bloqueado and not suplantado and _de_confianza(remitente)
        phishing = (not confianza and getattr(settings, 'CORREO_FILTRAR_SUPLANTACION', False)
                    and _puntaje_phishing(msg, remitente, html, texto, adjuntos) >= 2)
        carpeta = 'spam' if (suplantado or bloqueado or phishing or (_es_spam(msg) and not confianza)) else 'entrada'
        asunto = _texto(msg.get('Subject'))[:500]
        if bloqueado or phishing:
            logger.warning('Correo de %s a No deseado (bloqueo o phishing).', remitente['correo'])
        if suplantado:
            logger.warning('Posible suplantación de %s: va a No deseado.', remitente['correo'])
            asunto = f'[POSIBLE SUPLANTACIÓN] {asunto}'[:500]

        sin_verificar = suplantado or (not confianza and _sin_verificar(msg, remitente))
        # De otra cuenta VICAF (p. ej. la personal de quien también gestiona informes@): quién lo envió.
        enviado_por = None
        cuenta_remitente = None if (suplantado or bloqueado) else CuentaCorreo.objects.filter(
            direccion=remitente['correo']).first()
        if cuenta_remitente is not None:
            original = enviado_original(cuenta_remitente, message_id=message_id, asunto=asunto, fecha=fecha)
            enviado_por = original.creado_por if original else None
        sha = hashlib.sha256(crudo).hexdigest()
        creados = []
        for cuenta in cuentas:
            with transaction.atomic():
                # Cloudflare entrega una copia por cada destinatario (informes@, raquel@, frank@…) y cada
                # copia corre en su propia tarea, a la vez. Se bloquea la cuenta y se vuelve a revisar
                # dentro: la segunda tarea espera a la primera y ve el mensaje ya creado.
                CuentaCorreo.objects.select_for_update().get(pk=cuenta.pk)
                repetido = Mensaje.objects.filter(cuenta=cuenta, eml_sha256=sha)
                if message_id:
                    repetido = repetido | Mensaje.objects.filter(cuenta=cuenta, message_id=message_id)
                if repetido.exists():
                    logger.info('Correo repetido en %s (%s): se ignora.', cuenta.direccion, message_id or sha[:12])
                    continue
                # Lo que la propia cuenta envió (iba en Para, CC o CCO) no es un correo recibido.
                propio = remitente['correo'] == cuenta.direccion and not (suplantado or bloqueado)
                destino, estado, leido = carpeta, Mensaje.RECIBIDO, False
                if propio:
                    if enviado_original(cuenta, message_id=message_id, asunto=asunto, fecha=fecha):
                        logger.info('Copia de un correo enviado por %s (%s): ya está en Enviados.',
                                    cuenta.direccion, message_id or sha[:12])
                        continue
                    # Salió desde otro programa (Outlook, el celular…) con copia a sí misma: va a Enviados.
                    destino, estado, leido = Carpeta.ENVIADOS, Mensaje.ENVIADO, True
                elif enviado_por is not None and cuenta.personal and AccesoCuenta.objects.filter(
                        cuenta=cuenta, usuario=enviado_por).exists():
                    leido = True  # su propia cuenta personal: no es un correo nuevo para nadie
                creados.append(crear_mensaje(
                    cuenta, destino, estado=estado, leido=leido,
                    de=remitente['correo'], de_nombre=remitente['nombre'], para=para, cc=cc,
                    asunto=asunto, html=html, texto=texto if not html else '',
                    fecha=fecha, message_id=message_id[:998],
                    in_reply_to=_texto(msg.get('In-Reply-To'))[:998], references=_texto(msg.get('References')),
                    adjuntos=adjuntos, eml=crudo, sin_verificar=sin_verificar and not propio,
                    enviado_por=None if propio else enviado_por,
                ))
        return creados


def recepcion():
    """Implementación activa de ServicioRecepcion."""
    return RecepcionEML()
