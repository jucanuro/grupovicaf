"""Vistas del portal de clientes (host clientes.<dominio>, SITE_ROLE=clientes)."""
import logging
import secrets
from datetime import timedelta
from functools import wraps
from urllib.parse import urlencode

import requests

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth import views as auth_views
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.http import require_POST

from clientes.models import Cliente
from core.backends import puede_entrar_en_este_sitio
from proyectos.models import InformeFinal, Proyecto
from servicios.models import Cotizacion

from . import gestion, limites
from .acceso import (SESION_CLIENTE, clientes_de, cliente_actual, cuenta_de, es_vista_laboratorio, exigir,
                     membresias_activas)
from .correos import encolar
from .forms import (ROLES_QUE_APRUEBAN, AceptarInvitacionForm, AprobarCotizacionForm, IngresarForm, RecuperarClaveForm, RegistroForm, RespuestaCotizacionForm,
                    SolicitudAccesoForm, ruc_de_dni)
from .models import CuentaPortal, EventoPortal, InvitacionPortal, MembresiaCliente, RespuestaCotizacion
from .seguimiento import informes_de_clientes, proyectos_de_clientes, resumen_proyecto
from .tablero import tablero
from .tokens import token_verificacion

logger = logging.getLogger(__name__)
User = get_user_model()

ESTADOS_VISIBLES = ('Enviada', 'Aceptada', 'Rechazada')
CAMPOS_COTIZACION = ('id', 'numero_oferta', 'fecha_generacion', 'asunto_servicio', 'proyecto_asociado', 'estado',
                     'validez_oferta_dias', 'plazo_entrega_dias', 'forma_pago', 'subtotal', 'impuesto_igv',
                     'monto_total', 'tasa_igv', 'cliente_id', 'requiere_reenvio')


def registrar(request, accion, detalle='', cliente_id=None):
    EventoPortal.objects.create(cuenta=cuenta_de(request.user), cliente_id=cliente_id, accion=accion,
                                detalle=detalle[:255], ip=limites.ip_de(request))


def con_empresa(vista):
    """Exige sesión de una cuenta del portal y al menos una empresa aprobada."""
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        vista_lab = es_vista_laboratorio(request.user)
        if not request.user.is_authenticated or (cuenta_de(request.user) is None and not vista_lab):
            return redirect(f"{reverse('portal:ingresar')}?next={request.path}")
        cliente, membresia, membresias = cliente_actual(request)
        if cliente is None:
            return redirect('portal:acceso')
        rol_texto = 'Vista del laboratorio' if vista_lab else dict(MembresiaCliente.ROLES).get(membresia.rol, '')
        # Cotizaciones enviadas sin respuesta del cliente: el punto de la campana del encabezado.
        hoy = timezone.localdate()
        n_por_responder = sum(
            1 for fecha, dias in Cotizacion.objects.filter(cliente_id=cliente.id, es_plantilla=False, estado='Enviada')
            .exclude(respuestas_portal__isnull=False).values_list('fecha_generacion', 'validez_oferta_dias')
            if fecha + timedelta(days=dias) >= hoy)
        request.portal = {'cliente': cliente, 'membresia': membresia, 'membresias': membresias, 'vista_lab': vista_lab,
                          'rol_texto': rol_texto, 'n_por_responder': n_por_responder}
        return vista(request, *args, **kwargs)
    return envoltura


def _ctx(request, **extra):
    datos = dict(getattr(request, 'portal', {}))
    datos['url_lab'] = settings.LIMS_URL.rstrip('/')
    datos.update(extra)
    return datos


# ── Acceso ─────────────────────────────────────────────────────────────────

