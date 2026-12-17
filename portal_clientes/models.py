"""Portal de clientes (VCF-WEB_PROPUESTA-PORTAL_v1).

Personas externas que siguen las cotizaciones, muestras e informes de SU
empresa. No se duplica `Cliente` ni `User` (reglas 1 y 8): la cuenta es el
`auth.User` de siempre + una ficha `CuentaPortal`, y el vínculo con la empresa
es una `MembresiaCliente` que el laboratorio aprueba.
"""
import os
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


def _almacen_privado():
    # Misma carpeta privada de los ensayos (fuera de MEDIA_ROOT: nginx no la sirve).
    from proyectos.models import AlmacenFotosEnsayo
    return AlmacenFotosEnsayo()


def ruta_orden_compra(instance, filename):
    extension = os.path.splitext(filename)[1].lower()[:6]
    return f"portal/ordenes/{timezone.now():%Y/%m}/{uuid.uuid4().hex}{extension}"


class CuentaPortal(models.Model):
    """Marca al usuario como EXTERNO: entra solo al portal, nunca al LIMS ni a la API."""

    NATURAL, EMPRESA = 'natural', 'empresa'
    TIPOS_PERSONA = [(NATURAL, 'Persona natural'), (EMPRESA, 'Empresa')]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='cuenta_portal')
    tipo_persona = models.CharField(max_length=8, choices=TIPOS_PERSONA, default=EMPRESA)
    dni = models.CharField(max_length=8, blank=True, default='', verbose_name="DNI")
    # Cuenta creada con «Continuar con Google» (identificador estable de Google, no el correo).
    google_sub = models.CharField(max_length=64, blank=True, default='', db_index=True)
    celular = models.CharField(max_length=15)
    correo_verificado_en = models.DateTimeField(null=True, blank=True)
    acepta_terminos_en = models.DateTimeField()
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Cuenta del portal"
        verbose_name_plural = "Cuentas del portal"

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.email} <{self.user.email}>"

    @property
    def correo_verificado(self):
        return self.correo_verificado_en is not None


class MembresiaCliente(models.Model):
    """Una persona vinculada a una empresa. Mientras no esté «activa» no ve nada de ella."""

    ROL_ADMINISTRADOR = 'administrador'
    ROL_CONSULTA = 'consulta'
    ROL_FACTURACION = 'facturacion'
    ROLES = [
        (ROL_ADMINISTRADOR, 'Administrador de la empresa'),
        (ROL_CONSULTA, 'Consulta (técnico / residente)'),
        (ROL_FACTURACION, 'Facturación'),
    ]
    PENDIENTE, ACTIVA, RECHAZADA, REVOCADA = 'pendiente', 'activa', 'rechazada', 'revocada'
    ESTADOS = [
        (PENDIENTE, 'Pendiente de aprobación'),
        (ACTIVA, 'Activa'),
        (RECHAZADA, 'Rechazada'),
        (REVOCADA, 'Revocada'),
    ]

    cuenta = models.ForeignKey(CuentaPortal, on_delete=models.CASCADE, related_name='membresias')
    # Vacío mientras el RUC no sea cliente: el laboratorio lo crea o lo elige al aprobar.
    cliente = models.ForeignKey('clientes.Cliente', on_delete=models.CASCADE, null=True, blank=True,
                                related_name='membresias_portal')
    RUC, DNI = 'ruc', 'dni'
    TIPOS_DOCUMENTO = [(RUC, 'RUC'), (DNI, 'DNI')]
    tipo_documento = models.CharField(max_length=3, choices=TIPOS_DOCUMENTO, default=RUC)
    # RUC de la empresa o, para una persona natural, su DNI.
    ruc = models.CharField(max_length=11, verbose_name="RUC o DNI declarado")
    razon_social_declarada = models.CharField(max_length=255, blank=True, default='')
    cargo = models.CharField(max_length=120, blank=True, default='')
    rol = models.CharField(max_length=20, choices=ROLES, default=ROL_CONSULTA)
    estado = models.CharField(max_length=12, choices=ESTADOS, default=PENDIENTE)
    # El correo de la cuenta es el contacto de una cotización de ese RUC: ayuda al revisor, NO aprueba solo.
    coincide_contacto = models.BooleanField(default=False, verbose_name="Coincide con un contacto")
    aprobado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name='+')
    aprobado_en = models.DateTimeField(null=True, blank=True)
    motivo_rechazo = models.CharField(max_length=255, blank=True, default='')
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Acceso a empresa (portal)"
        verbose_name_plural = "Accesos a empresas (portal)"
        ordering = ['-creado_en']
        constraints = [
            models.UniqueConstraint(fields=['cuenta', 'ruc'], name='portal_membresia_unica_por_ruc'),
        ]

    def __str__(self):
        return f"{self.cuenta.user.email} → {self.ruc} ({self.get_estado_display()})"

    def aprobar(self, por, rol=None):
        self.estado = self.ACTIVA
        if rol:
            self.rol = rol
        self.aprobado_por = por
        self.aprobado_en = timezone.now()
        self.motivo_rechazo = ''
        self.save()


