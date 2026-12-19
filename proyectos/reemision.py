"""Reemisión de informes ya emitidos (HU-LIMS-70).

Reglas:
- Pide motivo y origen del error; quien ejecutó un ensayo de la solicitud no reemite.
- Mientras la corrección no se emite, el informe anterior sigue vigente (su QR vale).
- Al emitir, el informe anterior queda congelado en `ReemisionInforme` y el vigente
  toma el código `<base>-R<n>`, un QR nuevo y un PDF nuevo. El QR viejo dice «reemplazado».
- Si el error fue del cliente se anota el cargo de la oferta (S/ 10; S/ 30 en consultoría).
"""
import uuid
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .models import BorradorInforme, InformeFinal, ReemisionInforme

CARGO_ENSAYO = Decimal('10.00')
CARGO_CONSULTORIA = Decimal('30.00')
PREFIJO_CONSULTORIA = 'CN'


class ReemisionNoPermitida(Exception):
    pass


def codigo_base(codigo):
    """INF-2026-0003-R2 → INF-2026-0003."""
    base, sep, resto = (codigo or '').rpartition('-R')
    return base if sep and resto.isdigit() else codigo


def reemision_abierta(informe):
    if informe is None:
        return None
    return informe.reemisiones.filter(estado=ReemisionInforme.ESTADO_ABIERTA).first()


def ejecutores(solicitud):
    """pk de los trabajadores que ejecutaron algún ensayo de la solicitud."""
    from .models import ResultadoEnsayo
    return set(
        ResultadoEnsayo.objects.filter(detalle__solicitud=solicitud)
        .exclude(tecnico_id=None).values_list('tecnico_id', flat=True)
    )


def cargo_para(solicitud, error_de):
    if error_de != ReemisionInforme.ERROR_CLIENTE:
        return Decimal('0')
    codigos = solicitud.detalles.values_list('servicio_cotizado__servicio__codigo_facturacion', flat=True)
    if any((c or '').upper().startswith(PREFIJO_CONSULTORIA) for c in codigos):
        return CARGO_CONSULTORIA
    return CARGO_ENSAYO


def validar_puede_reemitir(informe, perfil):
    if perfil is None:
        raise ReemisionNoPermitida("Tu usuario no tiene ficha de trabajador.")
    if reemision_abierta(informe):
        raise ReemisionNoPermitida("Ya hay una corrección en curso para este informe.")
    borrador = BorradorInforme.objects.filter(solicitud_id=informe.solicitud_id).first()
    if borrador is None or not borrador.emitido:
        raise ReemisionNoPermitida(
            "Solo se reemite un informe redactado en el editor y ya emitido.")
    if informe.pdf_estado != InformeFinal.PDF_LISTO:
        raise ReemisionNoPermitida("Espera a que termine de generarse el PDF del informe actual.")
    if perfil.pk in ejecutores(informe.solicitud):
        raise ReemisionNoPermitida("No puedes reemitir un informe con ensayos que ejecutaste tú.")
    return borrador


@transaction.atomic
def pedir_reemision(informe, perfil, motivo, error_de):
    """Abre la corrección: crea la reemisión y reabre el borrador del editor."""
    motivo = (motivo or '').strip()
    if len(motivo) < 10:
        raise ReemisionNoPermitida("Escribe el motivo de la reemisión (al menos 10 caracteres).")
    if error_de not in dict(ReemisionInforme.ERRORES):
        raise ReemisionNoPermitida("Indica si el error fue del cliente o del laboratorio.")
    informe = InformeFinal.objects.select_for_update().select_related('solicitud').get(pk=informe.pk)
    borrador = validar_puede_reemitir(informe, perfil)
    numero = (informe.reemisiones.order_by('-numero').values_list('numero', flat=True).first() or 0) + 1
    reemision = ReemisionInforme.objects.create(
        informe=informe, numero=numero, motivo=motivo[:2000], error_de=error_de,
        cargo=cargo_para(informe.solicitud, error_de), solicitado_por=perfil,
        contenido_previo=borrador.contenido,
    )
    borrador.estado = BorradorInforme.ESTADO_BORRADOR
    borrador.actualizado_por = perfil
    borrador.save(update_fields=['estado', 'actualizado_por', 'actualizado_en'])
    from .models import VersionInforme
    VersionInforme.objects.create(
        borrador=borrador, numero=borrador.version, contenido=borrador.contenido, autor=perfil,
        nota=f"Reabierto para la reemisión R{numero}",
    )
    return reemision


@transaction.atomic
def cancelar_reemision(reemision, perfil):
    """Deja el borrador como estaba y el informe anterior sigue siendo el vigente."""
    reemision = ReemisionInforme.objects.select_for_update().get(pk=reemision.pk)
    if not reemision.abierta:
        raise ReemisionNoPermitida("Esta corrección ya no está en curso.")
    borrador = BorradorInforme.objects.select_for_update().get(solicitud_id=reemision.informe.solicitud_id)
    if reemision.contenido_previo:
        borrador.contenido = reemision.contenido_previo
        borrador.version += 1
    borrador.estado = BorradorInforme.ESTADO_EMITIDO
    borrador.actualizado_por = perfil
    borrador.save(update_fields=['contenido', 'version', 'estado', 'actualizado_por', 'actualizado_en'])
    reemision.estado = ReemisionInforme.ESTADO_CANCELADA
    reemision.cerrado_en = timezone.now()
    reemision.save(update_fields=['estado', 'cerrado_en'])
    return reemision


def preparar_emision(informe, reemision, html_anterior):
    """Congela el informe vigente en la reemisión y deja el InformeFinal listo para la versión nueva.

    Se llama dentro de la transacción de `emitir_informe`, antes de guardar la firma nueva.
    No borra archivos: el PDF y el QR anteriores quedan guardados para el historial.
    """
    reemision.anterior_codigo = informe.codigo_informe
    reemision.anterior_slug = informe.slug_validacion
    reemision.anterior_pdf = informe.archivo_pdf.name if informe.archivo_pdf else ''
    reemision.anterior_qr = informe.qr_code.name if informe.qr_code else ''
    reemision.anterior_fecha_emision = informe.fecha_emision
    reemision.anterior_firma_id = informe.responsable_firma_id
    reemision.anterior_html = html_anterior or ''

    nuevo = f"{codigo_base(informe.codigo_informe)}-R{reemision.numero}"
    informe.codigo_informe = nuevo
    informe.slug_validacion = uuid.uuid4()
    # Sin archivo: así la tarea del PDF no borra el del informe reemplazado.
    informe.archivo_pdf = None
    informe.qr_code = None
    informe.generar_qr_validacion()
    informe.estado_envio = 'pendiente'
    informe.fecha_envio = None
    informe.canal_envio = ''
    informe.mensaje_envio = None
    informe.descargas_count = 0

    reemision.nuevo_codigo = nuevo
    reemision.estado = ReemisionInforme.ESTADO_EMITIDA
    reemision.cerrado_en = timezone.now()
    return reemision