class IngresarView(auth_views.LoginView):
    template_name = 'portal_clientes/ingresar.html'
    authentication_form = IngresarForm
    redirect_authenticated_user = True

    def post(self, request, *args, **kwargs):
        correo = request.POST.get('username', '')
        if limites.bloqueado('login', request, correo):
            messages.error(request, "Demasiados intentos. Espera 15 minutos y vuelve a probar.")
            return redirect('portal:ingresar')
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        limites.sumar('login', self.request, self.request.POST.get('username', ''))
        return super().form_invalid(form)

    def form_valid(self, form):
        limites.limpiar('login', self.request, form.cleaned_data.get('username', ''))
        respuesta = super().form_valid(form)
        registrar(self.request, 'ingreso')
        return respuesta

    def get_default_redirect_url(self):
        return reverse('portal:inicio')

    def get_context_data(self, **kwargs):
        return super().get_context_data(google_activo=google_configurado(), **kwargs)


@require_POST
def salir(request):
    logout(request)
    return redirect('portal:ingresar')


def registro(request):
    if request.user.is_authenticated:
        return redirect('portal:inicio')
    google = request.session.get(SESION_GOOGLE)
    form = RegistroForm(request.POST or None, google=google)
    if request.method == 'POST':
        if limites.bloqueado('registro', request):
            messages.error(request, "Demasiados intentos. Espera 15 minutos y vuelve a probar.")
            return redirect('portal:registro')
        limites.sumar('registro', request)
        if form.is_valid():
            d = form.cleaned_data
            existente = User.objects.filter(Q(username__iexact=d['correo']) | Q(email__iexact=d['correo'])).first()
            if google:
                if existente is not None:
                    messages.error(request, "Ese correo ya tiene una cuenta. Ingresa con tu clave o con Google.")
                    return redirect('portal:ingresar')
                with transaction.atomic():
                    user = _crear_cuenta(d, google=google)
                request.session.pop(SESION_GOOGLE, None)
                login(request, user, backend='core.backends.UsuarioOCorreoBackend')
                registrar(request, 'registro_google')
                messages.success(request, "¡Cuenta creada! El laboratorio revisará tu acceso y te avisará por correo.")
                return redirect('portal:acceso')
            if existente is None:
                with transaction.atomic():
                    user = _crear_cuenta(d)
                    _enviar_verificacion(request, user)
            else:
                # Mismo mensaje que un registro nuevo: no se revela que el correo exista.
                logger.info("Registro en el portal con un correo que ya existe")
            request.session['portal_correo_registro'] = d['correo']
            return redirect('portal:registro_enviado')
    return render(request, 'portal_clientes/registro.html', {
        'form': form, 'google': google, 'google_activo': google_configurado()})


def _crear_cuenta(d, google=None):
    """Usuario + ficha del portal + su pedido de acceso (pendiente hasta que el laboratorio lo apruebe)."""
    user = User(username=d['correo'], email=d['correo'], first_name=d['nombres'].strip(),
                last_name=d['apellidos'].strip(), is_active=bool(google))
    if google:
        user.set_unusable_password()
    else:
        user.set_password(d['clave'])
    user.save()
    natural = d['tipo_persona'] == CuentaPortal.NATURAL
    cuenta = CuentaPortal.objects.create(
        user=user, tipo_persona=d['tipo_persona'], dni=d.get('dni', '') if natural else '',
        celular=d['celular'], acepta_terminos_en=timezone.now(),
        google_sub=(google or {}).get('sub', ''),
        correo_verificado_en=timezone.now() if google else None)
    if natural:
        documento = d['dni']
        cliente = Cliente.objects.filter(ruc__in=[ruc_de_dni(documento), documento]).only('id', 'razon_social').first()
        nombre = f"{d['nombres']} {d['apellidos']}".strip()
    else:
        documento = d['ruc']
        cliente = Cliente.objects.filter(ruc=documento).only('id', 'razon_social').first()
        nombre = d['razon_social'].strip()
    coincide = bool(cliente) and Cotizacion.objects.filter(cliente=cliente, correo_contacto__iexact=d['correo']).exists()
    MembresiaCliente.objects.create(
        cuenta=cuenta, cliente=cliente, ruc=documento,
        tipo_documento=MembresiaCliente.DNI if natural else MembresiaCliente.RUC,
        razon_social_declarada=cliente.razon_social if cliente else nombre,
        cargo=d.get('cargo', ''), coincide_contacto=coincide)
    return user


