"""Reglas del flujo de capacitaciones (HU-LIMS-81 a 90). Las vistas solo llaman aquí.

Todo cambio pasa por una transacción y deja su evento en la bitácora (auditoria.registrar).
"""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

from trabajadores.models import RolTrabajador, TrabajadorProfile

from . import archivos, auditoria, reglas
from .acceso import es_admin
from .avisos import avisar
from .middleware import URLCONF
from .models import (Capacitacion, ConfiguracionCapacitacion, Convocatoria, Evidencia, Examen, Opcion,
                     PerfilCapacitacion, Pregunta, Recuperacion, Reprogramacion, Respuesta, Resultado,
                     SolicitudReapertura)

ROL_SOLO_CAPACITACIONES = 'Personal (solo capacitaciones)'


class Conflicto(Exception):
    """Versión vieja, envío repetido o estado que ya cambió (la vista responde 409)."""


class NecesitaConfirmacion(Exception):
    """Editar un examen ya respondido archiva sus respuestas: hay que confirmarlo."""


class PlazoVencido(NecesitaConfirmacion):
    """Primer examen publicado cuando el plazo original ya venció: se publica con un plazo nuevo desde hoy
    (piloto: «El plazo original ya venció. ¿Publicar con un nuevo plazo…?»)."""


def enlace(nombre, *args):
    return reverse(nombre, args=args, urlconf=URLCONF)


def fecha_txt(fecha):
    return fecha.strftime('%d/%m/%Y') if fecha else '—'


def administradores():
    return [p for p in PerfilCapacitacion.objects.filter(activo=True).select_related('trabajador__user')
            if es_admin(p.user)]


# --- Personal (HU-LIMS-81) --------------------------------------------------------------------------------

def _username_libre(correo):
    base = slugify(correo.split('@')[0])[:120] or 'personal'
    nombre, n = base, 1
    while User.objects.filter(username=nombre).exists():
        n += 1
        nombre = f'{base}{n}'
    return nombre


@transaction.atomic
def alta_persona(*, nombre, correo, cargo='', area='', trabajador=None, actor=None, request=None):
    """Da de alta a una persona. Sin trabajador del LIMS, crea un usuario sin clave con un rol sin permisos
    (DP-LIMS-81): solo puede entrar a capacitaciones, con su código."""
    correo = correo.strip().lower()
    if PerfilCapacitacion.objects.filter(correo_acceso=correo).exists():
        raise ValidationError('Ese correo ya pertenece a otra persona.')
    if trabajador is None:
        rol, _ = RolTrabajador.objects.get_or_create(
            nombre=ROL_SOLO_CAPACITACIONES,
            defaults={'descripcion': 'Solo entra a capacitaciones con un código por correo. Sin permisos del LIMS.'})
        user = User(username=_username_libre(correo), email=correo, first_name=nombre[:150])
        user.set_unusable_password()
        user.save()
        trabajador = TrabajadorProfile.objects.create(user=user, rol=rol, nombre_completo=nombre,
                                                      correo_contacto=correo)
    elif hasattr(trabajador, 'perfil_capacitacion'):
        raise ValidationError('Esa persona ya está en el personal de capacitaciones.')
    perfil = PerfilCapacitacion.objects.create(trabajador=trabajador, correo_acceso=correo, cargo=cargo, area=area)
    auditoria.registrar(actor, 'Alta de personal', 'perfil', perfil.pk, request=request,
                        cambios={'nombre': ['', perfil.nombre], 'correo': ['', correo]})
    return perfil


@transaction.atomic
def editar_persona(perfil, *, correo, cargo, area, actor=None, request=None):
    correo = correo.strip().lower()
    if PerfilCapacitacion.objects.filter(correo_acceso=correo).exclude(pk=perfil.pk).exists():
        raise ValidationError('Ese correo ya pertenece a otra persona.')
    antes = {'correo': perfil.correo_acceso, 'cargo': perfil.cargo, 'area': perfil.area}
    perfil.correo_acceso, perfil.cargo, perfil.area = correo, cargo, area
    perfil.save()
    cambios = auditoria.diferencias(antes, {'correo': correo, 'cargo': cargo, 'area': area})
    if cambios:
        auditoria.registrar(actor, 'Edición de personal', 'perfil', perfil.pk, cambios=cambios, request=request)
    return perfil


@transaction.atomic
def cambiar_estado_persona(perfil, activo, *, actor=None, request=None):
    """Baja: conserva su historial, la quita de las capacitaciones aún no dictadas y anula sus códigos.
    Sus sesiones quedan sin efecto porque toda vista exige un perfil activo."""
    perfil.activo = activo
    perfil.fecha_baja = None if activo else reglas.hoy()
    perfil.save(update_fields=['activo', 'fecha_baja', 'actualizado'])
    if not activo:
        perfil.convocatorias.filter(capacitacion__estado=Capacitacion.PROGRAMADA).delete()
        perfil.codigos.filter(usado_en__isnull=True).update(anulado=True)
    auditoria.registrar(actor, 'Alta nuevamente' if activo else 'Baja de personal', 'perfil', perfil.pk,
                        request=request)


# --- Plan anual (HU-LIMS-82, 83) ------------------------------------------------------------------------------

def _avisar_convocado(conv):
    cap = conv.capacitacion
    avisar(conv.perfil, 'convocatoria', f'conv:{conv.pk}', capacitacion=cap,
           texto=f'{cap.tema} · {cap.cuando}', enlace=enlace('portal'))


# Lo que se puede corregir de una capacitación ya dictada o cancelada (pedido de RR. HH., 2026-12-22):
# los datos descriptivos. La convocatoria, la asistencia y las fechas quedan como se registraron.
CAMPOS_DATOS = ('tema', 'clasificacion', 'tipo', 'duracion_horas', 'capacitador_id', 'capacitador_externo')


