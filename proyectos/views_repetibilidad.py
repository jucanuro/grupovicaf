"""Estudios de repetibilidad (HU-LIMS-53, DP-LIMS-22 C): σ por técnico y, de respaldo, la del laboratorio."""
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.utils import timezone

from trabajadores.models import TrabajadorProfile
from trabajadores.permissions import permiso_requerido, trabajador_tiene_permiso

from .models import EstudioRepetibilidad
from .views_compresion import PERMISO_EQUIPOS_EDITAR, PERMISO_EQUIPOS_VER, _perfil

CLASE = 'mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 bg-white text-sm'


class EstudioForm(forms.ModelForm):
    class Meta:
        model = EstudioRepetibilidad
        fields = ['tecnico', 'sigma_kgcm2', 'referencia', 'vigente_desde', 'vigente_hasta']
        widgets = {
            'vigente_desde': forms.DateInput(attrs={'type': 'date'}),
            'vigente_hasta': forms.DateInput(attrs={'type': 'date'}),
            'sigma_kgcm2': forms.NumberInput(attrs={'step': 'any', 'inputmode': 'decimal'}),
        }
        labels = {'vigente_hasta': "Vigente hasta (vacío si sigue vigente)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['tecnico'].queryset = TrabajadorProfile.objects.order_by('nombre_completo')
        self.fields['tecnico'].empty_label = "Laboratorio (para quien no tenga estudio propio)"
        self.fields['tecnico'].required = False
        for campo in self.fields.values():
            campo.widget.attrs.setdefault('class', CLASE)

    def clean_sigma_kgcm2(self):
        sigma = self.cleaned_data['sigma_kgcm2']
        if sigma <= 0:
            raise forms.ValidationError("σ debe ser mayor que cero.")
        return sigma

    def clean(self):
        datos = super().clean()
        desde, hasta = datos.get('vigente_desde'), datos.get('vigente_hasta')
        if desde and hasta and hasta < desde:
            self.add_error('vigente_hasta', "La vigencia termina antes de empezar.")
        return datos


@login_required
@permiso_requerido(PERMISO_EQUIPOS_VER)
def repetibilidad(request):
    puede_editar = trabajador_tiene_permiso(request.user, PERMISO_EQUIPOS_EDITAR)
    if request.method == 'POST':
        if not puede_editar:
            return HttpResponseForbidden("Solo quien puede editar equipos registra la repetibilidad.")
        form = EstudioForm(request.POST)
        if form.is_valid():
            estudio = form.save(commit=False)
            estudio.registrado_por = _perfil(request.user)
            estudio.save()
            messages.success(request, f"Estudio guardado: u_rep = {estudio.u_rep_kgcm2:.4f} kg/cm².")
            return redirect('proyectos:repetibilidad')
    else:
        form = EstudioForm(initial={'vigente_desde': timezone.localdate()}) if puede_editar else None
    hoy = timezone.localdate()
    estudios = list(EstudioRepetibilidad.objects.select_related('tecnico', 'registrado_por'))
    for e in estudios:
        e.vigente = e.vigente_desde <= hoy and (e.vigente_hasta is None or e.vigente_hasta >= hoy)
    return render(request, 'proyectos/repetibilidad.html', {
        'form': form, 'estudios': estudios, 'puede_editar': puede_editar,
    })