# ── Google («Continuar con Google») ────────────────────────────────────────

SESION_GOOGLE = 'portal_google'
SESION_GOOGLE_ESTADO = 'portal_google_estado'
GOOGLE_AUTORIZAR = 'https://accounts.google.com/o/oauth2/v2/auth'
GOOGLE_TOKEN = 'https://oauth2.googleapis.com/token'
GOOGLE_USUARIO = 'https://openidconnect.googleapis.com/v1/userinfo'


def google_configurado():
    return bool(settings.GOOGLE_OAUTH_CLIENT_ID and settings.GOOGLE_OAUTH_CLIENT_SECRET)


def _google_volver_url(request):
    return request.build_absolute_uri(reverse('portal:google_volver'))


def google_iniciar(request):
    if not google_configurado():
        messages.info(request, "El ingreso con Google aún no está activado. Usa tu correo y clave.")
        return redirect('portal:ingresar')
    estado = secrets.token_urlsafe(24)
    request.session[SESION_GOOGLE_ESTADO] = estado
    parametros = urlencode({
        'client_id': settings.GOOGLE_OAUTH_CLIENT_ID, 'redirect_uri': _google_volver_url(request),
        'response_type': 'code', 'scope': 'openid email profile', 'state': estado, 'prompt': 'select_account',
    })
    return redirect(f'{GOOGLE_AUTORIZAR}?{parametros}')


def google_volver(request):
    estado = request.session.pop(SESION_GOOGLE_ESTADO, None)
    if not estado or not secrets.compare_digest(estado, request.GET.get('state', '')) or 'code' not in request.GET:
        messages.error(request, "No se pudo completar el ingreso con Google. Intenta de nuevo.")
        return redirect('portal:ingresar')
    try:
        token = requests.post(GOOGLE_TOKEN, timeout=8, data={
            'code': request.GET['code'], 'client_id': settings.GOOGLE_OAUTH_CLIENT_ID,
            'client_secret': settings.GOOGLE_OAUTH_CLIENT_SECRET, 'redirect_uri': _google_volver_url(request),
            'grant_type': 'authorization_code'})
        token.raise_for_status()
        info = requests.get(GOOGLE_USUARIO, timeout=8,
                            headers={'Authorization': f"Bearer {token.json()['access_token']}"})
        info.raise_for_status()
        info = info.json()
    except (requests.RequestException, KeyError, ValueError):
        logger.exception("Portal: falló el intercambio con Google")
        messages.error(request, "Google no respondió. Intenta de nuevo en un momento.")
        return redirect('portal:ingresar')
    correo = (info.get('email') or '').strip().lower()
    if not correo or not info.get('email_verified'):
        messages.error(request, "Tu cuenta de Google no tiene un correo verificado.")
        return redirect('portal:ingresar')
    user = (User.objects.filter(Q(username__iexact=correo) | Q(email__iexact=correo))
            .select_related('cuenta_portal').first())
    if user is None:
        request.session[SESION_GOOGLE] = {'correo': correo, 'sub': info.get('sub', ''),
                                          'nombres': info.get('given_name', ''), 'apellidos': info.get('family_name', '')}
        messages.info(request, "Completa tus datos para terminar de crear tu cuenta.")
        return redirect('portal:registro')
    if not puede_entrar_en_este_sitio(user):
        messages.error(request, "Esa cuenta no puede usarse en el portal de clientes.")
        return redirect('portal:ingresar')
    if not hasattr(user, 'cuenta_portal'):  # superusuario: vista del laboratorio, solo lectura
        login(request, user, backend='core.backends.UsuarioOCorreoBackend')
        return redirect('portal:inicio')
    cuenta = user.cuenta_portal
    if not cuenta.correo_verificado:
        cuenta.correo_verificado_en = timezone.now()
    if not cuenta.google_sub:
        cuenta.google_sub = info.get('sub', '')
    cuenta.save(update_fields=['correo_verificado_en', 'google_sub'])
    if not user.is_active:
        user.is_active = True
        user.save(update_fields=['is_active'])
    login(request, user, backend='core.backends.UsuarioOCorreoBackend')
    registrar(request, 'ingreso_google')
    return redirect('portal:inicio')


