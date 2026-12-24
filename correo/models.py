"""Modelo de datos del módulo de correo (VCF-LIMS, opción B).

Aprobado por el Gerente el 2026-11-12 (documento VCF-LIMS_DIS_correo_v1).
El acceso a cada cuenta se valida SIEMPRE en el servidor con AccesoCuenta
(ver correo.cuentas). Los archivos (.eml, adjuntos) viven fuera de MEDIA_ROOT
(correo.almacen).
"""
import uuid

from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVectorField
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .almacen import obtener_almacen


class CuentaCorreo(models.Model):
    direccion = models.EmailField('dirección', unique=True)
    nombre = models.CharField('nombre visible', max_length=120)
    slug = models.SlugField(unique=True, help_text='Se usa en la URL: /c/<slug>/bandeja/')
    activa = models.BooleanField(default=True)
    personal = models.BooleanField(
        'buzón personal', default=False,
        help_text='Buzón de una sola persona (juan@…). Se muestra arriba, aparte de los compartidos (informes@…).',
    )
    firma_predeterminada = models.ForeignKey(
        'Firma', null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
        verbose_name='firma predeterminada',
    )
    plazo_respuesta_horas = models.PositiveIntegerField(
        'plazo para responder (horas)', default=48,
        help_text='Un correo asignado o de prioridad alta sin respuesta pasado este plazo aparece como vencido.',
    )
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'cuenta de correo'
        verbose_name_plural = 'cuentas de correo'

    def __str__(self):
        return self.direccion


class AccesoCuenta(models.Model):
    LECTURA = 'lectura'
    GESTIONA = 'gestiona'
    ADMINISTRA = 'administra'
    ROLES = [
        (LECTURA, 'Solo lectura'),
        (GESTIONA, 'Gestiona (responde, mueve, asigna)'),
        (ADMINISTRA, 'Administra la cuenta'),
    ]
    NIVEL = {LECTURA: 1, GESTIONA: 2, ADMINISTRA: 3}

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='accesos_correo')
    cuenta = models.ForeignKey(CuentaCorreo, on_delete=models.CASCADE, related_name='accesos')
    rol = models.CharField(max_length=12, choices=ROLES, default=GESTIONA)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['usuario', 'cuenta'], name='correo_acceso_unico')]
        verbose_name = 'acceso a cuenta'
        verbose_name_plural = 'accesos a cuentas'

    def __str__(self):
        return f'{self.usuario} → {self.cuenta} ({self.get_rol_display()})'

    def permite(self, rol_minimo):
        return self.NIVEL[self.rol] >= self.NIVEL[rol_minimo]


class Carpeta(models.Model):
    ENTRADA, SALIDA, ENVIADOS, BORRADORES = 'entrada', 'salida', 'enviados', 'borradores'
    ARCHIVADOS, SPAM, PAPELERA, PERSONAL = 'archivados', 'spam', 'papelera', 'personal'
    TIPOS = [
        (ENTRADA, 'Bandeja de entrada'),
        (SALIDA, 'Bandeja de salida'),
        (ENVIADOS, 'Enviados'),
        (BORRADORES, 'Borradores'),
        (ARCHIVADOS, 'Archivados'),
        (SPAM, 'Correo no deseado'),
        (PAPELERA, 'Papelera'),
        (PERSONAL, 'Personalizada'),
    ]
    DEL_SISTEMA = [ENTRADA, SALIDA, ENVIADOS, BORRADORES, ARCHIVADOS, SPAM, PAPELERA]

    cuenta = models.ForeignKey(CuentaCorreo, on_delete=models.CASCADE, related_name='carpetas')
    tipo = models.CharField(max_length=12, choices=TIPOS, default=PERSONAL)
    nombre = models.CharField(max_length=80)
    orden = models.PositiveSmallIntegerField(default=100)

    class Meta:
        ordering = ['cuenta', 'orden', 'nombre']
        constraints = [
            models.UniqueConstraint(
                fields=['cuenta', 'tipo'], condition=~Q(tipo='personal'), name='correo_carpeta_sistema_unica',
            ),
            models.UniqueConstraint(fields=['cuenta', 'nombre'], name='correo_carpeta_nombre_unico'),
        ]

    def __str__(self):
        return f'{self.cuenta.slug} / {self.nombre}'

    @property
    def es_del_sistema(self):
        return self.tipo != self.PERSONAL