@transaction.atomic
def guardar_capacitacion(cap, convocados, *, actor=None, request=None, origen=None):
    """Crea o edita y sincroniza la convocatoria. `convocados`: perfiles activos.

    Una capacitación ya ejecutada o cancelada solo cambia sus datos (CAMPOS_DATOS): se pasa `convocados=None`."""
    nueva = cap.pk is None
    anterior = None
    if not nueva:
        anterior = Capacitacion.objects.select_for_update().get(pk=cap.pk)
        if anterior.fecha_programada != cap.fecha_programada or anterior.hora_inicio != cap.hora_inicio:
            raise ValidationError('Para cambiar la fecha o la hora usa «Reprogramar» (pide el motivo).')
        if anterior.estado != Capacitacion.PROGRAMADA:
            if convocados is not None:
                raise ValidationError('La convocatoria de una capacitación ya dictada o cancelada no se cambia.')
            return _guardar_datos(cap, anterior, actor=actor, request=request)
    if nueva:
        cap.creado_por = actor
        cap.origen = origen
    cap.save()
    actuales = {c.perfil_id: c for c in cap.convocatorias.all()}
    deseados = {p.pk: p for p in convocados}
    for pk, conv in actuales.items():
        if pk not in deseados:
            conv.delete()
    for pk, perfil in deseados.items():
        if pk not in actuales:
            _avisar_convocado(Convocatoria.objects.create(capacitacion=cap, perfil=perfil))
    if cap.capacitador_id:
        avisar(cap.capacitador, 'capacitador', f'capacitador:{cap.pk}:{cap.capacitador_id}', capacitacion=cap,
               texto=f'{cap.tema} · {cap.cuando}', enlace=enlace('portal'))
    auditoria.registrar(actor, 'Capacitación creada' if nueva else 'Capacitación editada', 'capacitacion', cap.pk,
                        capacitacion=cap, request=request,
                        cambios={'convocados': ['', str(len(deseados))], 'tema': ['', cap.tema]})
    from . import agenda
    agenda.sincronizar(cap, actor)
    return cap


def _guardar_datos(cap, anterior, *, actor=None, request=None):
    antes = {c: getattr(anterior, c) for c in CAMPOS_DATOS}
    despues = {c: getattr(cap, c) for c in CAMPOS_DATOS}
    cambios = auditoria.diferencias(antes, despues)
    if not cambios:
        return anterior
    for campo, valor in despues.items():
        setattr(anterior, campo, valor)
    anterior.save(update_fields=[c for c in CAMPOS_DATOS] + ['actualizado'])
    if anterior.capacitador_id and 'capacitador_id' in cambios:
        avisar(anterior.capacitador, 'capacitador', f'capacitador:{anterior.pk}:{anterior.capacitador_id}',
               capacitacion=anterior, texto=f'{anterior.tema} · {anterior.cuando}', enlace=enlace('portal'))
    auditoria.registrar(actor, 'Capacitación editada', 'capacitacion', anterior.pk, capacitacion=anterior,
                        request=request, cambios=cambios)
    from . import agenda
    agenda.sincronizar(anterior, actor)
    return anterior


def motivo_no_eliminable(cap):
    """Por qué no se puede eliminar, o '' si se puede (Decisión Gerente 2026-12-23: lo que tiene evidencias queda;
    solo se anula). Se elimina únicamente lo creado por error: programada o cancelada, sin evidencias ni examen."""
    if cap.estado == Capacitacion.EJECUTADA:
        return 'Ya se dictó: su asistencia, fotos y registro firmado son evidencia (ISO 17025).'
    if cap.evidencias.exists():
        return 'Tiene evidencias subidas.'
    if cap.examenes.exists():
        return 'Tiene un examen preparado.'
    return ''


def se_puede_eliminar(cap):
    return not motivo_no_eliminable(cap)


@transaction.atomic
def eliminar(cap, *, motivo, actor=None, request=None):
    """Borra una capacitación creada por error (programada o cancelada, sin evidencias ni examen) con su
    convocatoria, avisos y actividad de la Agenda. La bitácora (EventoCapacitacion) guarda qué se borró y por qué."""
    cap = Capacitacion.objects.select_for_update().get(pk=cap.pk)
    razon = motivo_no_eliminable(cap)
    if razon:
        raise ValidationError(f'No se puede eliminar. {razon} Si ya no va, cancélala: se conserva todo.')
    motivo = (motivo or '').strip()
    if not motivo:
        raise ValidationError('Indica por qué se elimina.')
    rutas = list(cap.evidencias.values_list('archivo', flat=True))
    resumen = {'tema': [cap.tema, ''], 'fecha': [str(cap.fecha), ''], 'estado': [cap.get_estado_display(), ''],
               'convocados': [str(cap.convocatorias.count()), ''], 'evidencias': [str(len(rutas)), ''],
               'motivo': ['', motivo]}
    from . import agenda
    act = agenda.actividad_de(cap)
    if act is not None:
        act.delete()
    pk = cap.pk
    cap.eventos.update(capacitacion=None)
    cap.delete()
    auditoria.registrar(actor, 'Capacitación eliminada', 'capacitacion', pk, request=request, cambios=resumen)
    transaction.on_commit(lambda: archivos.borrar(rutas))


def agregar_fotos(cap, fotos, *, actor=None, request=None):
    """Más fotos de la sesión después de registrar la ejecución (no hay tope fijo, solo MAX_FOTOS por envío)."""
    if cap.estado != Capacitacion.EJECUTADA:
        raise ValidationError('Primero registra la ejecución.')
    if not fotos:
        raise ValidationError('Elige al menos una foto.')
    for foto in fotos:
        archivos.validar(foto, solo_imagen=True)
    with transaction.atomic():
        for foto in fotos:
            archivos.guardar(foto, cap, Evidencia.FOTO_SESION, actor)
        auditoria.registrar(actor, 'Fotos de la sesión agregadas', 'capacitacion', cap.pk, capacitacion=cap,
                            request=request, cambios={'fotos': ['', str(len(fotos))]})


@transaction.atomic
def quitar_foto(ev, *, actor=None, request=None):
    """Quita una foto de la sesión; siempre queda al menos una como evidencia."""
    ev = Evidencia.objects.select_for_update().get(pk=ev.pk)
    if ev.tipo != Evidencia.FOTO_SESION:
        raise ValidationError('Solo se quitan fotos de la sesión.')
    if Evidencia.objects.filter(capacitacion=ev.capacitacion_id, tipo=Evidencia.FOTO_SESION).count() <= 1:
        raise ValidationError('Debe quedar al menos una foto de la sesión.')
    ruta, cap = ev.archivo, ev.capacitacion
    auditoria.registrar(actor, 'Foto de la sesión quitada', 'evidencia', ev.pk, capacitacion=cap, request=request,
                        cambios={'archivo': [ev.nombre, ''], 'sha256': [ev.sha256, '']})
    ev.delete()
    transaction.on_commit(lambda: archivos.borrar([ruta]))