class RespuestaCotizacion(models.Model):
    """Constancia de que el cliente aceptó o rechazó una cotización desde el portal.

    No cambia el estado de la cotización: «Aceptada» la sigue poniendo el laboratorio
    con aprobar_cotizacion (voucher + proyecto, RN-08).
    """
    ACEPTA, RECHAZA = 'acepta', 'rechaza'
    DECISIONES = [(ACEPTA, 'Acepta'), (RECHAZA, 'Rechaza')]

    cotizacion = models.ForeignKey('servicios.Cotizacion', on_delete=models.CASCADE, related_name='respuestas_portal')
    cuenta = models.ForeignKey(CuentaPortal, on_delete=models.PROTECT, related_name='respuestas')
    decision = models.CharField(max_length=8, choices=DECISIONES)
    motivo = models.CharField(max_length=500, blank=True, default='')
    orden_compra = models.FileField(upload_to=ruta_orden_compra, storage=_almacen_privado, blank=True, null=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    # El cliente aprobó él mismo con su voucher y su oferta firmada: la cotización quedó «Aceptada» y se creó el proyecto.
    aprobada_con_voucher = models.BooleanField(default=False)
    revisada = models.BooleanField(default=False, help_text="El laboratorio ya la atendió.")
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Respuesta a cotización (portal)"
        verbose_name_plural = "Respuestas a cotizaciones (portal)"
        ordering = ['-creado_en']

    def __str__(self):
        return f"{self.cotizacion.numero_oferta}: {self.get_decision_display()}"


class EventoPortal(models.Model):
    """Bitácora: quién entró, qué descargó, qué respondió (ISO/IEC 17025, confidencialidad)."""

    cuenta = models.ForeignKey(CuentaPortal, on_delete=models.SET_NULL, null=True, blank=True, related_name='eventos')
    cliente = models.ForeignKey('clientes.Cliente', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    accion = models.CharField(max_length=40)
    detalle = models.CharField(max_length=255, blank=True, default='')
    ip = models.GenericIPAddressField(null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Evento del portal"
        verbose_name_plural = "Bitácora del portal"
        ordering = ['-creado_en']

    def __str__(self):
        return f"{self.creado_en:%Y-%m-%d %H:%M} {self.accion} {self.detalle}"


class InvitacionPortal(models.Model):
    """Invitación del laboratorio (o del administrador de la empresa) a una persona de un cliente.

    Quien la recibe solo crea su clave: la cuenta nace verificada y con acceso activo a esa empresa,
    con el rol indicado. El enlace vale 7 días y un solo uso.
    """
    VIGENCIA_DIAS = 7

    cliente = models.ForeignKey('clientes.Cliente', on_delete=models.CASCADE, related_name='invitaciones_portal')
    correo = models.EmailField()
    rol = models.CharField(max_length=20, choices=MembresiaCliente.ROLES, default=MembresiaCliente.ROL_CONSULTA)
    token = models.CharField(max_length=64, unique=True, editable=False)
    invitado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name='+')
    creado_en = models.DateTimeField(auto_now_add=True)
    vence_en = models.DateTimeField()
    usada_en = models.DateTimeField(null=True, blank=True)
    cancelada = models.BooleanField(default=False)

    class Meta:
        verbose_name = "Invitación al portal"
        verbose_name_plural = "Invitaciones al portal"
        ordering = ['-creado_en']

    def __str__(self):
        return f"{self.correo} → {self.cliente_id} ({self.estado})"

    @property
    def vigente(self):
        return not self.usada_en and not self.cancelada and self.vence_en > timezone.now()

    @property
    def estado(self):
        if self.usada_en:
            return 'aceptada'
        if self.cancelada:
            return 'cancelada'
        return 'vigente' if self.vence_en > timezone.now() else 'vencida'
