"""Aprobación de una cotización: la comparten el LIMS (personal de VICAF) y el portal de clientes.

Aprobar = registrar el voucher (si no es aprobación interna), pasar la cotización a «Aceptada» y crear el
proyecto. La puede hacer el personal de VICAF o, si el cliente ya se involucra, el propio cliente desde el portal:
ninguna de las dos vías es obligatoria para la otra.
"""
from decimal import Decimal, InvalidOperation

from django.db.models import Sum

from proyectos.models import Proyecto

from .models import CotizacionDetalle, Voucher

TIPOS_VOUCHER = ('image/jpeg', 'image/png', 'image/gif', 'application/pdf')
FIRMAS = {  # cabecera real del archivo → tipo; el nombre o el Content-Type que manda el navegador se pueden falsear
    b'%PDF-': 'pdf', b'\x89PNG\r\n\x1a\n': 'imagen', b'\xff\xd8\xff': 'imagen', b'GIF87a': 'imagen', b'GIF89a': 'imagen',
}


def contenido_real(archivo):
    """'pdf', 'imagen' o None según los primeros bytes del archivo (no según su nombre)."""
    try:
        posicion = archivo.tell()
        cabecera = archivo.read(1024)
        archivo.seek(posicion)
    except (AttributeError, OSError, ValueError):
        return None
    if b'%PDF-' in cabecera:   # un PDF válido puede traer unos bytes antes de la cabecera
        return 'pdf'
    for firma, tipo in FIRMAS.items():
        if cabecera.startswith(firma):
            return tipo
    return None
MAXIMO_BYTES = 10 * 1024 * 1024


def validar_voucher(cotizacion, codigo, monto_texto, imagen, documento):
    """Lista de errores (vacía si todo está bien) y el monto ya convertido a Decimal (o None)."""
    errores = []
    monto = None
    if not codigo or len(codigo) < 3:
        errores.append('El código de voucher debe tener al menos 3 caracteres.')
    if not monto_texto:
        errores.append('El monto pagado es obligatorio.')
    else:
        try:
            monto = Decimal(monto_texto.replace(',', ''))
            if monto <= 0:
                errores.append('El monto pagado debe ser mayor a 0.')
            elif monto > cotizacion.monto_total * Decimal('1.1'):
                errores.append('El monto pagado no puede exceder el 10% del monto cotizado.')
        except (TypeError, InvalidOperation, ValueError):
            errores.append('El monto pagado debe ser un número válido.')
    if not imagen:
        errores.append('El voucher de depósito es obligatorio.')
    else:
        if imagen.size > MAXIMO_BYTES:
            errores.append('El voucher de depósito no puede exceder 10MB.')
        if (hasattr(imagen, 'content_type') and imagen.content_type not in TIPOS_VOUCHER) or contenido_real(imagen) is None:
            errores.append('El voucher debe ser una imagen (JPG, PNG, GIF) o PDF.')
    # Oferta firmada, orden de servicio o contrato: opcional (la aprobación puede llegar por WhatsApp o
    # regularizarse después); si se adjunta, PDF o imagen.
    if documento:
        errores.extend(errores_documento_firmado(documento))
    return errores, monto


def errores_documento_firmado(documento):
    errores = []
    if documento.size > MAXIMO_BYTES:
        errores.append('La oferta firmada, orden de servicio o contrato no puede exceder 10MB.')
    if (hasattr(documento, 'content_type') and documento.content_type not in TIPOS_VOUCHER) \
            or contenido_real(documento) is None:
        errores.append('La oferta firmada, orden de servicio o contrato debe ser un PDF o una imagen (JPG, PNG, GIF).')
    return errores


def registrar_voucher(cotizacion, codigo, monto, imagen, documento):
    return Voucher.objects.create(cotizacion=cotizacion, codigo=codigo, monto_pagado=monto, imagen=imagen,
                                  documento_firmado=documento)


def aceptar_y_crear_proyecto(cotizacion, codigo_voucher):
    """Pasa la cotización a «Aceptada» y crea (o reutiliza) su proyecto. Devuelve (proyecto, creado)."""
    cotizacion.estado = 'Aceptada'
    cotizacion.save()
    total_muestras = CotizacionDetalle.objects.filter(grupo__cotizacion=cotizacion).aggregate(
        total=Sum('cantidad'))['total'] or 0
    return Proyecto.objects.get_or_create(
        cotizacion=cotizacion,
        defaults={
            'nombre_proyecto': f"{cotizacion.cliente.razon_social} ({cotizacion.numero_oferta})",
            'codigo_proyecto': f"P-{cotizacion.numero_oferta}",
            'cliente': cotizacion.cliente,
            'estado': 'PENDIENTE',
            'descripcion_proyecto': f"Proyecto generado automáticamente desde cotización {cotizacion.numero_oferta}.",
            'monto_cotizacion': cotizacion.monto_total,
            'codigo_voucher': codigo_voucher,
            'numero_muestras': total_muestras,
        })