def _enviar_verificacion(request, user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    enlace = request.build_absolute_uri(reverse('portal:verificar', args=[uid, token_verificacion.make_token(user)]))
    encolar(user.email, "Verifica tu correo · Portal de clientes VICAF", 'verificar',
            {'nombre': user.first_name, 'enlace': enlace})


def registro_enviado(request):
    return render(request, 'portal_clientes/registro_enviado.html',
                  {'correo': request.session.get('portal_correo_registro', '')})


def verificar(request, uidb64, token):
    try:
        user = User.objects.select_related('cuenta_portal').get(pk=force_str(urlsafe_base64_decode(uidb64)))
    except (User.DoesNotExist, ValueError, TypeError, OverflowError):
        user = None
    if user is None or not hasattr(user, 'cuenta_portal') or not token_verificacion.check_token(user, token):
        return render(request, 'portal_clientes/verificar_error.html', status=400)
    cuenta = user.cuenta_portal
    cuenta.correo_verificado_en = timezone.now()
    cuenta.save(update_fields=['correo_verificado_en'])
    user.is_active = True
    user.save(update_fields=['is_active'])
    login(request, user, backend='core.backends.UsuarioOCorreoBackend')
    registrar(request, 'correo_verificado')
    from .avisos import aviso_solicitud_acceso
    for pendiente in cuenta.membresias.filter(estado=MembresiaCliente.PENDIENTE).select_related('cuenta__user'):
        transaction.on_commit(lambda m=pendiente: aviso_solicitud_acceso(m))
    messages.success(request, "¡Listo! Tu correo quedó verificado.")
    return redirect('portal:acceso')


def invitacion(request, token):
    """Enlace de invitación del laboratorio: la persona solo crea su clave y entra directo a la empresa."""
    inv = InvitacionPortal.objects.select_related('cliente').only(
        'id', 'correo', 'rol', 'vence_en', 'usada_en', 'cancelada', 'invitado_por_id', 'cliente__id', 'cliente__razon_social',
        'cliente__ruc').filter(token=token).first()
    if inv is None or not inv.vigente:
        return render(request, 'portal_clientes/invitacion_error.html', status=410)
    form = AceptarInvitacionForm(request.POST or None, correo=inv.correo)
    if request.method == 'POST':
        if limites.bloqueado('invitacion', request):
            messages.error(request, "Demasiados intentos. Espera 15 minutos y vuelve a probar.")
            return redirect('portal:invitacion', token=token)
        limites.sumar('invitacion', request)
        if form.is_valid():
            try:
                user, _ = gestion.aceptar_invitacion(inv, form.cleaned_data)
            except ValueError as e:
                messages.error(request, str(e))
                return redirect('portal:ingresar')
            login(request, user, backend='core.backends.UsuarioOCorreoBackend')
            registrar(request, 'invitacion_aceptada', inv.cliente.razon_social, inv.cliente_id)
            messages.success(request, f"¡Bienvenid@! Ya tienes acceso a {inv.cliente.razon_social}.")
            return redirect('portal:inicio')
    return render(request, 'portal_clientes/invitacion.html', {'form': form, 'inv': inv})


def acceso(request):
    """Pedir acceso a una empresa y ver el estado de las solicitudes."""
    cuenta = cuenta_de(request.user)
    if cuenta is None:
        if es_vista_laboratorio(request.user):
            return redirect('portal:inicio')
        return redirect(f"{reverse('portal:ingresar')}?next={request.path}")
    form = SolicitudAccesoForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        d = form.cleaned_data
        cliente = Cliente.objects.filter(ruc=d['ruc']).only('id', 'razon_social').first()
        coincide = bool(cliente) and Cotizacion.objects.filter(
            cliente=cliente, correo_contacto__iexact=request.user.email).exists()
        try:
            with transaction.atomic():
                MembresiaCliente.objects.create(
                    cuenta=cuenta, cliente=cliente, ruc=d['ruc'], cargo=d['cargo'],
                    razon_social_declarada=(cliente.razon_social if cliente else d['razon_social']),
                    coincide_contacto=coincide)
        except IntegrityError:
            messages.info(request, "Ya pediste acceso a esa empresa.")
        else:
            registrar(request, 'pide_acceso', d['ruc'], cliente.id if cliente else None)
            messages.success(request, "Solicitud enviada. Te avisaremos por correo cuando el laboratorio la apruebe.")
        return redirect('portal:acceso')
    solicitudes = cuenta.membresias.select_related('cliente').only(
        'id', 'ruc', 'razon_social_declarada', 'estado', 'cargo', 'creado_en', 'motivo_rechazo', 'cliente__razon_social')
    return render(request, 'portal_clientes/acceso.html', {
        'form': form, 'solicitudes': solicitudes,
        'tiene_activa': membresias_activas(request.user).exists(),
    })


class RecuperarClaveView(auth_views.PasswordResetView):
    form_class = RecuperarClaveForm
    template_name = 'portal_clientes/clave_olvide.html'
    email_template_name = 'portal_clientes/correo/recuperar.txt'
    html_email_template_name = 'portal_clientes/correo/recuperar.html'
    subject_template_name = 'portal_clientes/correo/recuperar_asunto.txt'
    success_url = reverse_lazy('portal:clave_enviada')

    def post(self, request, *args, **kwargs):
        if limites.bloqueado('clave', request):
            messages.error(request, "Demasiados intentos. Espera 15 minutos y vuelve a probar.")
            return redirect('portal:clave_olvide')
        limites.sumar('clave', request)
        self.extra_email_context = {'base': request.build_absolute_uri('/').rstrip('/')}
        return super().post(request, *args, **kwargs)


@require_POST
def cambiar_empresa(request):
    try:
        elegido = int(request.POST.get('cliente', ''))
    except ValueError:
        raise Http404
    if elegido not in clientes_de(request.user):
        raise Http404
    request.session[SESION_CLIENTE] = elegido
    return redirect('portal:inicio')


# ── Panel ──────────────────────────────────────────────────────────────────

def _cotizaciones(cliente_id):
    return (Cotizacion.objects.filter(cliente_id=cliente_id, es_plantilla=False, estado__in=ESTADOS_VISIBLES)
            .only(*CAMPOS_COTIZACION).order_by('-fecha_generacion', '-id'))


def _decorar_cotizacion(c):
    c.vence = c.fecha_generacion + timedelta(days=c.validez_oferta_dias)
    c.vigente = c.vence >= timezone.localdate()
    ultima = c.respuestas_portal.order_by('-creado_en').first()
    c.respuesta = ultima
    c.por_responder = c.estado == 'Enviada' and c.vigente and ultima is None
    if c.estado == 'Aceptada':
        c.etiqueta, c.tono = 'Aceptada', 'ok'
    elif c.estado == 'Rechazada':
        c.etiqueta, c.tono = 'Rechazada', 'neutro'
    elif ultima and ultima.decision == RespuestaCotizacion.ACEPTA:
        c.etiqueta, c.tono = 'Aceptada por ti · el laboratorio confirma', 'info'
    elif ultima:
        c.etiqueta, c.tono = 'Rechazada por ti', 'neutro'
    elif not c.vigente:
        c.etiqueta, c.tono = 'Vencida', 'neutro'
    else:
        c.etiqueta, c.tono = 'Por responder', 'aviso'
    return c


@con_empresa
def inicio(request):
    cliente = request.portal['cliente']
    cotizaciones = [_decorar_cotizacion(c) for c in _cotizaciones(cliente.id)[:30]]
    datos = tablero(cliente.id, cuenta_de(request.user), cotizaciones)
    return render(request, 'portal_clientes/inicio.html', _ctx(request, seccion='inicio', t=datos))


@con_empresa
def cotizaciones(request):
    lista = [_decorar_cotizacion(c) for c in _cotizaciones(request.portal['cliente'].id)]
    return render(request, 'portal_clientes/cotizaciones.html', _ctx(request, seccion='cotizaciones', cotizaciones=lista))


def _cotizacion_del_cliente(request, pk):
    return exigir(_cotizaciones(request.portal['cliente'].id), request.user, 'cliente_id', pk=pk)


@con_empresa
def cotizacion(request, pk):
    c = _decorar_cotizacion(_cotizacion_del_cliente(request, pk))
    grupos = []
    for g in c.grupos.order_by('orden').prefetch_related('detalles_items__servicio__norma'):
        items = [{
            'nombre': d.servicio.nombre,
            'descripcion': d.descripcion_especifica,
            'norma': d.norma_manual or (d.servicio.norma.codigo if getattr(d.servicio, 'norma', None) else ''),
            'cantidad': d.cantidad, 'unidad': d.unidad_medida,
            'precio': d.precio_unitario, 'total': d.total_detalle,
        } for d in g.detalles_items.all()]
        if items:
            grupos.append({'nombre': g.nombre_grupo, 'items': items})
    return render(request, 'portal_clientes/cotizacion.html', _ctx(
        request, seccion='cotizaciones', c=c, grupos=grupos, form=RespuestaCotizacionForm(),
        form_aprobar=AprobarCotizacionForm(), vista_lab=request.portal['vista_lab'],
        puede_aprobar=request.portal['membresia'].rol in ROLES_QUE_APRUEBAN and not request.portal['vista_lab']))


@con_empresa
@require_POST
def responder_cotizacion(request, pk):
    c = _decorar_cotizacion(_cotizacion_del_cliente(request, pk))
    if request.portal['vista_lab']:
        messages.info(request, "Estás viendo el portal como laboratorio: solo lectura, no puedes responder por el cliente.")
        return redirect('portal:cotizacion', pk=pk)
    if not c.por_responder:
        messages.info(request, "Esta cotización ya no se puede responder desde el portal.")
        return redirect('portal:cotizacion', pk=pk)
    form = RespuestaCotizacionForm(request.POST, request.FILES)
    if not form.is_valid():
        errores = [e for lista in form.errors.values() for e in lista]
        messages.error(request, errores[0] if errores else "Revisa los datos e intenta de nuevo.")
        return redirect('portal:cotizacion', pk=pk)
    d = form.cleaned_data
    RespuestaCotizacion.objects.create(cotizacion_id=c.id, cuenta=cuenta_de(request.user), decision=d['decision'],
                                       motivo=d.get('motivo', ''), orden_compra=d.get('orden_compra'),
                                       ip=limites.ip_de(request))
    registrar(request, f"cotizacion_{d['decision']}", c.numero_oferta or str(c.id), c.cliente_id)
    if d['decision'] == 'acepta':
        messages.success(request, "Le avisamos al laboratorio. Te confirmarán el proyecto y la fecha para llevar tus muestras.")
    else:
        messages.success(request, "Gracias por avisarnos. El laboratorio revisará tu comentario.")
    return redirect('portal:cotizacion', pk=pk)


@con_empresa
@require_POST
@transaction.atomic
def aprobar_cotizacion(request, pk):
    """Aprobación hecha por el propio cliente (administrador o facturación) con su voucher y su oferta firmada.

    No es obligatoria: el personal de VICAF puede aprobar igual desde el LIMS con los mismos documentos. Si el cliente ya
    se involucró, la cotización pasa a «Aceptada» y se crea el proyecto con la misma lógica del laboratorio.
    """
    from servicios.aprobacion import aceptar_y_crear_proyecto, registrar_voucher, validar_voucher
    from servicios.models import Voucher

    c = _decorar_cotizacion(_cotizacion_del_cliente(request, pk))
    destino = redirect('portal:cotizacion', pk=pk)
    if request.portal['vista_lab']:
        messages.info(request, "Estás viendo el portal como laboratorio: solo lectura, no puedes aprobar por el cliente.")
        return destino
    if request.portal['membresia'].rol not in ROLES_QUE_APRUEBAN:
        messages.error(request, "Solo el administrador de la empresa o facturación pueden aprobar una cotización.")
        return destino
    if c.estado != 'Enviada' or not c.vigente:
        messages.info(request, "Esta cotización ya no se puede aprobar desde el portal.")
        return destino
    form = AprobarCotizacionForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, "Completa el voucher y la oferta firmada.")
        return destino
    d = form.cleaned_data
    completa = Cotizacion.objects.select_for_update().get(pk=c.pk)
    if completa.estado != 'Enviada' or Voucher.objects.filter(cotizacion=completa).exists():
        messages.info(request, "Esta cotización ya fue aprobada.")
        return destino
    errores, monto = validar_voucher(completa, d['codigo_voucher'].strip(), d['monto_pagado'].strip(),
                                     d['imagen_voucher'], d['documento_firmado'])
    if errores:
        messages.error(request, ' '.join(errores))
        return destino
    registrar_voucher(completa, d['codigo_voucher'].strip(), monto, d['imagen_voucher'], d['documento_firmado'])
    proyecto, _ = aceptar_y_crear_proyecto(completa, d['codigo_voucher'].strip())
    RespuestaCotizacion.objects.create(cotizacion_id=completa.id, cuenta=cuenta_de(request.user), decision='acepta',
                                       aprobada_con_voucher=True, ip=limites.ip_de(request))
    registrar(request, 'cotizacion_aprobada', completa.numero_oferta or str(completa.id), completa.cliente_id)
    messages.success(request, "¡Cotización aprobada! El laboratorio ya creó tu proyecto y te avisará cuando reciba tus muestras.")
    return destino