# Otras evidencias (registro firmado, examen del capacitador, recuperación): el capacitador solo las sube; corregirlas
# es de RR. HH. (pedido del Gerente 2026-12-23). Nada se borra: el archivo anterior se conserva en el almacén y la
# bitácora guarda qué había, qué quedó y por qué.
TIPOS_INTERCAMBIABLES = (Evidencia.REGISTRO_FIRMADO, Evidencia.EXAMEN_CAPACITADOR)


@transaction.atomic
def corregir_evidencia(ev, *, motivo, archivo=None, tipo=None, actor=None, request=None):
    ev = Evidencia.objects.select_for_update().select_related('capacitacion').get(pk=ev.pk)
    if ev.tipo == Evidencia.FOTO_SESION:
        raise ValidationError('Las fotos de la sesión se agregan o se quitan en su galería.')
    motivo = (motivo or '').strip()
    if not motivo:
        raise ValidationError('Indica por qué se corrige la evidencia.')
    tipo = tipo or ev.tipo
    if tipo != ev.tipo and not (ev.tipo in TIPOS_INTERCAMBIABLES and tipo in TIPOS_INTERCAMBIABLES):
        raise ValidationError('Ese cambio de tipo no está permitido.')
    if tipo == ev.tipo and not archivo:
        raise ValidationError('Elige el archivo nuevo o cambia el tipo.')
    cambios = {'motivo': ['', motivo]}
    if tipo != ev.tipo:
        cambios['tipo'] = [ev.get_tipo_display(), dict(Evidencia.TIPOS)[tipo]]
        ev.tipo = tipo
    if archivo:
        nuevo = archivos.almacenar(archivo, ev.capacitacion, ev.tipo)
        cambios.update({'archivo': [ev.nombre, nuevo['nombre']], 'sha256': [ev.sha256, nuevo['sha256']],
                        'ruta_anterior': [ev.archivo, '']})
        for k, v in nuevo.items():
            setattr(ev, k, v)
        ev.subido_por = actor if getattr(actor, 'is_authenticated', False) else ev.subido_por
    ev.save()
    auditoria.registrar(actor, f'Evidencia corregida: {ev.get_tipo_display()}', 'evidencia', ev.pk,
                        capacitacion=ev.capacitacion, request=request, cambios=cambios)
    return ev


@transaction.atomic
def reprogramar(cap, *, fecha_nueva, categoria, motivo, detalle='', hora_nueva=None, actor=None, request=None):
    cap = Capacitacion.objects.select_for_update().get(pk=cap.pk)
    if cap.estado != Capacitacion.PROGRAMADA:
        raise ValidationError('Solo se reprograma una capacitación programada.')
    hora_nueva = hora_nueva or cap.hora_inicio
    if fecha_nueva == cap.fecha_programada and hora_nueva == cap.hora_inicio:
        raise ValidationError('La fecha y la hora nuevas son iguales a las actuales.')
    if not motivo.strip():
        raise ValidationError('Indica el motivo.')
    antes = cap.cuando
    rep = Reprogramacion.objects.create(capacitacion=cap, fecha_anterior=cap.fecha_programada, fecha_nueva=fecha_nueva,
                                        hora_anterior=cap.hora_inicio, hora_nueva=hora_nueva,
                                        categoria=categoria, motivo=motivo.strip(), detalle=detalle.strip(),
                                        actor=actor)
    cap.fecha_programada, cap.hora_inicio = fecha_nueva, hora_nueva
    cap.save(update_fields=['fecha_programada', 'hora_inicio', 'actualizado'])
    from . import agenda
    agenda.sincronizar(cap, actor)
    texto = f'{cap.tema}: del {antes} al {cap.cuando}'
    personas = [c.perfil for c in cap.convocatorias.select_related('perfil__trabajador')]
    if cap.capacitador_id:
        personas.append(cap.capacitador)
    for perfil in {p.pk: p for p in personas}.values():
        avisar(perfil, 'reprogramacion', f'reprog:{rep.pk}:{perfil.pk}', capacitacion=cap, texto=texto,
               enlace=enlace('portal'))
    auditoria.registrar(actor, 'Reprogramación', 'capacitacion', cap.pk, capacitacion=cap, request=request,
                        cambios={'fecha': [antes, cap.cuando], 'motivo': ['', rep.motivo],
                                 'categoria': ['', rep.get_categoria_display()]})
    return rep


@transaction.atomic
def definir_hora(cap, hora, *, actor=None, request=None):
    """La hora se pone después de programar (el plan anual solo lleva la fecha). No es una reprogramación."""
    cap = Capacitacion.objects.select_for_update().get(pk=cap.pk)
    if cap.estado != Capacitacion.PROGRAMADA:
        raise ValidationError('Solo se define la hora de una capacitación programada.')
    anterior = cap.hora_inicio
    cap.hora_inicio = hora
    cap.save(update_fields=['hora_inicio', 'actualizado'])
    from . import agenda
    agenda.sincronizar(cap, actor)
    texto = f'{cap.tema} · {cap.cuando}'
    personas = [c.perfil for c in cap.convocatorias.select_related('perfil__trabajador')]
    if cap.capacitador_id:
        personas.append(cap.capacitador)
    for perfil in {p.pk: p for p in personas}.values():
        avisar(perfil, 'hora_definida', f'hora:{cap.pk}:{hora}:{perfil.pk}', capacitacion=cap, texto=texto,
               enlace=enlace('portal'))
    auditoria.registrar(actor, 'Hora definida', 'capacitacion', cap.pk, capacitacion=cap, request=request,
                        cambios={'hora': [f'{anterior:%H:%M}' if anterior else '', f'{hora:%H:%M}']})
    return cap


