"""Sistema de gestión de calidad del laboratorio (ISO/IEC 17025).

HU-LIMS-72: no conformidades (trabajo no conforme) y acciones correctivas (§7.10 y §8.7).
HU-LIMS-73: quejas del cliente (§7.9).
Toda consulta y cambio pasa por `calidad/servicios.py`.
"""
from django.conf import settings
from django.db import models
from django.utils import timezone

from core.models import siguiente_correlativo


def _codigo(prefijo, modelo):
    serie = f"{prefijo}-{timezone.localdate().year}-"
    numero = siguiente_correlativo(serie, modelo.objects.filter(codigo__startswith=serie)
                                   .values_list('codigo', flat=True))
    return f"{serie}{numero:03d}"


class Queja(models.Model):
    ESTADO_RECIBIDA = 'recibida'
    ESTADO_TRATAMIENTO = 'tratamiento'
    ESTADO_CERRADA = 'cerrada'
    ESTADOS = [
        (ESTADO_RECIBIDA, 'Recibida'),
        (ESTADO_TRATAMIENTO, 'En tratamiento'),
        (ESTADO_CERRADA, 'Cerrada'),
    ]
    CANALES = [
        ('correo', 'Correo'),
        ('telefono', 'Teléfono'),
        ('whatsapp', 'WhatsApp'),
        ('presencial', 'Presencial'),
        ('portal', 'Portal de clientes'),
        ('otro', 'Otro'),
    ]

    codigo = models.CharField(max_length=20, unique=True, editable=False)
    cliente = models.ForeignKey('clientes.Cliente', on_delete=models.PROTECT, related_name='quejas')
    canal = models.CharField(max_length=12, choices=CANALES)
    descripcion = models.TextField(verbose_name="Descripción de la queja")
    fecha_recepcion = models.DateField(default=timezone.localdate, verbose_name="Fecha de recepción")
    proyecto = models.ForeignKey('proyectos.Proyecto', on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='quejas')
    informe = models.ForeignKey('proyectos.InformeFinal', on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='quejas')
    contacto = models.CharField(max_length=150, blank=True, default='', verbose_name="Quién la presentó")
    correo_contacto = models.EmailField(blank=True, default='')
    estado = models.CharField(max_length=12, choices=ESTADOS, default=ESTADO_RECIBIDA)
    procede = models.BooleanField(null=True, blank=True)
    motivo_decision = models.TextField(blank=True, default='')
    responsable = models.ForeignKey('trabajadores.TrabajadorProfile', on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name='quejas_a_cargo')
    respuesta = models.TextField(blank=True, default='', verbose_name="Respuesta al cliente")
    respondida_en = models.DateTimeField(null=True, blank=True)
    registrada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                       blank=True, related_name='+')
    creada_en = models.DateTimeField(auto_now_add=True)
    cerrada_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Queja"
        verbose_name_plural = "Quejas"
        ordering = ['-creada_en']

    def __str__(self):
        return self.codigo

    def save(self, *args, **kwargs):
        if not self.codigo:
            self.codigo = _codigo('QJ', Queja)
        super().save(*args, **kwargs)

    @property
    def abierta(self):
        return self.estado != self.ESTADO_CERRADA

    def dias_abierta(self, hoy=None):
        fin = self.cerrada_en.date() if self.cerrada_en else (hoy or timezone.localdate())
        return (fin - self.fecha_recepcion).days


