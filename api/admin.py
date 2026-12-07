from django.contrib import admin

from .models import DispositivoMovil


@admin.register(DispositivoMovil)
class DispositivoMovilAdmin(admin.ModelAdmin):
    list_display = ('usuario', 'plataforma', 'activo', 'actualizado_en')
    list_filter = ('plataforma', 'activo')
    search_fields = ('usuario__username',)
    readonly_fields = ('token', 'creado_en', 'actualizado_en')
