from django.contrib import admin

from .models import Aviso, Capacitacion, EventoCapacitacion, PerfilCapacitacion


@admin.register(PerfilCapacitacion)
class PerfilCapacitacionAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'correo_acceso', 'cargo', 'area', 'activo')
    list_filter = ('activo',)
    search_fields = ('trabajador__nombre_completo', 'correo_acceso')
    raw_id_fields = ('trabajador',)


@admin.register(Capacitacion)
class CapacitacionAdmin(admin.ModelAdmin):
    list_display = ('tema', 'tipo', 'fecha_programada', 'fecha_real', 'estado')
    list_filter = ('estado', 'tipo')
    search_fields = ('tema',)
    readonly_fields = ('peso_reaccion', 'umbral', 'dias_ventana', 'meses_espera')


@admin.register(Aviso)
class AvisoAdmin(admin.ModelAdmin):
    list_display = ('titulo', 'perfil', 'creado', 'correo_estado', 'leido_en')
    list_filter = ('correo_estado', 'tipo')
    readonly_fields = [f.name for f in Aviso._meta.fields]


@admin.register(EventoCapacitacion)
class EventoCapacitacionAdmin(admin.ModelAdmin):
    list_display = ('momento', 'accion', 'actor', 'capacitacion')
    readonly_fields = [f.name for f in EventoCapacitacion._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
