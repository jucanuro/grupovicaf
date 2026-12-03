"""Tareas Celery de la app móvil."""
from celery import shared_task

from . import push


@shared_task(queue='correo')
def avisar_correo_nuevo(mensaje_id):
    """Aviso push a quienes ven la cuenta: «Remitente» / «Asunto». Sin el cuerpo."""
    from correo.models import Mensaje

    from .models import DispositivoMovil

    if not push.activos():
        return 'apagado'
    m = Mensaje.objects.select_related('cuenta').filter(pk=mensaje_id, leido=False).first()
    if m is None:
        return 'nada'
    titulo = m.de_nombre or m.de
    texto = m.asunto or '(sin asunto)'
    datos = {'tipo': 'correo', 'hilo_id': m.hilo_id, 'cuenta': m.cuenta.slug}
    enviados = 0
    for usuario in push.destinatarios(m):
        for d in DispositivoMovil.objects.filter(usuario=usuario, activo=True):
            resultado = push.enviar(d.token, titulo, texto, datos)
            if resultado == 'invalido':
                DispositivoMovil.objects.filter(pk=d.pk).update(activo=False)
            enviados += resultado == 'ok'
    return enviados
