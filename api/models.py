"""Datos propios de la app móvil (VCF-APP)."""
from django.conf import settings
from django.db import models


class DispositivoMovil(models.Model):
    """Celular donde un usuario tiene la app abierta, para mandarle avisos push (HU-APP-09).

    El token lo entrega Firebase Cloud Messaging en el celular. Si el mismo
    celular entra con otra persona, el token pasa a esa persona.
    """
    ANDROID, IOS = 'android', 'ios'
    PLATAFORMAS = [(ANDROID, 'Android'), (IOS, 'iPhone')]

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='dispositivos_app')
    token = models.CharField(max_length=512, unique=True)
    plataforma = models.CharField(max_length=10, choices=PLATAFORMAS, default=ANDROID)
    activo = models.BooleanField(default=True, help_text='Se apaga solo cuando Firebase dice que el token ya no sirve.')
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'dispositivo de la app'
        verbose_name_plural = 'dispositivos de la app'

    def __str__(self):
        return f'{self.usuario} · {self.get_plataforma_display()}'