@transaction.atomic
def cancelar(cap, *, motivo, actor=None, request=None):
    cap = Capacitacion.objects.select_for_update().get(pk=cap.pk)
    if cap.estado != Capacitacion.PROGRAMADA:
        raise ValidationError('Solo se cancela una capacitación programada.')
    cap.estado = Capacitacion.CANCELADA
    cap.save(update_fields=['estado', 'actualizado'])
    for conv in cap.convocatorias.select_related('perfil__trabajador'):
        avisar(conv.perfil, 'cancelacion', f'cancel:{cap.pk}:{conv.perfil_id}', capacitacion=cap, texto=cap.tema,
               enlace=enlace('portal'))
    auditoria.registrar(actor, 'Capacitación cancelada', 'capacitacion', cap.pk, capacitacion=cap,
                        request=request, cambios={'motivo': ['', motivo]})
    from . import agenda
    agenda.sincronizar(cap, actor)


# --- Ejecución (HU-LIMS-84, 85) ------------------------------------------------------------------------------

@transaction.atomic
def registrar_ejecucion(cap, *, fecha_real, asistentes, fotos, registro, actor=None, request=None):
    """Asistencia original: convocados que vinieron = sí, que no vinieron = no (inasistencia pendiente);
    quien vino sin estar convocado queda como adicional. Nadie no convocado pasa a ausente."""
    cap = Capacitacion.objects.select_for_update().get(pk=cap.pk)
    if cap.estado != Capacitacion.PROGRAMADA:
        raise Conflicto('La ejecución ya fue registrada.')
    if fecha_real > reglas.hoy():
        raise ValidationError('La fecha real no puede ser futura.')
    if not asistentes:
        raise ValidationError('Marca al menos un asistente.')
    if not fotos:
        raise ValidationError('Sube al menos una foto de la sesión.')
    for foto in fotos:
        archivos.validar(foto, solo_imagen=True)
    archivos.validar(registro)
    presentes = {p.pk for p in asistentes}
    for conv in cap.convocatorias.select_for_update():
        conv.asistio = conv.perfil_id in presentes
        conv.save(update_fields=['asistio'])
        if not conv.asistio:
            Recuperacion.objects.get_or_create(convocatoria=conv)
    ya = set(cap.convocatorias.values_list('perfil_id', flat=True))
    for perfil in asistentes:
        if perfil.pk not in ya:
            Convocatoria.objects.create(capacitacion=cap, perfil=perfil, convocado=False, asistio=True)
    for foto in fotos:
        archivos.guardar(foto, cap, Evidencia.FOTO_SESION, actor)
    archivos.guardar(registro, cap, Evidencia.REGISTRO_FIRMADO, actor)
    cap.fecha_real = fecha_real
    cap.estado = Capacitacion.EJECUTADA
    cap.save(update_fields=['fecha_real', 'estado', 'actualizado'])
    for admin in administradores():
        avisar(admin, 'ejecucion_registrada', f'ejecutada:{cap.pk}:{admin.pk}', capacitacion=cap,
               texto=f'{cap.tema} · {fecha_txt(fecha_real)}', enlace=enlace('capacitacion', cap.pk))
    if cap.capacitador_id and not cap.examenes.filter(Examen.ENTREGADO).exists():
        avisar(cap.capacitador, 'examen_por_entregar', f'examen_por_entregar:{cap.pk}', capacitacion=cap,
               texto=cap.tema, enlace=enlace('portal'), correo=False)
    auditoria.registrar(actor, 'Registro de ejecución', 'capacitacion', cap.pk, capacitacion=cap, request=request,
                        cambios={'fecha_real': ['', str(fecha_real)], 'asistentes': ['', str(len(presentes))],
                                 'fotos': ['', str(len(fotos))]})
    from . import agenda
    agenda.sincronizar(cap, actor)
    return cap


@transaction.atomic
def entregar_examen(cap, archivo, *, actor=None, request=None):
    if cap.estado != Capacitacion.EJECUTADA:
        raise ValidationError('Primero registra la ejecución.')
    ev = archivos.guardar(archivo, cap, Evidencia.EXAMEN_CAPACITADOR, actor)
    for admin in administradores():
        avisar(admin, 'examen_entregado', f'examen_entregado:{ev.pk}:{admin.pk}', capacitacion=cap, texto=cap.tema,
               enlace=enlace('capacitacion', cap.pk))
    auditoria.registrar(actor, 'Entrega de examen', 'evidencia', ev.pk, capacitacion=cap, request=request)
    return ev


@transaction.atomic
def actualizar_recuperacion(rec, *, datos, archivo=None, actor=None, request=None):
    """RR. HH. (o el responsable, para confirmar) actualiza la recuperación. La falta original no cambia."""
    rec = Recuperacion.objects.select_for_update().select_related('convocatoria__capacitacion',
                                                                  'convocatoria__perfil').get(pk=rec.pk)
    cap, perfil = rec.convocatoria.capacitacion, rec.convocatoria.perfil
    antes = {k: getattr(rec, k) for k in datos}
    responsable_antes = rec.responsable_id
    for k, v in datos.items():
        setattr(rec, k, v)
    if archivo:
        rec.evidencia = archivos.guardar(archivo, cap, Evidencia.RECUPERACION, actor)
    if rec.estado == Recuperacion.RECUPERADA:
        if not rec.fecha_efectiva:
            raise ValidationError('Indica la fecha en que se recuperó.')
        if rec.fecha_efectiva > reglas.hoy():
            raise ValidationError('La fecha de recuperación no puede ser futura.')
        if not (rec.evidencia_id or rec.recurso_url):
            raise ValidationError('Adjunta la evidencia de la recuperación o el enlace del material.')
    rec.save()
    if rec.responsable_id and rec.responsable_id != responsable_antes:
        avisar(rec.responsable, 'recuperacion_a_cargo', f'rec_cargo:{rec.pk}:{rec.responsable_id}', capacitacion=cap,
               texto=f'{perfil.nombre} · {cap.tema}', enlace=enlace('portal'))
    if rec.estado == Recuperacion.PROGRAMADA:
        avisar(perfil, 'recuperacion', f'rec:{rec.pk}:{rec.fecha_prevista}', capacitacion=cap,
               texto=f'{cap.tema} · {rec.get_modalidad_display() or "Por definir"} · {fecha_txt(rec.fecha_prevista)}',
               enlace=enlace('portal'))
    cambios = auditoria.diferencias({k: v for k, v in antes.items()}, {k: getattr(rec, k) for k in datos})
    auditoria.registrar(actor, 'Recuperación actualizada', 'recuperacion', rec.pk, capacitacion=cap,
                        request=request, cambios={'persona': ['', perfil.nombre], **cambios})
    if rec.estado == Recuperacion.RECUPERADA:
        avisar_ventanas(capacitacion=cap)
    return rec