class Contacto(models.Model):
    correo = models.EmailField(unique=True)
    nombre = models.CharField(max_length=200, blank=True)
    empresa = models.CharField(max_length=200, blank=True)
    # Solo el vínculo: el contacto no copia RUC ni otros datos del LIMS.
    cliente = models.ForeignKey(
        'clientes.Cliente', null=True, blank=True, on_delete=models.SET_NULL, related_name='contactos_correo',
    )

    class Meta:
        ordering = ['nombre', 'correo']

    def __str__(self):
        return f'{self.nombre} <{self.correo}>' if self.nombre else self.correo


class Hilo(models.Model):
    cuenta = models.ForeignKey(CuentaCorreo, on_delete=models.CASCADE, related_name='hilos')
    asunto = models.CharField(max_length=500, blank=True)
    ultimo_mensaje_en = models.DateTimeField(db_index=True)
    participantes = models.ManyToManyField(Contacto, blank=True, related_name='hilos')
    etiquetas = models.ManyToManyField('Etiqueta', blank=True, related_name='hilos')
    fijado = models.BooleanField(default=False, db_index=True)
    fijado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-fijado', '-fijado_en', '-ultimo_mensaje_en']

    def __str__(self):
        return self.asunto or '(sin asunto)'


def _ruta_eml(instancia, nombre):
    return f'{instancia.cuenta.slug}/eml/{uuid.uuid4().hex}.eml'


# Aviso que deja un rebote permanente de solo algunos destinatarios: el mensaje sigue «Enviado».
PREFIJO_REBOTE_PARCIAL = 'No llegó a: '


class Mensaje(models.Model):
    BORRADOR, EN_COLA, ENVIADO, FALLIDO, RECIBIDO = 'borrador', 'en_cola', 'enviado', 'fallido', 'recibido'
    ESTADOS = [
        (RECIBIDO, 'Recibido'),
        (BORRADOR, 'Borrador'),
        (EN_COLA, 'En cola de envío'),
        (ENVIADO, 'Enviado'),
        (FALLIDO, 'Falló el envío'),
    ]

    cuenta = models.ForeignKey(CuentaCorreo, on_delete=models.CASCADE, related_name='mensajes')
    carpeta = models.ForeignKey(Carpeta, on_delete=models.PROTECT, related_name='mensajes')
    hilo = models.ForeignKey(Hilo, on_delete=models.CASCADE, related_name='mensajes')

    message_id = models.CharField(max_length=998, blank=True, db_index=True)
    id_proveedor = models.CharField(
        max_length=255, blank=True, db_index=True,
        help_text='Id con que salió (el MessageId de SES, que reescribe el Message-ID): reconoce la copia que '
                  'vuelve a una cuenta VICAF y las respuestas a este correo.')
    in_reply_to = models.CharField(max_length=998, blank=True)
    references = models.TextField(blank=True)

    de = models.EmailField()
    de_nombre = models.CharField(max_length=200, blank=True)
    # Listas de {"nombre": ..., "correo": ...}
    para = models.JSONField(default=list, blank=True)
    cc = models.JSONField(default=list, blank=True)
    cco = models.JSONField(default=list, blank=True)

    asunto = models.CharField(max_length=500, blank=True)
    cuerpo_texto = models.TextField(blank=True)
    cuerpo_html = models.TextField(blank=True, help_text='Ya sanitizado (correo.sanitizar).')
    vista_previa = models.CharField(max_length=200, blank=True)
    fecha = models.DateTimeField(db_index=True)
    leido = models.BooleanField(default=False)
    tiene_adjuntos = models.BooleanField(default=False)
    sin_verificar = models.BooleanField(
        default=False, help_text='Remitente externo sin firma DKIM: se muestra un aviso al leerlo.')

    eml = models.FileField(storage=obtener_almacen, upload_to=_ruta_eml, blank=True, max_length=300)
    eml_sha256 = models.CharField(max_length=64, blank=True)
    tamano = models.PositiveIntegerField(default=0)

    estado_envio = models.CharField(max_length=10, choices=ESTADOS, default=RECIBIDO)
    cuerpo_antes_de_enviar = models.TextField(
        blank=True, help_text='Cuerpo del borrador sin la cita, mientras se puede deshacer el envío (HU-LIMS-62).')
    intentos = models.PositiveSmallIntegerField(default=0)
    ultimo_error = models.TextField(blank=True)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
    )
    enviado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
        help_text='En un correo recibido de otra cuenta VICAF: quién lo envió desde el sistema. A esa persona '
                  'no se le muestra en sus bandejas como recibido (ya lo tiene en Enviados).')
    actualizado_en = models.DateTimeField(auto_now=True)

    busqueda = SearchVectorField(null=True, editable=False)

    class Meta:
        ordering = ['-fecha']
        indexes = [
            GinIndex(fields=['busqueda'], name='correo_mensaje_busqueda'),
            models.Index(fields=['cuenta', 'carpeta', '-fecha'], name='correo_mensaje_lista'),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['cuenta', 'eml_sha256'], condition=~Q(eml_sha256=''), name='correo_mensaje_eml_unico',
            ),
        ]

    def __str__(self):
        return self.asunto or '(sin asunto)'

    @property
    def destinatarios(self):
        return list(self.para) + list(self.cc)

    @property
    def rebote_parcial(self):
        """Salió, pero SES avisó que no llegó a una parte de los destinatarios."""
        return self.estado_envio == self.ENVIADO and self.ultimo_error.startswith(PREFIJO_REBOTE_PARCIAL)

    @property
    def aviso_rebote(self):
        return self.ultimo_error[len(PREFIJO_REBOTE_PARCIAL):] if self.rebote_parcial else ''