@con_empresa
def cotizacion_pdf(request, pk):
    from servicios.oferta_pdf import generar_pdf
    from servicios.views import reemplazar_tokens_condicion

    c = _cotizacion_del_cliente(request, pk)
    completa = (Cotizacion.objects.prefetch_related('grupos__detalles_items__servicio__norma',
                                                     'condiciones_secciones__items__children')
                .select_related('cliente', 'trabajador_responsable', 'servicio_general').get(pk=c.pk))
    try:
        contenido = generar_pdf(completa, lambda texto: reemplazar_tokens_condicion(texto, completa))
    except Exception:
        logger.exception("Portal: no se pudo generar el PDF de la cotización %s", c.pk)
        return HttpResponse("No pudimos generar el PDF. Intenta de nuevo en unos minutos.", status=500)
    registrar(request, 'descarga_oferta', c.numero_oferta or str(c.pk), c.cliente_id)
    respuesta = HttpResponse(contenido, content_type='application/pdf')
    respuesta['Content-Disposition'] = f'attachment; filename="{c.numero_oferta or f"cotizacion-{c.pk}"}.pdf"'
    return respuesta


@con_empresa
def proyectos(request):
    lista = [resumen_proyecto(p) for p in proyectos_de_clientes([request.portal['cliente'].id])]
    return render(request, 'portal_clientes/proyectos.html', _ctx(request, seccion='proyectos', proyectos=lista))


