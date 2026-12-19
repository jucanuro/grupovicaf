from django.contrib import admin

from .models import AccionNC, BitacoraCalidad, NoConformidad, Queja


class AccionInline(admin.TabularInline):
    model = AccionNC
    extra = 0
    readonly_fields = ('hecha_en', 'creada_en')


@admin.register(NoConformidad)
class NoConformidadAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'origen', 'estado', 'fecha_deteccion', 'equipo', 'solicitud')
    list_filter = ('estado', 'origen')
    search_fields = ('codigo', 'descripcion')
    readonly_fields = ('codigo', 'creada_en', 'cerrada_en')
    inlines = [AccionInline]


@admin.register(Queja)
class QuejaAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'cliente', 'canal', 'estado', 'procede', 'fecha_recepcion')
    list_filter = ('estado', 'canal', 'procede')
    search_fields = ('codigo', 'descripcion', 'cliente__razon_social')
    readonly_fields = ('codigo', 'creada_en', 'cerrada_en', 'respondida_en')


@admin.register(BitacoraCalidad)
class BitacoraCalidadAdmin(admin.ModelAdmin):
    list_display = ('fecha', 'nc', 'queja', 'usuario', 'accion')
    readonly_fields = [f.name for f in BitacoraCalidad._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