# --- Examen (HU-LIMS-86) ---------------------------------------------------------------------------------------

def _validar_preguntas(preguntas, completo):
    if completo and len(preguntas) != reglas.PREGUNTAS:
        raise ValidationError(f'El examen debe tener exactamente {reglas.PREGUNTAS} preguntas.')
    for i, p in enumerate(preguntas, 1):
        if not completo:
            continue
        if not p['texto'].strip():
            raise ValidationError(f'La pregunta {i} no tiene enunciado.')
        if p['tipo'] == Pregunta.CORTA:
            if not p.get('respuesta_corta', '').strip():
                raise ValidationError(f'La pregunta {i} no tiene respuesta esperada.')
        else:
            opciones = [o for o in p['opciones'] if o['texto'].strip()]
            if len(opciones) < 2:
                raise ValidationError(f'La pregunta {i} necesita al menos 2 alternativas.')
            if sum(1 for o in opciones if o['correcta']) != 1:
                raise ValidationError(f'Marca una sola respuesta correcta en la pregunta {i}.')
            textos = [reglas.normalizar(o['texto']) for o in opciones]
            if len(set(textos)) != len(textos):
                raise ValidationError(f'La pregunta {i} tiene alternativas repetidas.')


def _escribir(examen, preguntas):
    examen.preguntas.all().delete()
    for i, p in enumerate(preguntas, 1):
        if not p['texto'].strip():
            continue
        pregunta = Pregunta.objects.create(examen=examen, orden=i, tipo=p['tipo'], texto=p['texto'].strip(),
                                           respuesta_corta=p.get('respuesta_corta', '').strip())
        if p['tipo'] == Pregunta.VF:
            correcta = next((o['texto'] for o in p['opciones'] if o['correcta']), '')
            opciones = [{'texto': 'Verdadero', 'correcta': correcta == 'Verdadero'},
                        {'texto': 'Falso', 'correcta': correcta == 'Falso'}]
        elif p['tipo'] == Pregunta.ALTERNATIVAS:
            opciones = [o for o in p['opciones'] if o['texto'].strip()]
        else:
            opciones = []
        for j, o in enumerate(opciones, 1):
            Opcion.objects.create(pregunta=pregunta, orden=j, texto=o['texto'].strip()[:500], correcta=o['correcta'])


@transaction.atomic
def guardar_examen(cap, preguntas, *, publicar, confirmar=False, actor=None, request=None, entregado=True):
    """Guarda el borrador o publica. Si el examen vigente ya tiene respuestas, editarlo crea una versión nueva
    (con confirmación); al publicarla se archiva la anterior, sus respuestas dejan de contar y esas personas
    vuelven a quedar pendientes con una ventana nueva desde hoy."""
    cap = Capacitacion.objects.select_for_update().get(pk=cap.pk)
    if cap.estado == Capacitacion.CANCELADA:
        raise ValidationError('La capacitación está cancelada.')
    if publicar and cap.estado != Capacitacion.EJECUTADA:
        # Piloto: el borrador se prepara antes; se publica tras confirmar la ejecución y los asistentes.
        raise ValidationError('Podrás publicar después de registrar la ejecución. Guarda el borrador por ahora.')
    _validar_preguntas(preguntas, completo=publicar)
    vigente = cap.examenes.filter(estado=Examen.PUBLICADO).first()
    borrador = cap.examenes.filter(estado=Examen.BORRADOR).order_by('-version').first()
    respondido = vigente is not None and vigente.resultados.filter(anulado=False).exists()
    if borrador:
        destino = borrador
    elif vigente and not respondido:
        destino = vigente
    elif vigente:
        if not confirmar:
            raise NecesitaConfirmacion()
        destino = Examen.objects.create(capacitacion=cap, version=vigente.version + 1, creado_por=actor)
    else:
        ultima = cap.examenes.order_by('-version').first()
        destino = Examen.objects.create(capacitacion=cap, version=(ultima.version + 1) if ultima else 1,
                                        creado_por=actor)
    if destino.estado == Examen.BORRADOR and vigente and respondido and publicar and not confirmar:
        raise NecesitaConfirmacion()
    hoy = reglas.hoy()
    reabrir = []
    if publicar:
        if not cap.examenes.exclude(estado=Examen.BORRADOR).exists():
            # Primer examen: las reglas vigentes se copian aquí y ya no cambian (piloto: Configuración).
            cfg = ConfiguracionCapacitacion.actual()
            for campo in ('peso_reaccion', 'umbral', 'meses_espera', 'dias_ventana'):
                setattr(cap, campo, getattr(cfg, campo))
            cap.save(update_fields=['peso_reaccion', 'umbral', 'meses_espera', 'dias_ventana', 'actualizado'])
            reabrir = [c for c in elegibles(cap) if _ventana(c)[1] < hoy]
            if reabrir and not confirmar:
                raise PlazoVencido()
        elif vigente and vigente.pk != destino.pk:
            # Nueva versión: si la evaluación ya había abierto, todos tienen un plazo nuevo desde hoy.
            reabrir = [c for c in elegibles(cap) if _ventana(c)[0] <= hoy]
    _escribir(destino, preguntas)
    if entregado and destino.entregado_en is None:
        destino.entregado_en = timezone.now()
        destino.save(update_fields=['entregado_en'])
    accion = 'Examen guardado como borrador'
    if publicar:
        for conv in reabrir:
            conv.reabierta_desde = hoy
            conv.save(update_fields=['reabierta_desde'])
        afectados = []
        if vigente and vigente.pk != destino.pk:
            anulados = vigente.resultados.filter(anulado=False)
            afectados = list(anulados.values_list('convocatoria_id', flat=True))
            anulados.update(anulado=True)
            vigente.estado = Examen.ARCHIVADO
            vigente.save(update_fields=['estado'])
        destino.estado = Examen.PUBLICADO
        destino.publicado_en = timezone.now()
        destino.save(update_fields=['estado', 'publicado_en'])
        for conv in Convocatoria.objects.filter(pk__in=afectados).select_related('perfil__trabajador'):
            conv.reabierta_desde = hoy
            conv.save(update_fields=['reabierta_desde'])
            avisar(conv.perfil, 'nueva_version', f'version:{destino.pk}:{conv.pk}', capacitacion=cap, texto=cap.tema,
                   enlace=enlace('portal'))
        accion = f'Examen publicado (versión {destino.version})'
        if afectados:
            accion += f' · {len(afectados)} respuestas archivadas'
    auditoria.registrar(actor, accion, 'examen', destino.pk, capacitacion=cap, request=request)
    if publicar:
        transaction.on_commit(lambda: avisar_ventanas(capacitacion=cap))
    return destino


