"""Cambios de seguimiento de una conversación: responsable, estado, prioridad, plazo, etiquetas,
notas internas, tareas y vínculos con el LIMS.

Los usan las pantallas del correo web (views_seguimiento) y la API de la app móvil: una sola
copia de las reglas y de la bitácora. Quien llama ya validó el acceso con
`exigir_hilo(usuario, pk, GESTIONA)`. Los errores para mostrar salen como ValueError.
"""
from datetime import datetime, time

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from . import seguimiento as seg
from .cuentas import permite, roles_de
from .mensajeria import registrar_evento
from .models import AccesoCuenta, Asignacion, Etiqueta, EventoMensaje, NotaInterna, TareaCorreo, VinculoHilo
from .presentacion import nombre_usuario


def momento(texto):
    """Fecha y hora escritas (ISO, datetime-local o solo fecha) → datetime con zona, o None."""
    texto = (texto or '').strip()
    if not texto:
        return None
    valor = parse_datetime(texto)
    if valor is None:
        dia = parse_date(texto)
        if dia is None:
            return None
        valor = datetime.combine(dia, time(18, 0))
    return timezone.make_aware(valor) if timezone.is_naive(valor) else valor


def gestores(hilo):
    """Quienes gestionan o administran la cuenta del hilo (responsables posibles)."""
    return get_user_model().objects.filter(
        accesos_correo__cuenta=hilo.cuenta, accesos_correo__rol__in=[AccesoCuenta.GESTIONA, AccesoCuenta.ADMINISTRA],
    ).distinct()


def actualizar_seguimiento(hilo, usuario, datos):
    """Aplica solo las claves presentes en `datos` (dict o QueryDict):

    usuario ('' = nadie), estado, prioridad, vence_en (texto; '' = sin fecha), plazo='cuenta',
    recordatorio_en. Devuelve la Asignacion. ValueError si el responsable no gestiona la cuenta.
    """
    a, _ = Asignacion.objects.get_or_create(hilo=hilo)
    responsable_antes, prioridad_antes = a.asignado_a_id, a.prioridad

    if 'usuario' in datos:
        usuario_id = datos.get('usuario')
        if usuario_id:
            persona = gestores(hilo).filter(pk=usuario_id).first() if str(usuario_id).isdigit() else None
            if persona is None:
                raise ValueError('Esa persona no gestiona esta cuenta.')
            if a.asignado_a_id != persona.pk:
                a.asignado_a, a.asignado_por = persona, usuario
                registrar_evento(hilo, EventoMensaje.ASIGNO, usuario, a=nombre_usuario(persona))
        elif a.asignado_a_id:
            a.asignado_a = None
            registrar_evento(hilo, EventoMensaje.ASIGNO, usuario, a='(nadie)')

    if datos.get('estado') in dict(Asignacion.ESTADOS) and datos['estado'] != a.estado:
        a.estado = datos['estado']
        registrar_evento(hilo, EventoMensaje.ESTADO, usuario, a=a.get_estado_display())

    if datos.get('prioridad') in dict(Asignacion.PRIORIDADES) and datos['prioridad'] != a.prioridad:
        a.prioridad = datos['prioridad']
        registrar_evento(hilo, EventoMensaje.PRIORIDAD, usuario, a=a.get_prioridad_display())

    if 'vence_en' in datos:
        a.vence_en = momento(datos.get('vence_en'))
        registrar_evento(hilo, EventoMensaje.PLAZO, usuario, a=timezone.localtime(a.vence_en).strftime('%d/%m %H:%M') if a.vence_en else '(sin fecha)')
    elif datos.get('plazo') == 'cuenta':
        a.vence_en = seg.plazo_por_defecto(hilo.cuenta)
        registrar_evento(hilo, EventoMensaje.PLAZO, usuario, a=timezone.localtime(a.vence_en).strftime('%d/%m %H:%M'))

    if 'recordatorio_en' in datos:
        a.recordatorio_en = momento(datos.get('recordatorio_en'))

    # Al tomar un correo o subirlo a prioridad alta sin fecha, se le pone el plazo de la cuenta.
    tomado = a.asignado_a_id and a.asignado_a_id != responsable_antes
    subio_a_alta = a.prioridad == Asignacion.ALTA and prioridad_antes != Asignacion.ALTA
    if a.vence_en is None and a.abierta and (tomado or subio_a_alta):
        a.vence_en = seg.plazo_por_defecto(hilo.cuenta)
    a.save()
    return a