def _ruta_adjunto(instancia, nombre):
    return f'{instancia.mensaje.cuenta.slug}/adjuntos/{uuid.uuid4().hex}'


class Adjunto(models.Model):
    mensaje = models.ForeignKey(Mensaje, on_delete=models.CASCADE, related_name='adjuntos')
    nombre = models.CharField(max_length=255)
    tipo_mime = models.CharField(max_length=127, default='application/octet-stream')
    tamano = models.PositiveIntegerField(default=0)
    archivo = models.FileField(storage=obtener_almacen, upload_to=_ruta_adjunto, max_length=300)
    sha256 = models.CharField(max_length=64, blank=True)
    content_id = models.CharField(max_length=255, blank=True)
    incrustado = models.BooleanField(default=False, help_text='Imagen dentro del cuerpo (cid:).')
    texto = models.TextField(blank=True, help_text='Texto extraído del archivo para buscar dentro de él.')

    class Meta:
        ordering = ['id']

    def __str__(self):
        return self.nombre

    @property
    def es_imagen(self):
        return self.tipo_mime.startswith('image/')


class Firma(models.Model):
    nombre = models.CharField(max_length=80)
    html = models.TextField(help_text='Ya sanitizado.')
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name='firmas_correo',
    )
    cuenta = models.ForeignKey(
        CuentaCorreo, null=True, blank=True, on_delete=models.CASCADE, related_name='firmas',
    )
    para_nuevos = models.BooleanField('predeterminada para correos nuevos', default=False)
    para_respuestas = models.BooleanField('predeterminada para respuestas', default=False)
    plantilla = models.JSONField(
        null=True, blank=True,
        help_text='Datos de la firma con plantilla (nombre, cargo, teléfono…); vacío = firma libre.',
    )
    logo = models.ImageField(
        upload_to='correo/firmas/', blank=True,
        help_text='Logo subido para la firma con plantilla (vacío = logo de Grupo VICAF). Es público: '
                  'lo cargan los clientes de correo de quien recibe el mensaje.',
    )
    actualizada_en = models.DateTimeField(auto_now=True)

    @property
    def es_bloque(self):
        """Va como bloque fijo en Redactar: las de plantilla y cualquiera con tabla (el editor desarma las tablas)."""
        return bool(self.plantilla) or '<table' in (self.html or '').lower()

    class Meta:
        ordering = ['nombre']
        constraints = [
            models.CheckConstraint(
                check=(Q(usuario__isnull=False, cuenta__isnull=True) | Q(usuario__isnull=True, cuenta__isnull=False)),
                name='correo_firma_de_usuario_o_de_cuenta',
            ),
        ]

    def __str__(self):
        return self.nombre

    @property
    def es_compartida(self):
        return self.cuenta_id is not None


