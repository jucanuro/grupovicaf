"""Capacitaciones del personal (VCF-LIMS_HU_CU_capacitaciones_v1, HU-LIMS-80 a 92).

Rehace en tablas el piloto del proveedor (un JSON único): cada persona es un
TrabajadorProfile del LIMS con un companion PerfilCapacitacion (regla 1), y toda
relación va por id estable, nunca por posición en una lista.
"""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q

from trabajadores.models import TrabajadorProfile


class PerfilCapacitacion(models.Model):
    """Persona del personal en capacitaciones (companion 1-1 del TrabajadorProfile)."""
    trabajador = models.OneToOneField(TrabajadorProfile, on_delete=models.PROTECT, related_name='perfil_capacitacion')
    correo_acceso = models.EmailField('Correo de acceso', unique=True,
                                      help_text='Aquí llega el código para entrar a capacitaciones.')
    cargo = models.CharField(max_length=120, blank=True)
    area = models.CharField('Área', max_length=120, blank=True)
    activo = models.BooleanField(default=True)
    fecha_baja = models.DateField(null=True, blank=True)
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Persona en capacitaciones'
        verbose_name_plural = 'Personal de capacitaciones'
        ordering = ['trabajador__nombre_completo']

    def __str__(self):
        return self.nombre

    @property
    def nombre(self):
        return self.trabajador.nombre_completo

    @property
    def user(self):
        return self.trabajador.user

    def save(self, *args, **kwargs):
        self.correo_acceso = (self.correo_acceso or '').strip().lower()
        super().save(*args, **kwargs)


class CodigoAcceso(models.Model):
    """Código de 6 dígitos enviado por correo (HU-LIMS-80). Solo se guarda su hash."""
    perfil = models.ForeignKey(PerfilCapacitacion, on_delete=models.CASCADE, related_name='codigos')
    hash = models.CharField(max_length=64)
    creado = models.DateTimeField(auto_now_add=True)
    vence = models.DateTimeField()
    usado_en = models.DateTimeField(null=True, blank=True)
    anulado = models.BooleanField(default=False)
    intentos = models.PositiveSmallIntegerField(default=0)
    ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ['-creado']


class Capacitacion(models.Model):
    TIPO_INTERNA, TIPO_EXTERNA, TIPO_REPLICA = 'interna', 'externa', 'replica'
    TIPOS = [(TIPO_INTERNA, 'Interna'), (TIPO_EXTERNA, 'Externa'), (TIPO_REPLICA, 'Réplica de externa')]
    PROGRAMADA, EJECUTADA, CANCELADA = 'programada', 'ejecutada', 'cancelada'
    ESTADOS = [(PROGRAMADA, 'Programada'), (EJECUTADA, 'Ejecutada'), (CANCELADA, 'Cancelada')]

    tema = models.CharField(max_length=255)
    tipo = models.CharField(max_length=10, choices=TIPOS, default=TIPO_INTERNA)
    # Clasificación del piloto (VCF-RR.HH-FOR-007): Gestión o Técnica. Vacía en lo registrado antes de agregarla.
    GESTION, TECNICA = 'gestion', 'tecnica'
    CLASIFICACIONES = [(GESTION, 'Gestión'), (TECNICA, 'Técnica')]
    clasificacion = models.CharField('Gestión o técnica', max_length=10, choices=CLASIFICACIONES, blank=True)
    duracion_horas = models.DecimalField('Duración (h)', max_digits=5, decimal_places=2, default=Decimal('1'))
    fecha_programada = models.DateField()
    hora_inicio = models.TimeField('Hora de inicio', null=True, blank=True)
    fecha_real = models.DateField(null=True, blank=True)
    capacitador = models.ForeignKey(PerfilCapacitacion, on_delete=models.PROTECT, null=True, blank=True,
                                    related_name='capacitaciones_a_cargo')
    capacitador_externo = models.CharField('Capacitador externo', max_length=150, blank=True)
    estado = models.CharField(max_length=10, choices=ESTADOS, default=PROGRAMADA)
    origen = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='repeticiones',
                               help_text='Capacitación original si esta es un nuevo dictado.')
    # Reglas copiadas al crear: un cambio de configuración no altera notas pasadas.
    peso_reaccion = models.PositiveSmallIntegerField(default=20)
    umbral = models.DecimalField(max_digits=3, decimal_places=2, default=Decimal('4.00'))
    dias_ventana = models.PositiveSmallIntegerField(default=5)
    meses_espera = models.PositiveSmallIntegerField(default=1)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Capacitación'
        verbose_name_plural = 'Capacitaciones'
        ordering = ['fecha_programada', 'hora_inicio', 'pk']

    def __str__(self):
        return self.tema

    @property
    def fecha(self):
        return self.fecha_real or self.fecha_programada

    @property
    def hora_fin(self):
        """Hora de término según la duración (solo para mostrar)."""
        if self.hora_inicio is None:
            return None
        from datetime import datetime, timedelta
        inicio = datetime.combine(self.fecha_programada, self.hora_inicio)
        return (inicio + timedelta(minutes=round(float(self.duracion_horas or 0) * 60))).time()

    @property
    def horario(self):
        """«09:00 – 11:00», o vacío si aún no tiene hora."""
        if self.hora_inicio is None:
            return ''
        return f'{self.hora_inicio:%H:%M} – {self.hora_fin:%H:%M}'

    @property
    def cuando(self):
        """Fecha y horario programados para avisos y correos: «21/12/2026, 09:00 – 11:00»."""
        texto = self.fecha_programada.strftime('%d/%m/%Y')
        return f'{texto}, {self.horario}' if self.hora_inicio else texto

    @property
    def nombre_capacitador(self):
        return self.capacitador.nombre if self.capacitador_id else (self.capacitador_externo or '—')

    def examen_vigente(self):
        return self.examenes.filter(estado=Examen.PUBLICADO).order_by('-version').first()


