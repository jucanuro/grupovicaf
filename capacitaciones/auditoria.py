"""Bitácora del servidor (HU-LIMS-92): toda acción queda con actor, entidad, acción y cambios."""
from core import limites

from .models import EventoCapacitacion


def registrar(actor, accion, entidad, entidad_id=None, *, capacitacion=None, cambios=None, request=None):
    return EventoCapacitacion.objects.create(
        actor=actor if (actor is not None and getattr(actor, 'is_authenticated', False)) else None,
        accion=accion[:120], entidad=entidad, entidad_id=entidad_id, capacitacion=capacitacion,
        cambios=cambios or {}, ip=limites.ip_de(request) if request is not None else None,
    )


def diferencias(antes, despues):
    """{campo: [antes, después]} solo de lo que cambió (valores ya en texto)."""
    return {k: [str(antes.get(k, '')), str(v)] for k, v in despues.items() if str(antes.get(k, '')) != str(v)}
