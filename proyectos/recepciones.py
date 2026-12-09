"""Recepción de muestras: reglas compartidas por el LIMS web y la API de la app.

[Decisión Gerente 2026-12-09, DP-APP-13] El guardado salió de la vista
`gestionar_recepcion_muestra` para que la web y la app (`api/muestras.py`) usen la
misma regla: cabecera en mayúsculas, muestras numeradas a continuación de las que ya
hay y código de laboratorio V-M-AAAA-SIGLA-NNNN generado al guardar.
"""
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from urllib.parse import quote

from django.db import transaction
from django.db.models import Count, Max, Q
from django.utils import timezone

from .models import MuestraDetalle, Proyecto, RecepcionMuestra


def proyectos_para_recepcion(query=''):
    """Proyectos abiertos con cotización en los que se puede recibir muestras."""
    proyectos = (
        Proyecto.objects.filter(cotizacion__isnull=False)
        .exclude(estado__in=['FINALIZADO', 'CANCELADO'])
        .select_related('cliente', 'cotizacion')
        .only(
            'id', 'codigo_proyecto', 'nombre_proyecto', 'estado', 'creado_en',
            'fecha_entrega_estimada', 'cliente__razon_social', 'cotizacion__numero_oferta',
        )
        .annotate(
            total_muestras=Count('cotizacion__recepciones__muestras', distinct=True),
            total_recepciones=Count('cotizacion__recepciones', distinct=True),
            ultima_recepcion=Max('cotizacion__recepciones__fecha_recepcion'),
        )
    )
    query = (query or '').strip()
    if query:
        proyectos = proyectos.filter(
            Q(nombre_proyecto__icontains=query)
            | Q(codigo_proyecto__icontains=query)
            | Q(cliente__razon_social__icontains=query)
            | Q(cotizacion__numero_oferta__icontains=query)
        )
    return proyectos


def crear_recepcion(proyecto, user, *, procedencia, responsable_cliente, telefono,
                    fecha_recepcion=None, fecha_muestreo=None):
    """Cabecera de la recepción (sin muestras). Usar dentro de una transacción."""
    return RecepcionMuestra.objects.create(
        cotizacion=proyecto.cotizacion,
        procedencia=(procedencia or '').upper(),
        responsable_cliente=(responsable_cliente or '').upper(),
        telefono=telefono or '',
        fecha_recepcion=fecha_recepcion or timezone.now(),
        fecha_muestreo=fecha_muestreo or None,
        responsable_recepcion=user,
    )


def agregar_muestras(recepcion, filas):
    """Crea las muestras de `filas` a continuación de las que ya tiene la recepción.

    Cada fila: tipo_muestra_id, cantidad (int), unidad_medida_id (o None), masa (Decimal),
    descripcion, observaciones y, opcional, `posicion` (su índice en el formulario web, que
    salta filas vacías: así el número de ítem no cambia respecto de antes).
    """
    base = recepcion.muestras.count()
    creadas = []
    for n, fila in enumerate(filas):
        posicion = fila.get('posicion', n)
        muestra = MuestraDetalle(
            recepcion=recepcion,
            tipo_muestra_id=fila['tipo_muestra_id'],
            nro_item=base + posicion + 1,
            descripcion=(fila.get('descripcion') or '')[:255],
            masa_aprox=fila.get('masa') if fila.get('masa') is not None else Decimal('0.00'),
            cantidad=fila.get('cantidad') or 1,
            unidad_medida_id=fila.get('unidad_medida_id') or None,
            observaciones=fila.get('observaciones') or '',
        )
        creadas.append(muestra)
    for muestra in creadas:
        muestra.save()
    return creadas


def filas_desde_post(post):
    """Lee los arreglos del formulario web, con la misma tolerancia de siempre.

    Cantidad inválida → 1; masa inválida → 0; filas sin tipo se saltan.
    """
    tipos = post.getlist('tipo_muestra_id[]')
    cantidades = post.getlist('cantidad[]')
    unidades = post.getlist('unidad_medida_id[]')
    masas = post.getlist('masa[]')
    descripciones = post.getlist('descripcion[]')
    observaciones = post.getlist('observaciones[]')

    def en(lista, i):
        return lista[i] if i < len(lista) else ''

    filas = []
    for i, tipo in enumerate(tipos):
        if not tipo:
            continue
        try:
            cantidad = int(float(en(cantidades, i))) if en(cantidades, i) else 1
        except ValueError:
            cantidad = 1
        try:
            masa = Decimal(str(en(masas, i))) if en(masas, i) else Decimal('0.00')
        except (InvalidOperation, ValueError):
            masa = Decimal('0.00')
        filas.append({
            'posicion': i, 'tipo_muestra_id': tipo, 'cantidad': cantidad,
            'unidad_medida_id': en(unidades, i) or None, 'masa': masa,
            'descripcion': en(descripciones, i), 'observaciones': en(observaciones, i),
        })
    return filas


