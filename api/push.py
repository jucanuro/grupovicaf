"""Avisos push de correo nuevo (HU-APP-09, DP-APP-02: v1.1).

Firebase Cloud Messaging, API HTTP v1, con una cuenta de servicio del proyecto
de Firebase de VICAF (archivo JSON fuera del repositorio, ruta en
FCM_CREDENCIALES). Sin esa variable los avisos están apagados: no se encola nada.

El aviso lleva solo remitente y asunto, nunca el cuerpo ni adjuntos.
"""
import logging

from django.conf import settings

logger = logging.getLogger(__name__)
ALCANCE = 'https://www.googleapis.com/auth/firebase.messaging'
_credenciales = None


def activos():
    return bool(getattr(settings, 'FCM_CREDENCIALES', ''))


def _token_de_acceso():
    """OAuth de la cuenta de servicio (google-auth ya está en requirements); se renueva solo."""
    global _credenciales
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account
    if _credenciales is None:
        _credenciales = service_account.Credentials.from_service_account_file(settings.FCM_CREDENCIALES, scopes=[ALCANCE])
    if not _credenciales.valid:
        _credenciales.refresh(Request())
    return _credenciales.token, _credenciales.project_id


def enviar(token, titulo, texto, datos):
    """Manda un aviso a un celular. Devuelve 'ok', 'invalido' (token muerto) o 'error'."""
    import requests
    acceso, proyecto = _token_de_acceso()
    proyecto = getattr(settings, 'FCM_PROYECTO', '') or proyecto
    cuerpo = {'message': {
        'token': token,
        'notification': {'title': titulo[:120], 'body': texto[:180]},
        'data': {k: str(v) for k, v in datos.items()},
        # Un aviso por conversación: el nuevo reemplaza al anterior del mismo hilo.
        'android': {'priority': 'high', 'notification': {'tag': f'hilo-{datos.get("hilo_id", "")}',
                                                         'channel_id': 'correo'}},
    }}
    try:
        r = requests.post(f'https://fcm.googleapis.com/v1/projects/{proyecto}/messages:send', json=cuerpo,
                          headers={'Authorization': f'Bearer {acceso}'}, timeout=10)
    except requests.RequestException as exc:
        logger.warning('Aviso push no enviado: %s', exc)
        return 'error'
    if r.status_code == 200:
        return 'ok'
    texto_error = r.text[:300]
    if r.status_code == 404 or 'UNREGISTERED' in texto_error or (r.status_code == 400 and 'token' in texto_error.lower()):
        return 'invalido'
    logger.warning('Aviso push rechazado (%s): %s', r.status_code, texto_error)
    return 'error'


def destinatarios(mensaje):
    """Usuarios activos con acceso a la cuenta del mensaje y permiso correo.ver."""
    from django.contrib.auth import get_user_model

    from correo.permisos import puede_usar_correo
    usuarios = get_user_model().objects.filter(
        is_active=True, accesos_correo__cuenta=mensaje.cuenta, dispositivos_app__activo=True,
    ).distinct()
    return [u for u in usuarios if puede_usar_correo(u) and u.pk != mensaje.enviado_por_id]