class Reprogramacion(models.Model):
    # Las 9 causas del piloto (demo.html `reasons`). «Corrección de fecha» no cuenta como postergación.
    CORRECCION = 'correccion'
    CATEGORIAS = [
        ('capacitador', 'Disponibilidad del capacitador'),
        ('personal', 'Disponibilidad del personal'),
        ('carga', 'Carga de trabajo'),
        ('cruce', 'Cruce de horarios'),
        ('materiales', 'Materiales o equipos'),
        ('logistica', 'Logística o local'),
        ('salud', 'Salud o emergencia'),
        ('otro', 'Otro motivo'),
        (CORRECCION, 'Corrección de fecha'),
    ]
    capacitacion = models.ForeignKey(Capacitacion, on_delete=models.CASCADE, related_name='reprogramaciones')
    fecha_anterior = models.DateField()
    fecha_nueva = models.DateField()
    hora_anterior = models.TimeField(null=True, blank=True)
    hora_nueva = models.TimeField(null=True, blank=True)
    categoria = models.CharField(max_length=15, choices=CATEGORIAS)
    motivo = models.CharField(max_length=200)
    detalle = models.TextField(blank=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    momento = models.DateTimeField(auto_now_add=True)

    @property
    def tipo_cambio(self):
        """Como el piloto: Corrección de fecha, Postergación (a una fecha posterior) o Adelanto."""
        if self.categoria == self.CORRECCION:
            return 'Corrección de fecha'
        from datetime import time
        nueva = (self.fecha_nueva, self.hora_nueva or time(0))
        anterior = (self.fecha_anterior, self.hora_anterior or time(0))
        return 'Postergación' if nueva > anterior else 'Adelanto'

    class Meta:
        ordering = ['-momento']


class Convocatoria(models.Model):
    """Una persona en una capacitación: convocada y/o asistente (asistencia original)."""
    capacitacion = models.ForeignKey(Capacitacion, on_delete=models.CASCADE, related_name='convocatorias')
    perfil = models.ForeignKey(PerfilCapacitacion, on_delete=models.PROTECT, related_name='convocatorias')
    convocado = models.BooleanField(default=True, help_text='No: asistió sin estar convocado (adicional).')
    asistio = models.BooleanField(null=True, blank=True)
    # Reapertura aprobada o ampliación: la ventana del examen empieza aquí.
    reabierta_desde = models.DateField(null=True, blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['capacitacion', 'perfil'], name='cap_convocatoria_unica')]
        ordering = ['perfil__trabajador__nombre_completo']


class Evidencia(models.Model):
    FOTO_SESION, REGISTRO_FIRMADO, EXAMEN_CAPACITADOR, RECUPERACION = (
        'foto_sesion', 'registro_firmado', 'examen_capacitador', 'recuperacion')
    TIPOS = [
        (FOTO_SESION, 'Foto de la sesión'),
        (REGISTRO_FIRMADO, 'Registro de asistencia firmado'),
        (EXAMEN_CAPACITADOR, 'Examen y clave del capacitador'),
        (RECUPERACION, 'Evidencia de recuperación'),
    ]
    capacitacion = models.ForeignKey(Capacitacion, on_delete=models.CASCADE, related_name='evidencias')
    tipo = models.CharField(max_length=20, choices=TIPOS)
    archivo = models.CharField(max_length=255, help_text='Ruta en el almacén privado.')
    nombre = models.CharField(max_length=255)
    tipo_mime = models.CharField(max_length=100)
    tamano = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    subido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['creado']