def poner_etiquetas(hilo, usuario, ids, nueva=''):
    """Reemplaza las etiquetas del hilo por `ids` (+ una `nueva` por nombre, que se crea si no existe)."""
    ids = [int(x) for x in ids if str(x).isdigit()]
    elegidas = list(Etiqueta.objects.filter(pk__in=ids))
    nueva = (nueva or '').strip()[:40]
    if nueva:
        etiqueta, _ = Etiqueta.objects.get_or_create(nombre__iexact=nueva, defaults={'nombre': nueva})
        elegidas.append(etiqueta)
    antes = set(hilo.etiquetas.values_list('nombre', flat=True))
    hilo.etiquetas.set(elegidas)
    despues = {e.nombre for e in elegidas}
    if antes != despues:
        registrar_evento(hilo, EventoMensaje.ETIQUETA, usuario, a=', '.join(sorted(despues)) or '(ninguna)')
    return elegidas


def crear_nota(hilo, usuario, texto):
    texto = (texto or '').strip()[:2000]
    if not texto:
        return None
    nota = NotaInterna.objects.create(hilo=hilo, autor=usuario, texto=texto)
    registrar_evento(hilo, EventoMensaje.NOTA, usuario)
    return nota


def borrar_nota(hilo, usuario, nota):
    """Solo quien la escribió o quien administra la cuenta."""
    if nota.autor_id != usuario.pk and not permite(roles_de(usuario).get(hilo.cuenta_id), 'administra'):
        raise PermissionDenied('Solo quien escribió la nota o quien administra la cuenta puede borrarla.')
    nota.delete()


def crear_tarea(hilo, usuario, titulo='', responsable_id=None, vence='', aviso_horas='24', prioridad=''):
    titulo = (titulo or '').strip()[:200] or (hilo.asunto or 'Tarea')[:200]
    responsable = gestores(hilo).filter(pk=responsable_id or 0).first() if str(responsable_id or '').isdigit() else None
    aviso = str(aviso_horas or '24')
    tarea = TareaCorreo.objects.create(
        hilo=hilo, titulo=titulo, responsable=responsable or usuario, vence_en=momento(vence),
        aviso_horas=int(aviso) if aviso.isdigit() else 24, creada_por=usuario,
        prioridad=prioridad if prioridad in dict(Asignacion.PRIORIDADES) else Asignacion.NORMAL,
    )
    registrar_evento(hilo, EventoMensaje.TAREA, usuario, a=titulo)
    return tarea


def marcar_tarea(tarea, hecha=None):
    """Hecha o pendiente (None = alternar, como el botón de la web)."""
    tarea.hecha = (not tarea.hecha) if hecha is None else bool(hecha)
    tarea.hecha_en = timezone.now() if tarea.hecha else None
    tarea.save(update_fields=['hecha', 'hecha_en'])
    return tarea


def vincular(hilo, usuario, tipo, codigo):
    """Vincula el hilo con una cotización, proyecto, solicitud o informe por su código."""
    if tipo not in dict(VinculoHilo.TIPOS):
        raise ValueError('Elige qué tipo de registro quieres vincular.')
    encontrado = seg.resolver_vinculo(tipo, codigo)
    if encontrado is None:
        raise ValueError('No encontramos ese código en el sistema. Revisa el número e inténtalo de nuevo.')
    objeto_id, codigo = encontrado
    vinculo, creado = VinculoHilo.objects.get_or_create(
        hilo=hilo, tipo=tipo, objeto_id=objeto_id, defaults={'codigo': codigo, 'creado_por': usuario},
    )
    if creado:
        registrar_evento(hilo, EventoMensaje.VINCULO, usuario, a=codigo)
    return vinculo