@con_empresa
def proyecto(request, pk):
    p = exigir(proyectos_de_clientes([request.portal['cliente'].id]), request.user, 'cliente_id', pk=pk)
    return render(request, 'portal_clientes/proyecto.html', _ctx(
        request, seccion='proyectos', r=resumen_proyecto(p, con_muestras=True)))


@con_empresa
def informes(request):
    lista = list(informes_de_clientes([request.portal['cliente'].id]))
    return render(request, 'portal_clientes/informes.html', _ctx(request, seccion='informes', informes=lista))


@con_empresa
def informe_pdf(request, pk):
    informe = exigir(informes_de_clientes([request.portal['cliente'].id]), request.user,
                     'solicitud__cotizacion__cliente_id', pk=pk)
    try:
        archivo = informe.archivo_pdf.open('rb')
    except (FileNotFoundError, ValueError):
        raise Http404
    if not request.portal['vista_lab']:  # las descargas del laboratorio no cuentan como del cliente
        InformeFinal.objects.filter(pk=informe.pk).update(descargas_count=F('descargas_count') + 1)
    registrar(request, 'descarga_informe', informe.codigo_informe, request.portal['cliente'].id)
    return FileResponse(archivo, as_attachment=True, filename=f"{informe.codigo_informe}.pdf",
                        content_type='application/pdf')