class Recuperacion(models.Model):
    PENDIENTE, PROGRAMADA, RECUPERADA, EXONERADA = 'pendiente', 'programada', 'recuperada', 'exonerada'
    ESTADOS = [(PENDIENTE, 'Pendiente'), (PROGRAMADA, 'Programada'), (RECUPERADA, 'Recuperada'),
               (EXONERADA, 'Exonerada')]
    MODALIDADES = [('dictado', 'Nuevo dictado'), ('lectura', 'Lectura'), ('presentacion', 'Presentación'),
                   ('video', 'Video')]
    # Categorías sin datos médicos en texto libre.
    JUSTIFICACIONES = [('', 'Sin justificar'), ('salud', 'Salud'), ('campo', 'Trabajo de campo'),
                       ('vacaciones', 'Vacaciones o permiso'), ('personal', 'Motivo personal'), ('otro', 'Otro')]
    convocatoria = models.OneToOneField(Convocatoria, on_delete=models.CASCADE, related_name='recuperacion')
    estado = models.CharField(max_length=10, choices=ESTADOS, default=PENDIENTE)
    justificacion = models.CharField(max_length=12, choices=JUSTIFICACIONES, blank=True)
    modalidad = models.CharField(max_length=12, choices=MODALIDADES, blank=True)
    responsable = models.ForeignKey(PerfilCapacitacion, on_delete=models.PROTECT, null=True, blank=True,
                                    related_name='recuperaciones_a_cargo')
    fecha_prevista = models.DateField(null=True, blank=True)
    fecha_efectiva = models.DateField(null=True, blank=True)
    recurso_url = models.URLField('Material o enlace', blank=True)
    observacion = models.CharField(max_length=300, blank=True)
    evidencia = models.ForeignKey(Evidencia, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    actualizado = models.DateTimeField(auto_now=True)


class Examen(models.Model):
    BORRADOR, PUBLICADO, ARCHIVADO = 'borrador', 'publicado', 'archivado'
    ESTADOS = [(BORRADOR, 'Borrador'), (PUBLICADO, 'Publicado'), (ARCHIVADO, 'Archivado')]
    capacitacion = models.ForeignKey(Capacitacion, on_delete=models.CASCADE, related_name='examenes')
    version = models.PositiveSmallIntegerField(default=1)
    estado = models.CharField(max_length=10, choices=ESTADOS, default=BORRADOR)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    creado = models.DateTimeField(auto_now_add=True)
    # Cuándo llegó a RR. HH. Lo que arma RR. HH. cuenta como entregado al guardarlo; lo que arma el capacitador en
    # línea queda vacío mientras sea su borrador y se llena al tocar «Entregar a RR. HH.».
    entregado_en = models.DateTimeField(null=True, blank=True)
    publicado_en = models.DateTimeField(null=True, blank=True)

    # Examen que ya cuenta como entregado (publicado, archivado o borrador ya entregado).
    ENTREGADO = ~Q(estado='borrador') | Q(entregado_en__isnull=False)

    class Meta:
        ordering = ['capacitacion', '-version']
        constraints = [
            models.UniqueConstraint(fields=['capacitacion', 'version'], name='cap_examen_version_unica'),
            models.UniqueConstraint(fields=['capacitacion'], condition=Q(estado='publicado'),
                                    name='cap_un_examen_publicado'),
        ]


class Pregunta(models.Model):
    ALTERNATIVAS, VF, CORTA = 'alternativas', 'vf', 'corta'
    TIPOS = [(ALTERNATIVAS, 'Alternativas'), (VF, 'Verdadero / falso'), (CORTA, 'Respuesta corta')]
    examen = models.ForeignKey(Examen, on_delete=models.CASCADE, related_name='preguntas')
    orden = models.PositiveSmallIntegerField()
    tipo = models.CharField(max_length=12, choices=TIPOS, default=ALTERNATIVAS)
    texto = models.TextField()
    respuesta_corta = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ['orden']
        constraints = [models.UniqueConstraint(fields=['examen', 'orden'], name='cap_pregunta_orden_unico')]


class Opcion(models.Model):
    pregunta = models.ForeignKey(Pregunta, on_delete=models.CASCADE, related_name='opciones')
    orden = models.PositiveSmallIntegerField()
    texto = models.CharField(max_length=500)
    correcta = models.BooleanField(default=False)

    class Meta:
        ordering = ['orden']


class Resultado(models.Model):
    """Un envío por persona y versión (HU-LIMS-87). La nota la calcula el servidor."""
    convocatoria = models.ForeignKey(Convocatoria, on_delete=models.CASCADE, related_name='resultados')
    examen = models.ForeignKey(Examen, on_delete=models.PROTECT, related_name='resultados')
    reaccion = models.JSONField(help_text='Cinco valoraciones de 1 a 5.')
    aciertos = models.PositiveSmallIntegerField()
    nota = models.DecimalField(max_digits=4, decimal_places=2)
    eficaz = models.BooleanField()
    implementacion = models.TextField()
    enviado_en = models.DateTimeField(auto_now_add=True)
    anulado = models.BooleanField(default=False, help_text='El examen cambió de versión: no cuenta en indicadores.')
    # Seguimiento individual de quien no alcanzó el umbral (piloto: «Por retroalimentar»).
    retroalimentacion = models.TextField('Retroalimentación', blank=True)
    retroalimentado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                            blank=True, related_name='+')
    retroalimentado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-enviado_en']
        constraints = [models.UniqueConstraint(fields=['convocatoria', 'examen'], name='cap_un_envio_por_version')]