@transaction.atomic
def armar_examen_capacitador(cap, preguntas, *, entregar, actor=None, request=None):
    """El capacitador arma el examen en línea (como el piloto: «Crear examen en línea»). Queda como borrador
    hasta que RR. HH. lo revisa y publica; «Entregar» exige las preguntas completas y avisa a RR. HH."""
    cap = Capacitacion.objects.select_for_update().get(pk=cap.pk)
    if cap.estado == Capacitacion.CANCELADA:
        raise ValidationError('La capacitación está cancelada.')
    if cap.examenes.filter(estado=Examen.PUBLICADO).exists():
        raise ValidationError('RR. HH. ya publicó el examen. Si hace falta cambiarlo, pídeselo a RR. HH.')
    if entregar:
        if cap.estado != Capacitacion.EJECUTADA:
            raise ValidationError('Primero registra la ejecución. Puedes guardar el borrador por ahora.')
        _validar_preguntas(preguntas, completo=True)
    examen = guardar_examen(cap, preguntas, publicar=False, actor=actor, request=request, entregado=False)
    if entregar:
        primera = examen.entregado_en is None
        examen.entregado_en = timezone.now()
        examen.save(update_fields=['entregado_en'])
        if primera:
            for admin in administradores():
                avisar(admin, 'examen_entregado', f'examen_linea:{examen.pk}:{admin.pk}', capacitacion=cap,
                       texto=f'{cap.tema} · armado en línea', enlace=enlace('examen', cap.pk))
        auditoria.registrar(actor, 'Entrega de examen en línea', 'examen', examen.pk, capacitacion=cap,
                            request=request)
    return examen


def preguntas_de(examen):
    """Lista editable (para el formulario) a partir de un examen guardado."""
    salida = []
    for p in examen.preguntas.prefetch_related('opciones'):
        salida.append({'tipo': p.tipo, 'texto': p.texto, 'respuesta_corta': p.respuesta_corta,
                       'opciones': [{'texto': o.texto, 'correcta': o.correcta} for o in p.opciones.all()]})
    return salida


# --- Situación de cada persona y examen (HU-LIMS-87, 88) ---------------------------------------------------

SIN_EXAMEN, NO_APLICA, ESPERANDO, ABIERTA, VENCIDA, RESPONDIDA = (
    'sin_examen', 'no_aplica', 'esperando', 'abierta', 'vencida', 'respondida')


def elegibles(cap):
    """Quienes rinden la evaluación: asistieron o ya recuperaron (piloto: `ids`)."""
    return [c for c in cap.convocatorias.select_related('recuperacion', 'perfil__trabajador') if fecha_base(c)]


def _ventana(conv):
    cap = conv.capacitacion
    return reglas.ventana(fecha_base(conv), meses=cap.meses_espera, dias=cap.dias_ventana, desde=conv.reabierta_desde)


def fecha_base(conv):
    if conv.asistio and conv.capacitacion.fecha_real:
        return conv.capacitacion.fecha_real
    rec = getattr(conv, 'recuperacion', None)
    if rec is not None and rec.estado == Recuperacion.RECUPERADA:
        return rec.fecha_efectiva
    return None


def situacion(conv, examen=None, hoy=None):
    """Estado de la evaluación de una persona. Todo cálculo de plazo pasa por aquí."""
    hoy = hoy or reglas.hoy()
    cap = conv.capacitacion
    examen = examen if examen is not None else cap.examen_vigente()
    info = {'conv': conv, 'examen': examen, 'inicio': None, 'fin': None, 'resultado': None, 'reapertura': None}
    base = fecha_base(conv)
    if base is None:
        info['estado'] = NO_APLICA
        return info
    info['inicio'], info['fin'] = reglas.ventana(base, meses=cap.meses_espera, dias=cap.dias_ventana,
                                                 desde=conv.reabierta_desde)
    if examen is None:
        info['estado'] = SIN_EXAMEN
        return info
    info['resultado'] = conv.resultados.filter(examen=examen).first()
    if info['resultado']:
        info['estado'] = RESPONDIDA
    elif hoy < info['inicio']:
        info['estado'] = ESPERANDO
    elif hoy <= info['fin']:
        info['estado'] = ABIERTA
    else:
        info['estado'] = VENCIDA
        info['reapertura'] = conv.reaperturas.filter(examen=examen).first()
    return info