@con_empresa
def queja(request):
    """El cliente presenta una queja (HU-LIMS-73, ISO 17025 7.9): entra a Calidad del LIMS con canal «portal»."""
    from calidad import servicios as calidad

    cliente = request.portal['cliente']
    informes = list(informes_de_clientes([cliente.id]))
    informe = None
    elegido = request.POST.get('informe') or request.GET.get('informe')
    if elegido:
        try:
            informe = exigir(informes_de_clientes([cliente.id]), request.user,
                             'solicitud__cotizacion__cliente_id', pk=int(elegido))
        except (TypeError, ValueError):
            raise Http404
    descripcion = (request.POST.get('descripcion') or '').strip()
    error = ''
    if request.method == 'POST':
        if request.portal['vista_lab']:
            messages.info(request, "Estás viendo el portal como laboratorio: solo lectura.")
            return redirect('portal:informes')
        if limites.bloqueado('queja', request, str(request.user.pk)):
            error = "Enviaste varias quejas seguidas. Intenta de nuevo en un rato."
        else:
            limites.sumar('queja', request, str(request.user.pk))
            user = request.user
            try:
                q = calidad.registrar_queja(cliente, 'portal', descripcion, informe=informe,
                                            contacto=(user.get_full_name() or user.username),
                                            correo_contacto=user.email or '')
            except calidad.ReglaCalidad as exc:
                error = str(exc)
            else:
                registrar(request, 'queja', q.codigo, cliente.id)
                messages.success(request, f"Recibimos tu queja ({q.codigo}). Te responderemos por correo.")
                return redirect('portal:informes')
    return render(request, 'portal_clientes/queja.html', _ctx(
        request, seccion='informes', informes=informes, informe=informe, descripcion=descripcion, error=error))


@con_empresa
def empresa(request):
    cliente = request.portal['cliente']
    miembros = (MembresiaCliente.objects.filter(cliente_id=cliente.id, estado=MembresiaCliente.ACTIVA)
                .select_related('cuenta__user')
                .only('id', 'rol', 'cargo', 'cuenta__user__first_name', 'cuenta__user__last_name',
                      'cuenta__user__email'))
    return render(request, 'portal_clientes/empresa.html', _ctx(request, seccion='empresa', miembros=miembros))


def robots_txt(request):
    return HttpResponse("User-agent: *\nDisallow: /\n", content_type='text/plain')