class NoConformidad(models.Model):
    ESTADO_ABIERTA = 'abierta'
    ESTADO_ANALISIS = 'analisis'
    ESTADO_ACCION = 'accion'
    ESTADO_VERIFICACION = 'verificacion'
    ESTADO_CERRADA = 'cerrada'
    ESTADOS = [
        (ESTADO_ABIERTA, 'Abierta'),
        (ESTADO_ANALISIS, 'En análisis'),
        (ESTADO_ACCION, 'En acción'),
        (ESTADO_VERIFICACION, 'En verificación'),
        (ESTADO_CERRADA, 'Cerrada'),
    ]
    ORIGENES = [
        ('ensayo', 'Ensayo o resultado'),
        ('equipo', 'Equipo'),
        ('queja', 'Queja del cliente'),
        ('auditoria', 'Auditoría'),
        ('muestra', 'Muestra o recepción'),
        ('otro', 'Otro'),
    ]
    EFICAZ = 'eficaz'
    NO_EFICAZ = 'no_eficaz'
    RESULTADOS_VERIFICACION = [(EFICAZ, 'Eficaz'), (NO_EFICAZ, 'No eficaz')]

    codigo = models.CharField(max_length=20, unique=True, editable=False)
    origen = models.CharField(max_length=12, choices=ORIGENES)
    descripcion = models.TextField(verbose_name="Descripción")
    fecha_deteccion = models.DateField(default=timezone.localdate, verbose_name="Fecha de detección")
    detectada_por = models.ForeignKey('trabajadores.TrabajadorProfile', on_delete=models.SET_NULL, null=True,
                                      blank=True, related_name='+')
    solicitud = models.ForeignKey('proyectos.SolicitudEnsayo', on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name='no_conformidades')
    detalle = models.ForeignKey('proyectos.DetalleSolicitudEnsayo', on_delete=models.SET_NULL, null=True,
                                blank=True, related_name='no_conformidades')
    equipo = models.ForeignKey('proyectos.Equipo', on_delete=models.SET_NULL, null=True, blank=True,
                               related_name='no_conformidades')
    queja = models.ForeignKey(Queja, on_delete=models.SET_NULL, null=True, blank=True,
                              related_name='no_conformidades')
    estado = models.CharField(max_length=12, choices=ESTADOS, default=ESTADO_ABIERTA)
    # Evaluación del impacto (§7.10.1): ¿afecta resultados entregados? ¿se avisa al cliente?
    afecta_resultados = models.BooleanField(null=True, blank=True)
    avisar_cliente = models.BooleanField(null=True, blank=True)
    evaluacion_impacto = models.TextField(blank=True, default='')
    analisis_causa = models.TextField(blank=True, default='', verbose_name="Análisis de causa")
    verificacion_fecha = models.DateField(null=True, blank=True)
    verificacion_por = models.ForeignKey('trabajadores.TrabajadorProfile', on_delete=models.SET_NULL, null=True,
                                         blank=True, related_name='+')
    verificacion_resultado = models.CharField(max_length=10, choices=RESULTADOS_VERIFICACION, blank=True,
                                              default='')
    verificacion_detalle = models.TextField(blank=True, default='')
    creada_en = models.DateTimeField(auto_now_add=True)
    cerrada_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "No conformidad"
        verbose_name_plural = "No conformidades"
        ordering = ['-creada_en']

    def __str__(self):
        return self.codigo

    def save(self, *args, **kwargs):
        if not self.codigo:
            self.codigo = _codigo('NC', NoConformidad)
        super().save(*args, **kwargs)

    @property
    def cerrada(self):
        return self.estado == self.ESTADO_CERRADA


class AccionNC(models.Model):
    TIPOS = [('correccion', 'Corrección'), ('correctiva', 'Acción correctiva')]

    nc = models.ForeignKey(NoConformidad, on_delete=models.CASCADE, related_name='acciones')
    tipo = models.CharField(max_length=12, choices=TIPOS)
    descripcion = models.TextField()
    responsable = models.ForeignKey('trabajadores.TrabajadorProfile', on_delete=models.PROTECT,
                                    related_name='acciones_nc')
    fecha_limite = models.DateField()
    hecha = models.BooleanField(default=False)
    hecha_en = models.DateTimeField(null=True, blank=True)
    evidencia = models.TextField(blank=True, default='')
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Acción de no conformidad"
        verbose_name_plural = "Acciones de no conformidad"
        ordering = ['fecha_limite', 'pk']

    def vencida(self, hoy=None):
        return not self.hecha and self.fecha_limite < (hoy or timezone.localdate())


class BitacoraCalidad(models.Model):
    """Cada cambio de una NC o una queja: quién, cuándo y qué."""
    nc = models.ForeignKey(NoConformidad, on_delete=models.CASCADE, null=True, blank=True, related_name='bitacora')
    queja = models.ForeignKey(Queja, on_delete=models.CASCADE, null=True, blank=True, related_name='bitacora')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='+')
    accion = models.CharField(max_length=60)
    detalle = models.TextField(blank=True, default='')
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Bitácora de calidad"
        verbose_name_plural = "Bitácora de calidad"
        ordering = ['-fecha', '-pk']
