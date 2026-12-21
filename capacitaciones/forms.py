from django import forms

from trabajadores.models import TrabajadorProfile

from . import reglas
from .models import Capacitacion, PerfilCapacitacion, Recuperacion, Reprogramacion

FECHA = forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')


def activos():
    return PerfilCapacitacion.objects.filter(activo=True).select_related('trabajador')


class PersonaChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return obj.nombre


class PersonasChoice(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj):
        return obj.nombre + (f' · {obj.cargo}' if obj.cargo else '')


class IngresarForm(forms.Form):
    correo = forms.EmailField(label='Correo', widget=forms.EmailInput(attrs={
        'autocomplete': 'email', 'autofocus': True, 'placeholder': 'nombre@grupovicaf.com'}))


class CodigoForm(forms.Form):
    codigo = forms.CharField(label='Código de 6 dígitos', max_length=12, widget=forms.TextInput(attrs={
        'inputmode': 'numeric', 'autocomplete': 'one-time-code', 'autofocus': True, 'pattern': '[0-9 ]*'}))


class CapacitacionForm(forms.ModelForm):
    capacitador = PersonaChoice(queryset=PerfilCapacitacion.objects.none(), required=False,
                                label='Capacitador (personal VICAF)')
    convocados = PersonasChoice(queryset=PerfilCapacitacion.objects.none(), required=False,
                                widget=forms.CheckboxSelectMultiple, label='Personal convocado')
    todos = forms.BooleanField(required=False, label='Convocar a todos los activos')

    class Meta:
        model = Capacitacion
        fields = ['tema', 'tipo', 'duracion_horas', 'fecha_programada', 'capacitador', 'capacitador_externo']
        widgets = {'fecha_programada': FECHA}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['capacitador'].queryset = activos()
        self.fields['convocados'].queryset = activos()
        if self.instance.pk:
            self.fields['fecha_programada'].disabled = True
            self.fields['fecha_programada'].help_text = 'Para cambiarla usa «Reprogramar».'
            self.initial.setdefault('convocados', list(self.instance.convocatorias.values_list('perfil_id', flat=True)))

    def clean(self):
        datos = super().clean()
        if not datos.get('capacitador') and not (datos.get('capacitador_externo') or '').strip():
            self.add_error('capacitador', 'Elige al capacitador o escribe el nombre del capacitador externo.')
        if datos.get('todos'):
            datos['convocados'] = list(activos())
        if not datos.get('convocados'):
            self.add_error('convocados', 'Convoca al menos a una persona.')
        return datos


class ReprogramarForm(forms.Form):
    fecha_nueva = forms.DateField(label='Fecha nueva', widget=FECHA)
    categoria = forms.ChoiceField(label='Categoría del motivo', choices=Reprogramacion.CATEGORIAS)
    motivo = forms.CharField(label='Motivo', max_length=200)
    detalle = forms.CharField(label='Detalle', required=False, widget=forms.Textarea(attrs={'rows': 3}))


class CancelarForm(forms.Form):
    motivo = forms.CharField(label='Motivo de la cancelación', max_length=200)


class EjecucionForm(forms.Form):
    fecha_real = forms.DateField(label='Fecha en que se dictó', widget=FECHA)
    asistentes = PersonasChoice(queryset=PerfilCapacitacion.objects.none(), widget=forms.CheckboxSelectMultiple,
                                label='Asistentes')
    foto = forms.FileField(label='Foto de la sesión', widget=forms.ClearableFileInput(attrs={'accept': 'image/*'}))
    registro = forms.FileField(label='Registro de asistencia firmado (foto o PDF)',
                               widget=forms.ClearableFileInput(attrs={'accept': 'image/*,application/pdf'}))

    def __init__(self, *args, capacitacion=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['asistentes'].queryset = activos()
        self.fields['fecha_real'].widget.attrs['max'] = reglas.hoy().isoformat()  # no futura, como el piloto
        if capacitacion is not None and not self.is_bound:
            self.initial['asistentes'] = list(capacitacion.convocatorias.values_list('perfil_id', flat=True))
            self.initial['fecha_real'] = capacitacion.fecha_programada


class EntregarExamenForm(forms.Form):
    examen = forms.FileField(label='Examen y clave de respuestas (PDF, Word, Excel o foto)')


class RecuperacionForm(forms.ModelForm):
    responsable = PersonaChoice(queryset=PerfilCapacitacion.objects.none(), required=False)
    archivo = forms.FileField(label='Evidencia de cumplimiento', required=False)

    class Meta:
        model = Recuperacion
        fields = ['estado', 'justificacion', 'modalidad', 'responsable', 'fecha_prevista', 'fecha_efectiva',
                  'recurso_url', 'observacion']
        widgets = {'fecha_prevista': FECHA, 'fecha_efectiva': FECHA}
        labels = {'justificacion': 'Justificación', 'fecha_prevista': 'Fecha prevista',
                  'fecha_efectiva': 'Fecha en que se recuperó', 'observacion': 'Observación (sin datos médicos)'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['responsable'].queryset = activos()


class ConfirmarRecuperacionForm(forms.Form):
    fecha_efectiva = forms.DateField(label='Fecha en que se recuperó', widget=FECHA)
    archivo = forms.FileField(label='Evidencia de cumplimiento', required=False)
    recurso_url = forms.URLField(label='Enlace al material', required=False)


class PersonaForm(forms.Form):
    trabajador = forms.ModelChoiceField(
        queryset=TrabajadorProfile.objects.none(), required=False, label='Ya trabaja en el LIMS',
        help_text='Elige si ya tiene usuario del LIMS. Si no, déjalo vacío y se crea solo para capacitaciones.')
    nombre = forms.CharField(label='Nombre completo', max_length=255, required=False)
    correo = forms.EmailField(label='Correo de acceso')
    cargo = forms.CharField(max_length=120, required=False)
    area = forms.CharField(label='Área', max_length=120, required=False)

    def __init__(self, *args, editar=False, **kwargs):
        super().__init__(*args, **kwargs)
        if editar:
            del self.fields['trabajador']
            del self.fields['nombre']
        else:
            self.fields['trabajador'].queryset = TrabajadorProfile.objects.filter(
                perfil_capacitacion__isnull=True, user__is_active=True).order_by('nombre_completo')

    def clean(self):
        datos = super().clean()
        if 'nombre' in self.fields and not datos.get('trabajador') and not (datos.get('nombre') or '').strip():
            self.add_error('nombre', 'Escribe el nombre o elige a la persona del LIMS.')
        return datos


class AmpliarForm(forms.Form):
    desde = forms.DateField(label='Nueva apertura', widget=FECHA)