class Respuesta(models.Model):
    resultado = models.ForeignKey(Resultado, on_delete=models.CASCADE, related_name='respuestas')
    pregunta = models.ForeignKey(Pregunta, on_delete=models.PROTECT, related_name='+')
    valor = models.CharField(max_length=1000)
    correcta = models.BooleanField()

    class Meta:
        ordering = ['pregunta__orden']


class SolicitudReapertura(models.Model):
    PENDIENTE, APROBADA, RECHAZADA = 'pendiente', 'aprobada', 'rechazada'
    ESTADOS = [(PENDIENTE, 'Pendiente'), (APROBADA, 'Aprobada'), (RECHAZADA, 'Rechazada')]
    convocatoria = models.ForeignKey(Convocatoria, on_delete=models.CASCADE, related_name='reaperturas')
    examen = models.ForeignKey(Examen, on_delete=models.CASCADE, related_name='+')
    estado = models.CharField(max_length=10, choices=ESTADOS, default=PENDIENTE)
    creado = models.DateTimeField(auto_now_add=True)
    resuelta_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name='+')
    resuelta_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-creado']
        constraints = [models.UniqueConstraint(fields=['convocatoria', 'examen'], condition=Q(estado='pendiente'),
                                               name='cap_una_reapertura_pendiente')]


class Aviso(models.Model):
    """Campana y correo (HU-LIMS-90). `clave` evita repetir un aviso."""
    PENDIENTE, ENVIADO, FALLIDO, SIN_CORREO = 'pendiente', 'enviado', 'fallido', 'sin_correo'
    ESTADOS_CORREO = [(PENDIENTE, 'Pendiente'), (ENVIADO, 'Enviado'), (FALLIDO, 'Falló'), (SIN_CORREO, 'Sin correo')]
    perfil = models.ForeignKey(PerfilCapacitacion, on_delete=models.CASCADE, related_name='avisos')
    tipo = models.CharField(max_length=30)
    capacitacion = models.ForeignKey(Capacitacion, on_delete=models.CASCADE, null=True, blank=True,
                                     related_name='avisos')
    titulo = models.CharField(max_length=200)
    texto = models.CharField(max_length=500, blank=True)
    enlace = models.CharField(max_length=200, blank=True)
    clave = models.CharField(max_length=150, unique=True)
    creado = models.DateTimeField(auto_now_add=True)
    leido_en = models.DateTimeField(null=True, blank=True)
    correo_estado = models.CharField(max_length=10, choices=ESTADOS_CORREO, default=PENDIENTE)
    correo_enviado_en = models.DateTimeField(null=True, blank=True)
    correo_error = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ['-creado']


class EventoCapacitacion(models.Model):
    """Bitácora del servidor (HU-LIMS-92): actor, entidad, acción y cambios."""
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                              related_name='+')
    capacitacion = models.ForeignKey(Capacitacion, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name='eventos')
    entidad = models.CharField(max_length=40)
    entidad_id = models.PositiveBigIntegerField(null=True, blank=True)
    accion = models.CharField(max_length=120)
    cambios = models.JSONField(default=dict, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    momento = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-momento']


class ConfiguracionCapacitacion(models.Model):
    """Reglas de evaluación (piloto: Configuración). Una sola fila. Se copian a la capacitación al publicar su
    primer examen: cambiarlas después no altera las notas ya calculadas ni las versiones siguientes."""
    peso_reaccion = models.PositiveSmallIntegerField('Reacción (%)', default=20)
    umbral = models.DecimalField('Nota mínima sobre 5', max_digits=3, decimal_places=2, default=Decimal('4.00'))
    meses_espera = models.PositiveSmallIntegerField('Meses desde la capacitación', default=1)
    dias_ventana = models.PositiveSmallIntegerField('Días calendario para responder', default=5)
    # -1 = sin recordatorio, 0 = el último día, n = n días antes del cierre.
    dias_recordatorio = models.SmallIntegerField('Recordatorio', default=0)
    actualizado = models.DateTimeField(auto_now=True)
    actualizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                        related_name='+')

    class Meta:
        verbose_name = 'Configuración de capacitaciones'
        verbose_name_plural = 'Configuración de capacitaciones'

    @classmethod
    def actual(cls):
        return cls.objects.first() or cls()