class EventoMensaje(models.Model):
    ABRIO, RESPONDIO, REENVIO, ASIGNO, MOVIO = 'abrio', 'respondio', 'reenvio', 'asigno', 'movio'
    ARCHIVO, ELIMINO, ENVIO, ATENDIO, MARCO = 'archivo', 'elimino', 'envio', 'atendio', 'marco'
    ESTADO, PRIORIDAD, ETIQUETA, NOTA = 'estado', 'prioridad', 'etiqueta', 'nota'
    VINCULO, TAREA, PLAZO, REQUERIM = 'vinculo', 'tarea', 'plazo', 'requerim'
    DESHIZO = 'deshizo'
    TIPOS = [
        (ABRIO, 'abrió'),
        (RESPONDIO, 'respondió'),
        (REENVIO, 'reenvió'),
        (ASIGNO, 'asignó'),
        (MOVIO, 'movió'),
        (ARCHIVO, 'archivó'),
        (ELIMINO, 'eliminó'),
        (ENVIO, 'envió'),
        (ATENDIO, 'marcó como atendido'),
        (MARCO, 'marcó'),
        (ESTADO, 'cambió el estado'),
        (PRIORIDAD, 'cambió la prioridad'),
        (ETIQUETA, 'cambió las etiquetas'),
        (NOTA, 'dejó una nota'),
        (VINCULO, 'vinculó un registro'),
        (TAREA, 'creó una tarea'),
        (PLAZO, 'cambió el vencimiento'),
        (REQUERIM, 'registró un requerimiento'),
        (DESHIZO, 'deshizo el envío'),
    ]

    hilo = models.ForeignKey(Hilo, on_delete=models.CASCADE, related_name='eventos')
    mensaje = models.ForeignKey(Mensaje, null=True, blank=True, on_delete=models.SET_NULL, related_name='eventos')
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
    )
    tipo = models.CharField(max_length=10, choices=TIPOS)
    detalle = models.JSONField(default=dict, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['creado_en']
        verbose_name = 'evento'


class Asignacion(models.Model):
    """Seguimiento de una conversación: quién la atiende, en qué estado está y para cuándo.

    `asignado_a` puede quedar vacío: un correo puede tener estado, prioridad y vencimiento
    sin que nadie lo haya tomado todavía."""
    PENDIENTE, EN_PROCESO, ESPERANDO, RESUELTO, CERRADO, ATENDIDO = (
        'pendiente', 'en_proceso', 'esperando', 'resuelto', 'cerrado', 'atendido')
    ESTADOS = [
        (PENDIENTE, 'Pendiente'),
        (EN_PROCESO, 'En proceso'),
        (ESPERANDO, 'Esperando al cliente'),
        (RESUELTO, 'Resuelto'),
        (CERRADO, 'Cerrado'),
        (ATENDIDO, 'Atendido'),  # estado anterior, se conserva en los correos ya marcados
    ]
    ESTADOS_ABIERTOS = (PENDIENTE, EN_PROCESO, ESPERANDO)
    ALTA, NORMAL, BAJA = 'alta', 'normal', 'baja'
    PRIORIDADES = [(ALTA, 'Alta'), (NORMAL, 'Normal'), (BAJA, 'Baja')]

    hilo = models.OneToOneField(Hilo, on_delete=models.CASCADE, related_name='asignacion')
    asignado_a = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name='+',
    )
    asignado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
    )
    estado = models.CharField(max_length=10, choices=ESTADOS, default=PENDIENTE)
    prioridad = models.CharField(max_length=6, choices=PRIORIDADES, default=NORMAL, db_index=True)
    vence_en = models.DateTimeField('responder antes de', null=True, blank=True, db_index=True)
    recordatorio_en = models.DateTimeField('recordar el', null=True, blank=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'asignación'
        verbose_name_plural = 'asignaciones'

    @property
    def abierta(self):
        return self.estado in self.ESTADOS_ABIERTOS


class Etiqueta(models.Model):
    """Clasificación de un correo por tipo de servicio o de trámite (rotura de probetas, queja…)."""
    nombre = models.CharField(max_length=40, unique=True)
    color = models.CharField(max_length=7, default='#475569', help_text='Color hexadecimal, p. ej. #B91C1C.')
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['orden', 'nombre']

    def __str__(self):
        return self.nombre



class NotaInterna(models.Model):
    """Comentario del equipo dentro de la conversación. Nunca se envía al remitente."""
    hilo = models.ForeignKey(Hilo, on_delete=models.CASCADE, related_name='notas')
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    texto = models.TextField(max_length=2000)
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['creada_en']


class TareaCorreo(models.Model):
    """Pendiente que nace de un correo, con responsable, fecha límite y aviso."""
    hilo = models.ForeignKey(Hilo, on_delete=models.CASCADE, related_name='tareas')
    titulo = models.CharField(max_length=200)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    vence_en = models.DateTimeField(null=True, blank=True, db_index=True)
    aviso_horas = models.PositiveIntegerField('avisar con (horas de anticipación)', default=24)
    prioridad = models.CharField(max_length=6, choices=Asignacion.PRIORIDADES, default=Asignacion.NORMAL)
    hecha = models.BooleanField(default=False, db_index=True)
    hecha_en = models.DateTimeField(null=True, blank=True)
    creada_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['hecha', 'vence_en', 'pk']


class VinculoHilo(models.Model):
    """Enlace entre una conversación y un registro del LIMS (solo guarda el tipo y el código)."""
    COTIZACION, PROYECTO, SOLICITUD, INFORME = 'cotizacion', 'proyecto', 'solicitud', 'informe'
    TIPOS = [
        (COTIZACION, 'Cotización'),
        (PROYECTO, 'Proyecto'),
        (SOLICITUD, 'Orden de servicio (solicitud de ensayo)'),
        (INFORME, 'Informe'),
    ]
    hilo = models.ForeignKey(Hilo, on_delete=models.CASCADE, related_name='vinculos')
    tipo = models.CharField(max_length=12, choices=TIPOS)
    objeto_id = models.PositiveIntegerField()
    codigo = models.CharField(max_length=60)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['creado_en']
        constraints = [models.UniqueConstraint(fields=['hilo', 'tipo', 'objeto_id'], name='correo_vinculo_unico')]


class RequerimientoEnsayo(models.Model):
    """Pedido de ensayo registrado a partir de un correo (y de su Excel adjunto)."""
    POR_CONFIRMAR, CONFIRMADO, EN_ENSAYO, ENTREGADO, ANULADO = 'por_confirmar', 'confirmado', 'en_ensayo', 'entregado', 'anulado'
    ESTADOS = [
        (POR_CONFIRMAR, 'Por confirmar'),
        (CONFIRMADO, 'Confirmado'),
        (EN_ENSAYO, 'En ensayo'),
        (ENTREGADO, 'Entregado'),
        (ANULADO, 'Anulado'),
    ]
    hilo = models.ForeignKey(Hilo, null=True, blank=True, on_delete=models.SET_NULL, related_name='requerimientos')
    cliente = models.ForeignKey(
        'clientes.Cliente', null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
    )
    proyecto = models.CharField('proyecto u obra', max_length=200, blank=True)
    tipo_ensayo = models.CharField(max_length=200, blank=True)
    resistencia = models.CharField('resistencia solicitada', max_length=80, blank=True)
    cantidad_probetas = models.PositiveIntegerField(null=True, blank=True)
    codigo_solicitud = models.CharField('código de la solicitud (SOL-…)', max_length=40, blank=True)
    elemento = models.CharField('elemento', max_length=200, blank=True)
    codigos = models.CharField('códigos de las probetas', max_length=300, blank=True)
    fecha_vaciado = models.DateField(null=True, blank=True)
    fecha_recepcion = models.DateField(null=True, blank=True)
    fecha_ensayo = models.DateField('fecha estimada de ensayo', null=True, blank=True)
    fecha_entrega = models.DateField('fecha estimada de entrega', null=True, blank=True)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    estado = models.CharField(max_length=14, choices=ESTADOS, default=POR_CONFIRMAR, db_index=True)
    observaciones = models.TextField(blank=True)
    adjuntos_origen = models.JSONField(default=list, blank=True, help_text='Nombres de los archivos del correo.')
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-creado_en']
        verbose_name = 'requerimiento de ensayo'

    @property
    def codigo(self):
        """REQ-2026-0012: año de creación y número correlativo."""
        return f'REQ-{(self.creado_en or timezone.now()).year}-{self.pk or 0:04d}'


class PlantillaRespuesta(models.Model):
    """Texto editable para responder: confirmar recepción, pedir datos, informar plazo…"""
    nombre = models.CharField(max_length=80, unique=True)
    asunto = models.CharField(max_length=200, blank=True, help_text='Se usa solo si el correo es nuevo.')
    cuerpo = models.TextField(help_text='Texto con variables: {cliente}, {contacto}, {proyecto}, {cantidad}, {fecha_entrega}…')
    orden = models.PositiveSmallIntegerField(default=0)
    activa = models.BooleanField(default=True)

    class Meta:
        ordering = ['orden', 'nombre']

    def __str__(self):
        return self.nombre


class EventoCuenta(models.Model):
    """Bitácora de la administración: quién creó cuentas o cambió accesos y cuándo."""
    CREO, EDITO, ACTIVO, DESACTIVO = 'creo', 'edito', 'activo', 'desactivo'
    DIO_ACCESO, CAMBIO_ROL, QUITO_ACCESO = 'dio_acceso', 'cambio_rol', 'quito_acceso'
    TIPOS = [
        (CREO, 'creó la cuenta'),
        (EDITO, 'editó la cuenta'),
        (ACTIVO, 'activó la cuenta'),
        (DESACTIVO, 'desactivó la cuenta'),
        (DIO_ACCESO, 'dio acceso'),
        (CAMBIO_ROL, 'cambió el rol'),
        (QUITO_ACCESO, 'quitó el acceso'),
    ]

    # SET_NULL: la bitácora sobrevive aunque se borre la cuenta (detalle guarda la dirección).
    cuenta = models.ForeignKey(CuentaCorreo, null=True, blank=True, on_delete=models.SET_NULL, related_name='bitacora')
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
    )
    tipo = models.CharField(max_length=14, choices=TIPOS)
    detalle = models.JSONField(default=dict, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-creado_en']
        verbose_name = 'evento de administración'
        verbose_name_plural = 'bitácora de administración'

    def __str__(self):
        return f'{self.get_tipo_display()} · {self.detalle.get("cuenta", "")}'


class ReglaBloqueo(models.Model):
    """Remitente o dominio cuyo correo entrante va siempre a «No deseado»."""
    CORREO, DOMINIO = 'correo', 'dominio'
    TIPOS = [(CORREO, 'Dirección exacta'), (DOMINIO, 'Dominio completo')]

    tipo = models.CharField(max_length=8, choices=TIPOS, default=DOMINIO)
    valor = models.CharField(max_length=254, help_text='Dirección (x@y.com) o dominio (y.com), sin espacios.')
    activa = models.BooleanField(default=True)
    nota = models.CharField(max_length=200, blank=True)
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['valor']
        verbose_name = 'regla de bloqueo'
        verbose_name_plural = 'reglas de bloqueo'
        constraints = [models.UniqueConstraint(fields=['tipo', 'valor'], name='correo_regla_bloqueo_unica')]

    def save(self, *args, **kwargs):
        self.valor = (self.valor or '').strip().lower().lstrip('@')
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.get_tipo_display()}: {self.valor}'


class ReglaPermitido(models.Model):
    """Remitente o dominio de confianza: su correo entrante no se manda a «No deseado» por puntaje ni por encabezados (un bloqueo expreso sí gana)."""
    CORREO, DOMINIO = 'correo', 'dominio'
    TIPOS = [(CORREO, 'Dirección exacta'), (DOMINIO, 'Dominio completo')]

    tipo = models.CharField(max_length=8, choices=TIPOS, default=DOMINIO)
    valor = models.CharField(max_length=254, help_text='Dirección (x@y.com) o dominio (y.com), sin espacios.')
    activa = models.BooleanField(default=True)
    nota = models.CharField(max_length=200, blank=True)
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['valor']
        verbose_name = 'remitente de confianza'
        verbose_name_plural = 'remitentes de confianza'
        constraints = [models.UniqueConstraint(fields=['tipo', 'valor'], name='correo_regla_permitido_unica')]

    def save(self, *args, **kwargs):
        self.valor = (self.valor or '').strip().lower().lstrip('@')
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.get_tipo_display()}: {self.valor}'
