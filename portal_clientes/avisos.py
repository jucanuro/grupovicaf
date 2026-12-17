"""Avisos por correo del portal: al cliente (muestras recibidas, informe listo) y al laboratorio
(solicitud de acceso nueva, cotización respondida). Todo por Celery (regla 7) y sin repetirse."""
import logging

from django.conf import settings
from django.db import transaction

from .correos import encolar
from .models import EventoPortal, MembresiaCliente

logger = logging.getLogger(__name__)


def usuarios_de(cliente_id):
    """Correos de las personas con acceso activo a la empresa."""
    return list(MembresiaCliente.objects.filter(cliente_id=cliente_id, estado=MembresiaCliente.ACTIVA,
                                                cuenta__user__is_active=True)
                .values_list('cuenta__user__first_name', 'cuenta__user__email'))


def correos_laboratorio(cotizacion=None):
    """Quién del laboratorio recibe los avisos: el responsable de la oferta (si tiene correo) y el correo del negocio."""
    from siteconfig.models import NegocioConfig
    correos = []
    resp = getattr(cotizacion, 'trabajador_responsable', None) if cotizacion is not None else None
    if resp is not None:
        for c in (resp.correo_contacto, getattr(resp.user, 'email', '')):
            if c:
                correos.append(c)
                break
    negocio = NegocioConfig.objects.first()
    if negocio and negocio.correo:
        correos.append(negocio.correo)
    vistos, unicos = set(), []
    for c in correos:
        if c.lower() not in vistos:
            vistos.add(c.lower())
            unicos.append(c)
    return unicos


def _ya_avisado(accion, detalle):
    return EventoPortal.objects.filter(accion=accion, detalle=detalle).exists()


def _marcar(accion, detalle, cliente_id):
    EventoPortal.objects.create(accion=accion, detalle=detalle[:255], cliente_id=cliente_id)


def aviso_solicitud_acceso(membresia):
    """Al laboratorio: alguien pidió acceso."""
    usuario = membresia.cuenta.user
    enlace = settings.LIMS_URL.rstrip('/') + '/clientes/portal/'
    for correo in correos_laboratorio():
        encolar(correo, f"Nueva solicitud de acceso al portal: {usuario.get_full_name()}", 'aviso_lab_solicitud', {
            'persona': usuario.get_full_name(), 'correo': usuario.email, 'documento': membresia.ruc,
            'empresa': membresia.razon_social_declarada, 'coincide': membresia.coincide_contacto, 'enlace': enlace})


def aviso_respuesta_cotizacion(respuesta):
    """Al laboratorio: el cliente aceptó o rechazó una cotización desde el portal."""
    cot = respuesta.cotizacion
    enlace = settings.LIMS_URL.rstrip('/') + '/servicios/cotizaciones/'
    for correo in correos_laboratorio(cot):
        verbo = 'aprobó' if respuesta.aprobada_con_voucher else ('aceptó' if respuesta.decision == 'acepta' else 'rechazó')
        encolar(correo, f"{cot.cliente.razon_social} {verbo} la cotización {cot.numero_oferta}",
                'aviso_lab_respuesta', {
                    'empresa': cot.cliente.razon_social, 'oferta': cot.numero_oferta, 'acepta': respuesta.decision == 'acepta',
                    'aprobada': respuesta.aprobada_con_voucher,
                    'motivo': respuesta.motivo, 'persona': respuesta.cuenta.user.get_full_name(), 'enlace': enlace})


def aviso_muestras_recibidas(recepcion_id):
    """Al cliente: recibimos sus muestras (una sola vez por recepción)."""
    from proyectos.models import MuestraDetalle, RecepcionMuestra
    rec = RecepcionMuestra.objects.select_related('cotizacion__cliente').filter(pk=recepcion_id).first()
    if rec is None or _ya_avisado('aviso_muestras', f'recepcion {rec.pk}'):
        return 0
    n = MuestraDetalle.objects.filter(recepcion=rec).count()
    if not n:
        return 0
    cliente = rec.cotizacion.cliente
    enviados = 0
    for nombre, correo in usuarios_de(cliente.id):
        encolar(correo, f"Recibimos tus muestras · {cliente.razon_social}", 'aviso_muestras', {
            'nombre': nombre, 'n': n, 'proyecto': rec.cotizacion.proyecto_asociado or rec.cotizacion.asunto_servicio,
            'enlace': settings.PORTAL_URL.rstrip('/') + '/proyectos/'})
        enviados += 1
    if enviados:
        _marcar('aviso_muestras', f'recepcion {rec.pk}', cliente.id)
    return enviados


def aviso_informe_listo(informe):
    """Al cliente: su informe ya se puede descargar (una sola vez por informe)."""
    if not informe.archivo_pdf or informe.pdf_estado not in ('', 'listo'):
        return 0
    if _ya_avisado('aviso_informe', informe.codigo_informe):
        return 0
    cot = informe.solicitud.cotizacion
    enviados = 0
    for nombre, correo in usuarios_de(cot.cliente_id):
        encolar(correo, f"Tu informe {informe.codigo_informe} está listo · {cot.cliente.razon_social}", 'aviso_informe', {
            'nombre': nombre, 'codigo': informe.codigo_informe, 'proyecto': cot.proyecto_asociado or cot.asunto_servicio,
            'enlace': settings.PORTAL_URL.rstrip('/') + '/informes/'})
        enviados += 1
    if enviados:
        _marcar('aviso_informe', informe.codigo_informe, cot.cliente_id)
    return enviados
