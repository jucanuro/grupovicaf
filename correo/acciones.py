"""Acciones en bloque sobre conversaciones o mensajes: leído, archivar, eliminar, spam, mover, fijar.

Las usan la barra de comandos del correo web (views_correo.acciones) y la API de la
app móvil: una sola copia de las reglas. Exigen el rol «gestiona» sobre cada cuenta
afectada (PermissionDenied si no) y solo tocan mensajes de las cuentas del usuario.
"""
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .cuentas import GESTIONA, cuentas_de, mensajes_visibles, permite, roles_de
from .mensajeria import carpeta as carpeta_de, mover, registrar_evento
from .models import Carpeta, EventoMensaje, Hilo, Mensaje

ACCIONES = {'leido', 'no_leido', 'archivar', 'eliminar', 'spam', 'mover', 'no_spam', 'fijar', 'desfijar'}


class AccionInvalida(ValueError):
    """Pedido que no se puede cumplir; el texto es para mostrarlo tal cual."""


class NadaSeleccionado(AccionInvalida):
    pass


def aplicar(usuario, accion, hilos=(), mensajes=(), origen='', destino_id=None):
    """Aplica `accion` y devuelve el texto de confirmación.

    `hilos`/`mensajes`: ids. `origen`: id de la carpeta desde la que se actúa (o
    'entrada'): con hilos, solo se tocan sus mensajes de esa carpeta, como en la web.
    `destino_id`: carpeta destino de «mover» (de la misma cuenta).
    """
    if accion not in ACCIONES:
        raise AccionInvalida('Acción no válida.')
    hilos = [int(x) for x in hilos if str(x).isdigit()]
    ids = [int(x) for x in mensajes if str(x).isdigit()]
    origen = str(origen or '')
    visibles = mensajes_visibles(usuario).select_related('cuenta', 'carpeta', 'hilo')
    roles = roles_de(usuario)

    if accion in ('fijar', 'desfijar'):
        hilo_ids = hilos
        if not hilo_ids and ids:
            hilo_ids = list(visibles.filter(pk__in=ids).values_list('hilo_id', flat=True).distinct())
        hilos_objs = Hilo.objects.filter(pk__in=hilo_ids, cuenta__in=cuentas_de(usuario))
        if any(not permite(roles.get(h.cuenta_id), GESTIONA) for h in hilos_objs):
            raise PermissionDenied('Tu rol en la cuenta es de solo lectura.')
        ahora = timezone.now() if accion == 'fijar' else None
        hilos_objs.update(fijado=(accion == 'fijar'), fijado_en=ahora)
        return 'Conversaciones fijadas.' if accion == 'fijar' else 'Conversaciones desfijadas.'

    seleccion = Q(pk__in=ids)
    if hilos:
        filtro_hilos = Q(hilo__in=hilos)
        if origen.isdigit():
            filtro_hilos &= Q(carpeta_id=int(origen))
        elif origen == 'entrada':
            filtro_hilos &= Q(carpeta__tipo='entrada')
        seleccion |= filtro_hilos
    objetivo = list(visibles.filter(seleccion).exclude(estado_envio=Mensaje.BORRADOR))
    if not objetivo:
        raise NadaSeleccionado('No seleccionaste ningún correo.')

    if any(not permite(roles.get(m.cuenta_id), GESTIONA) for m in objetivo):
        raise PermissionDenied('Tu rol en la cuenta es de solo lectura.')

    with transaction.atomic():
        if accion in ('leido', 'no_leido'):
            Mensaje.objects.filter(pk__in=[m.pk for m in objetivo]).update(leido=(accion == 'leido'))
            return 'Marcados como leídos.' if accion == 'leido' else 'Marcados como no leídos.'
        if accion == 'mover':
            destino = Carpeta.objects.filter(pk=destino_id, cuenta__in=cuentas_de(usuario)).first() \
                if str(destino_id).isdigit() else None
            if destino is None or any(m.cuenta_id != destino.cuenta_id for m in objetivo):
                raise AccionInvalida('Elige una carpeta de la misma cuenta.')
            mover(objetivo, destino, usuario)
            return f'Movidos a {destino.nombre}.'
        tipo = {'archivar': 'archivados', 'spam': 'spam', 'no_spam': 'entrada', 'eliminar': 'papelera'}[accion]
        evento = {'archivar': EventoMensaje.ARCHIVO, 'eliminar': EventoMensaje.ELIMINO}.get(accion, EventoMensaje.MOVIO)
        definitivos = [m for m in objetivo if accion == 'eliminar' and m.carpeta.tipo == 'papelera']
        for m in definitivos:
            registrar_evento(m.hilo, EventoMensaje.ELIMINO, usuario, None, definitivo=True, asunto=m.asunto)
            m.delete()
        restantes = [m for m in objetivo if m not in definitivos]
        for cuenta_id in {m.cuenta_id for m in restantes}:
            de_cuenta = [m for m in restantes if m.cuenta_id == cuenta_id]
            mover(de_cuenta, carpeta_de(de_cuenta[0].cuenta, tipo), usuario, evento)
        return {
            'archivar': 'Archivados.', 'spam': 'Movidos a Correo no deseado.', 'no_spam': 'Devueltos a la bandeja.',
            'eliminar': 'Eliminados definitivamente.' if definitivos and not restantes else 'Movidos a la Papelera.',
        }[accion]