@transaction.atomic
def enviar_respuestas(conv, *, version, reaccion, respuestas, implementacion, request=None):
    """La nota la calcula el servidor; un solo envío por persona y versión."""
    conv = Convocatoria.objects.select_for_update().select_related('capacitacion', 'perfil__trabajador__user').get(
        pk=conv.pk)
    info = situacion(conv)
    examen = info['examen']
    if examen is None or examen.version != version:
        raise Conflicto('El examen cambió. Vuelve a abrirlo.')
    if info['estado'] == RESPONDIDA:
        raise Conflicto('Ya enviaste esta evaluación.')
    if info['estado'] != ABIERTA:
        raise ValidationError('La evaluación no está abierta.')
    if len(reaccion) != 5 or any(not isinstance(n, int) or n < 1 or n > 5 for n in reaccion):
        raise ValidationError('Responde las 5 preguntas de reacción (1 a 5).')
    implementacion = (implementacion or '').strip()
    if not implementacion or len(implementacion) > 3000:
        raise ValidationError('Cuenta cómo aplicarás lo aprendido (hasta 3000 caracteres).')
    preguntas = list(examen.preguntas.prefetch_related('opciones'))
    filas, aciertos = [], 0
    for p in preguntas:
        valor = (respuestas.get(str(p.pk)) or '').strip()
        if not valor or len(valor) > 1000:
            raise ValidationError(f'Falta responder la pregunta {p.orden}.')
        if p.tipo == Pregunta.CORTA:
            correcta = reglas.normalizar(valor) == reglas.normalizar(p.respuesta_corta)
        else:
            opcion = next((o for o in p.opciones.all() if str(o.pk) == valor), None)
            if opcion is None:
                raise ValidationError(f'Respuesta no válida en la pregunta {p.orden}.')
            correcta = opcion.correcta
        aciertos += correcta
        filas.append((p, valor, correcta))
    cap = conv.capacitacion
    nota = reglas.nota(reaccion, aciertos, cap.peso_reaccion)
    try:
        with transaction.atomic():
            resultado = Resultado.objects.create(convocatoria=conv, examen=examen, reaccion=reaccion,
                                                 aciertos=aciertos, nota=nota, eficaz=nota >= cap.umbral,
                                                 implementacion=implementacion)
    except IntegrityError:
        raise Conflicto('Ya enviaste esta evaluación.')
    Respuesta.objects.bulk_create([Respuesta(resultado=resultado, pregunta=p, valor=v, correcta=c)
                                   for p, v, c in filas])
    avisar(conv.perfil, 'resultado', f'resultado:{resultado.pk}', capacitacion=cap, texto=cap.tema,
           enlace=enlace('portal'), correo=False)
    auditoria.registrar(conv.perfil.user, 'Evaluación enviada', 'resultado', resultado.pk, capacitacion=cap,
                        request=request, cambios={'version': ['', str(examen.version)], 'nota': ['', str(nota)]})
    return resultado


@transaction.atomic
def solicitar_reapertura(conv, *, request=None):
    info = situacion(conv)
    if info['estado'] != VENCIDA:
        raise ValidationError('Solo se pide reapertura de una evaluación vencida.')
    try:
        with transaction.atomic():
            sol = SolicitudReapertura.objects.create(convocatoria=conv, examen=info['examen'])
    except IntegrityError:
        raise Conflicto('Ya pediste la reapertura.')
    cap = conv.capacitacion
    for admin in administradores():
        avisar(admin, 'reapertura_solicitada', f'reap:{sol.pk}:{admin.pk}', capacitacion=cap,
               texto=f'{conv.perfil.nombre} · {cap.tema}', enlace=enlace('capacitacion', cap.pk))
    auditoria.registrar(conv.perfil.user, 'Solicitud de reapertura', 'reapertura', sol.pk, capacitacion=cap,
                        request=request)
    return sol


@transaction.atomic
def resolver_reapertura(sol, aprobar, *, actor=None, request=None):
    sol = SolicitudReapertura.objects.select_for_update().select_related(
        'convocatoria__capacitacion', 'convocatoria__perfil__trabajador').get(pk=sol.pk)
    if sol.estado != SolicitudReapertura.PENDIENTE:
        raise Conflicto('La solicitud ya fue resuelta.')
    conv, cap = sol.convocatoria, sol.convocatoria.capacitacion
    sol.estado = SolicitudReapertura.APROBADA if aprobar else SolicitudReapertura.RECHAZADA
    sol.resuelta_por, sol.resuelta_en = actor, timezone.now()
    sol.save()
    if aprobar:
        conv.reabierta_desde = reglas.hoy()
        conv.save(update_fields=['reabierta_desde'])
        _, fin = reglas.ventana(fecha_base(conv), meses=cap.meses_espera, dias=cap.dias_ventana,
                                desde=conv.reabierta_desde)
        avisar(conv.perfil, 'reapertura_aprobada', f'reap_ok:{sol.pk}', capacitacion=cap,
               texto=f'{cap.tema} · hasta el {fecha_txt(fin)}', enlace=enlace('portal'))
    else:
        avisar(conv.perfil, 'reapertura_rechazada', f'reap_no:{sol.pk}', capacitacion=cap, texto=cap.tema,
               enlace=enlace('portal'))
    auditoria.registrar(actor, 'Reapertura aprobada' if aprobar else 'Reapertura rechazada', 'reapertura', sol.pk,
                        capacitacion=cap, request=request, cambios={'persona': ['', conv.perfil.nombre]})


@transaction.atomic
def ampliar_plazo(conv, desde, *, actor=None, request=None):
    """Ampliación individual sin pedido: la ventana empieza `desde` y dura los mismos días."""
    if desde < reglas.hoy():
        raise ValidationError('La nueva apertura no puede ser anterior a hoy.')
    anterior = conv.reabierta_desde
    conv.reabierta_desde = desde
    conv.save(update_fields=['reabierta_desde'])
    cap = conv.capacitacion
    auditoria.registrar(actor, 'Plazo ampliado', 'convocatoria', conv.pk, capacitacion=cap, request=request,
                        cambios={'persona': ['', conv.perfil.nombre], 'apertura': [str(anterior or ''), str(desde)]})
    avisar_ventanas(capacitacion=cap)


@transaction.atomic
def reabrir_vencidas(cap, *, actor=None, request=None):
    """«Reabrir por N días» del piloto: a todos los que no respondieron y tienen el plazo vencido, un plazo nuevo
    desde hoy. Las notas registradas se conservan; las solicitudes pendientes quedan aprobadas."""
    examen = cap.examen_vigente()
    if examen is None:
        raise ValidationError('La capacitación no tiene examen publicado.')
    hoy = reglas.hoy()
    vencidas = [c for c in elegibles(cap) if situacion(c, examen, hoy)['estado'] == VENCIDA]
    if not vencidas:
        raise ValidationError('No hay evaluaciones vencidas sin responder.')
    for conv in vencidas:
        conv.reabierta_desde = hoy
        conv.save(update_fields=['reabierta_desde'])
    SolicitudReapertura.objects.filter(convocatoria__capacitacion=cap, estado=SolicitudReapertura.PENDIENTE).update(
        estado=SolicitudReapertura.APROBADA, resuelta_por=actor, resuelta_en=timezone.now())
    auditoria.registrar(actor, 'Reapertura', 'capacitacion', cap.pk, capacitacion=cap, request=request,
                        cambios={'personas': ['', str(len(vencidas))], 'desde': ['', str(hoy)]})
    transaction.on_commit(lambda: avisar_ventanas(capacitacion=cap))
    return len(vencidas)


