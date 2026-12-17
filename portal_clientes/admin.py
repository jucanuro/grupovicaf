"""Revisión de accesos del portal desde el LIMS (admin de laboratorio.)."""
from django.contrib import admin, messages

from . import gestion
from .models import CuentaPortal, EventoPortal, InvitacionPortal, MembresiaCliente, RespuestaCotizacion


@admin.register(MembresiaCliente)
class MembresiaClienteAdmin(admin.ModelAdmin):
    list_display = ('persona', 'correo', 'ruc', 'razon_social_declarada', 'cliente', 'cargo', 'rol', 'estado',
                    'coincide_contacto', 'creado_en')
    list_filter = ('estado', 'coincide_contacto', 'rol')
    search_fields = ('ruc', 'razon_social_declarada', 'cuenta__user__email', 'cuenta__user__first_name',
                     'cuenta__user__last_name', 'cliente__razon_social')
    autocomplete_fields = ('cliente',)
    readonly_fields = ('cuenta', 'ruc', 'razon_social_declarada', 'coincide_contacto', 'aprobado_por',
                       'aprobado_en', 'creado_en')
    actions = ('aprobar', 'rechazar', 'revocar')

    @admin.display(description="Persona")
    def persona(self, obj):
        return obj.cuenta.user.get_full_name()

    @admin.display(description="Correo")
    def correo(self, obj):
        return obj.cuenta.user.email

    @admin.action(description="Aprobar acceso (avisa por correo)")
    def aprobar(self, request, queryset):
        aprobadas = 0
        for m in queryset.select_related('cuenta__user', 'cliente'):
            if m.cliente_id is None:
                messages.warning(request, f"{m.ruc}: primero elige el cliente (el RUC aún no es cliente).")
                continue
            gestion.aprobar(m, request.user)
            aprobadas += 1
        if aprobadas:
            messages.success(request, f"{aprobadas} acceso(s) aprobado(s).")

    @admin.action(description="Rechazar solicitud")
    def rechazar(self, request, queryset):
        n = queryset.exclude(estado=MembresiaCliente.ACTIVA).update(estado=MembresiaCliente.RECHAZADA)
        messages.success(request, f"{n} solicitud(es) rechazada(s).")

    @admin.action(description="Revocar acceso")
    def revocar(self, request, queryset):
        n = queryset.filter(estado=MembresiaCliente.ACTIVA).update(estado=MembresiaCliente.REVOCADA)
        messages.success(request, f"{n} acceso(s) revocado(s).")


@admin.register(CuentaPortal)
class CuentaPortalAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'dni', 'celular', 'correo_verificado_en', 'creado_en')
    search_fields = ('user__email', 'user__first_name', 'user__last_name', 'dni')
    readonly_fields = ('user', 'correo_verificado_en', 'acepta_terminos_en', 'creado_en')


@admin.register(RespuestaCotizacion)
class RespuestaCotizacionAdmin(admin.ModelAdmin):
    list_display = ('cotizacion', 'decision', 'cuenta', 'motivo', 'revisada', 'creado_en')
    list_filter = ('decision', 'revisada')
    search_fields = ('cotizacion__numero_oferta', 'cuenta__user__email')
    readonly_fields = ('cotizacion', 'cuenta', 'decision', 'motivo', 'orden_compra', 'ip', 'creado_en')


@admin.register(EventoPortal)
class EventoPortalAdmin(admin.ModelAdmin):
    list_display = ('creado_en', 'accion', 'detalle', 'cuenta', 'cliente', 'ip')
    list_filter = ('accion',)
    search_fields = ('detalle', 'cuenta__user__email')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(InvitacionPortal)
class InvitacionPortalAdmin(admin.ModelAdmin):
    list_display = ('correo', 'cliente', 'rol', 'estado', 'invitado_por', 'creado_en', 'vence_en')
    list_filter = ('rol', 'cancelada')
    search_fields = ('correo', 'cliente__razon_social')
    readonly_fields = ('token', 'creado_en', 'usada_en')
