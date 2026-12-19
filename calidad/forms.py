from django import forms

from clientes.models import Cliente
from trabajadores.models import TrabajadorProfile

from .models import AccionNC, NoConformidad, Queja

CLASE = 'w-full rounded-lg border border-slate-300 px-3 py-2 text-sm'
SI_NO = [('', '—'), ('si', 'Sí'), ('no', 'No')]


def _estilar(form):
    for campo in form.fields.values():
        if not isinstance(campo.widget, (forms.RadioSelect, forms.CheckboxInput)):
            campo.widget.attrs.setdefault('class', CLASE)


def si_no(valor):
    return {'si': True, 'no': False}.get(valor)


class NuevaNCForm(forms.Form):
    origen = forms.ChoiceField(choices=NoConformidad.ORIGENES, label="Origen")
    descripcion = forms.CharField(widget=forms.Textarea(attrs={'rows': 4}), min_length=10, label="¿Qué pasó?")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _estilar(self)


class ImpactoForm(forms.Form):
    afecta_resultados = forms.ChoiceField(choices=SI_NO, label="¿Afecta resultados ya entregados?")
    avisar_cliente = forms.ChoiceField(choices=SI_NO, label="¿Se avisará al cliente?")
    evaluacion_impacto = forms.CharField(widget=forms.Textarea(attrs={'rows': 3}), required=False,
                                         label="Evaluación del impacto")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _estilar(self)


class CausaForm(forms.Form):
    analisis_causa = forms.CharField(widget=forms.Textarea(attrs={'rows': 3}), label="Análisis de causa")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _estilar(self)


class AccionForm(forms.Form):
    tipo = forms.ChoiceField(choices=AccionNC.TIPOS)
    descripcion = forms.CharField(widget=forms.Textarea(attrs={'rows': 2}), label="Acción")
    responsable = forms.ModelChoiceField(queryset=TrabajadorProfile.objects.filter(user__is_active=True)
                                         .order_by('nombre_completo'))
    fecha_limite = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}), label="Fecha límite")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _estilar(self)


class VerificacionForm(forms.Form):
    verificacion_fecha = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}), label="Fecha")
    verificacion_resultado = forms.ChoiceField(choices=NoConformidad.RESULTADOS_VERIFICACION,
                                               label="¿Las acciones fueron eficaces?")
    verificacion_detalle = forms.CharField(widget=forms.Textarea(attrs={'rows': 2}), required=False,
                                           label="Cómo se verificó")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _estilar(self)


class NuevaQuejaForm(forms.Form):
    cliente = forms.ModelChoiceField(queryset=Cliente.objects.order_by('razon_social'))
    canal = forms.ChoiceField(choices=[c for c in Queja.CANALES if c[0] != 'portal'])
    fecha_recepcion = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}), label="Fecha de recepción")
    contacto = forms.CharField(max_length=150, required=False, label="Quién la presentó")
    correo_contacto = forms.EmailField(required=False, label="Correo para responder")
    descripcion = forms.CharField(widget=forms.Textarea(attrs={'rows': 4}), min_length=10, label="Queja")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _estilar(self)


class DecisionQuejaForm(forms.Form):
    procede = forms.ChoiceField(choices=SI_NO, label="¿Procede?")
    motivo_decision = forms.CharField(widget=forms.Textarea(attrs={'rows': 2}), label="Motivo")
    responsable = forms.ModelChoiceField(queryset=TrabajadorProfile.objects.filter(user__is_active=True)
                                         .order_by('nombre_completo'), required=False,
                                         label="Responsable (vacío = tú)")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _estilar(self)


class RespuestaQuejaForm(forms.Form):
    respuesta = forms.CharField(widget=forms.Textarea(attrs={'rows': 4}), label="Respuesta al cliente")
    enviar = forms.BooleanField(required=False, initial=True, label="Enviar la respuesta por correo")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _estilar(self)