def fecha_desde_post(post):
    """Fecha y hora de recepción del formulario web; sin fecha, ahora."""
    fecha = post.get('fecha_recepcion')
    if not fecha:
        return timezone.now()
    valor = datetime.strptime(f"{fecha} {post.get('hora_recepcion') or '00:00'}", "%Y-%m-%d %H:%M")
    return timezone.make_aware(valor, timezone.get_current_timezone())


# ---------------------------------------------------------------------------
# Estado del ensayo de cada muestra (lista y detalle de la app)
# ---------------------------------------------------------------------------

ESTADOS_MUESTRA = {
    'sin_solicitud': 'Sin solicitud todavía',
    'pendiente': 'Pendiente de ensayo',
    'proceso': 'En ensayo',
    'finalizado': 'Ensayo terminado',
}


def estado_de_muestra(estados_solicitud):
    """Estado a partir de los estados de las solicitudes donde está la muestra."""
    estados = set(estados_solicitud)
    if not estados:
        return 'sin_solicitud'
    if 'proceso' in estados:
        return 'proceso'
    if estados == {'finalizado'}:
        return 'finalizado'
    return 'pendiente'


def estado_de_recepcion(estados_muestras):
    """Resumen de la recepción: el estado más atrasado de sus muestras."""
    for estado in ('sin_solicitud', 'pendiente', 'proceso'):
        if estado in estados_muestras:
            return estado
    return 'finalizado' if estados_muestras else 'sin_solicitud'


# ---------------------------------------------------------------------------
# WhatsApp (el mismo texto que la web)
# ---------------------------------------------------------------------------

def telefono_del_cliente(cliente):
    if not cliente:
        return ''
    return (getattr(cliente, 'telefono', '') or getattr(cliente, 'telefono_contacto', '')
            or getattr(cliente, 'celular_contacto', '') or '')


def limpiar_numero_whatsapp(numero):
    return re.sub(r'\D', '', numero or '')


def enlace_whatsapp(recepcion, telefono_manual, pdf_url):
    """(url, None) o (None, error) con las mismas validaciones que la web."""
    telefono_manual = (telefono_manual or '').strip()
    if len(telefono_manual) > 20:
        return None, 'Número de teléfono no puede exceder 20 caracteres.'
    if re.search(r'[<>]', telefono_manual):
        return None, 'Caracteres no permitidos detectados.'
    cliente = recepcion.cotizacion.cliente if recepcion.cotizacion_id else None
    destino = limpiar_numero_whatsapp(telefono_manual or telefono_del_cliente(cliente))
    if not destino:
        return None, 'No se encontró un número válido de WhatsApp.'
    if len(destino) < 9:
        return None, 'Número de teléfono inválido.'
    mensaje = (
        f"Estimado cliente, le compartimos el Cargo de Recepción de Muestras N° {recepcion.id:05d}.\n\n"
        f"Puede verlo o descargarlo aquí:\n{pdf_url}"
    )
    return f"https://wa.me/{destino}?text={quote(mensaje)}", None


def guardar_desde_web(proyecto, user, post, recepcion=None):
    """Lo que hacía la vista web al guardar: cabecera (si es nueva) y muestras, en una transacción."""
    with transaction.atomic():
        if recepcion is None:
            recepcion = crear_recepcion(
                proyecto, user,
                procedencia=post.get('procedencia', ''),
                responsable_cliente=post.get('responsable_entrega', ''),
                telefono=post.get('telefono_entrega', ''),
                fecha_recepcion=fecha_desde_post(post),
                fecha_muestreo=post.get('fecha_muestreo') or None,
            )
        creadas = agregar_muestras(recepcion, filas_desde_post(post))
    return recepcion, creadas


# ---------------------------------------------------------------------------
# PDF por enlace firmado (la app no tiene sesión web)
# ---------------------------------------------------------------------------

SALT_PDF = 'proyectos.recepcion.pdf'
SEGUNDOS_PDF = 300


def token_pdf(recepcion, user):
    from django.core import signing
    return signing.dumps({'r': recepcion.pk, 'u': user.pk}, salt=SALT_PDF)


def leer_token_pdf(token):
    """(recepcion_id, user_id) o None si el enlace es falso o venció."""
    from django.core import signing
    try:
        datos = signing.loads(token or '', salt=SALT_PDF, max_age=SEGUNDOS_PDF)
    except signing.BadSignature:  # incluye SignatureExpired
        return None
    return datos.get('r'), datos.get('u')