@transaction.atomic
def registrar_retroalimentacion(resultado, texto, *, actor=None, request=None):
    """Seguimiento individual de quien quedó bajo el umbral (piloto: «Por retroalimentar»)."""
    resultado = Resultado.objects.select_for_update().select_related(
        'convocatoria__perfil__trabajador', 'convocatoria__capacitacion').get(pk=resultado.pk)
    if resultado.eficaz or resultado.anulado:
        raise ValidationError('Solo se registra retroalimentación de una evaluación vigente bajo el umbral.')
    texto = (texto or '').strip()
    if not texto or len(texto) > 3000:
        raise ValidationError('Escribe la retroalimentación (hasta 3000 caracteres).')
    anterior = resultado.retroalimentacion
    resultado.retroalimentacion, resultado.retroalimentado_por = texto, actor
    resultado.retroalimentado_en = timezone.now()
    resultado.save(update_fields=['retroalimentacion', 'retroalimentado_por', 'retroalimentado_en'])
    cap = resultado.convocatoria.capacitacion
    if not anterior:
        avisar(resultado.convocatoria.perfil, 'retroalimentacion', f'retro:{resultado.pk}', capacitacion=cap,
               texto=cap.tema, enlace=enlace('portal'))
    auditoria.registrar(actor, 'Retroalimentación', 'resultado', resultado.pk, capacitacion=cap, request=request,
                        cambios={'persona': ['', resultado.convocatoria.perfil.nombre]})
    return resultado


def estado_capacitacion(cap, hoy=None, convs=None):
    """Etapa de una capacitación como el piloto (`stage`): Programada, Preparar examen, Revisión de RR. HH.,
    Vencida / En evaluación / En espera (lo más urgente de quienes faltan), Volver a dictar o Eficaz.
    Devuelve (etapa, promedio o None, respondidos, elegibles)."""
    hoy = hoy or reglas.hoy()
    if cap.estado == Capacitacion.CANCELADA:
        return 'Cancelada', None, 0, 0
    if cap.estado == Capacitacion.PROGRAMADA:
        return ('Por registrar' if cap.fecha_programada < hoy else 'Programada'), None, 0, 0
    examen = cap.examen_vigente()
    convs = [c for c in (convs if convs is not None else cap.convocatorias.select_related('recuperacion'))
             if fecha_base(c)]
    if examen is None:
        entregado = (cap.evidencias.filter(tipo=Evidencia.EXAMEN_CAPACITADOR).exists()
                     or cap.examenes.filter(Examen.ENTREGADO).exists())
        return ('Revisión de RR. HH.' if entregado else 'Preparar examen'), None, 0, len(convs)
    infos = [situacion(c, examen, hoy) for c in convs]
    validos = [i['resultado'] for i in infos if i['resultado']]
    promedio = (sum(r.nota for r in validos) / len(validos)).quantize(Decimal('0.01')) if validos else None
    faltan = {i['estado'] for i in infos if not i['resultado']}
    if faltan:
        etapa = next((e for k, e in ((VENCIDA, 'Vencida'), (ABIERTA, 'En evaluación'), (ESPERANDO, 'En espera'))
                      if k in faltan), 'En evaluación')
    elif not validos:
        etapa = 'En evaluación'
    else:
        etapa = 'Eficaz' if promedio >= cap.umbral else 'Volver a dictar'
    return etapa, promedio, len(validos), len(convs)


# --- Avisos por ventana (beat diario y al publicar) -------------------------------------------------------

def avisar_ventanas(capacitacion=None, hoy=None):
    """Examen abierto, recordatorio el penúltimo día y vencido. Deduplicado por persona, versión y ventana.
    También recuerda al capacitador registrar la ejecución de lo que ya pasó."""
    hoy = hoy or reglas.hoy()
    dias = ConfiguracionCapacitacion.actual().dias_recordatorio
    caps = Capacitacion.objects.filter(estado=Capacitacion.EJECUTADA)
    if capacitacion is not None:
        caps = caps.filter(pk=capacitacion.pk)
    enviados = 0
    for cap in caps.prefetch_related('examenes'):
        examen = cap.examen_vigente()
        if examen is None:
            continue
        for conv in cap.convocatorias.select_related('perfil__trabajador', 'recuperacion'):
            info = situacion(conv, examen, hoy)
            sufijo = f'{examen.pk}:{conv.pk}:{info["inicio"]}'
            if info['estado'] == ABIERTA:
                tipo = 'recordatorio' if dias >= 0 and hoy >= info['fin'] - timedelta(days=dias) else 'examen_abierto'
                if tipo == 'recordatorio':
                    enviados += bool(avisar(conv.perfil, 'examen_abierto', f'abierto:{sufijo}', capacitacion=cap,
                                            texto=f'{cap.tema} · hasta el {fecha_txt(info["fin"])}',
                                            enlace=enlace('portal')))
                enviados += bool(avisar(conv.perfil, tipo, f'{tipo}:{sufijo}', capacitacion=cap,
                                        texto=f'{cap.tema} · hasta el {fecha_txt(info["fin"])}',
                                        enlace=enlace('portal')))
            elif info['estado'] == VENCIDA:
                enviados += bool(avisar(conv.perfil, 'vencido', f'vencido:{sufijo}', capacitacion=cap,
                                        texto=f'{cap.tema} · puedes solicitar la reapertura', enlace=enlace('portal')))
    if capacitacion is None:
        for cap in Capacitacion.objects.filter(estado=Capacitacion.PROGRAMADA, fecha_programada__lt=hoy,
                                               capacitador__isnull=False).select_related('capacitador__trabajador'):
            enviados += bool(avisar(cap.capacitador, 'ejecucion_pendiente',
                                    f'ejec_pend:{cap.pk}:{cap.fecha_programada}', capacitacion=cap,
                                    texto=f'{cap.tema} · {cap.cuando}', enlace=enlace('portal')))
    return enviados
