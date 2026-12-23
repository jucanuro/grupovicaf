import re

from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.utils.html import format_html

from trabajadores.models import TrabajadorProfile

from . import reglas
from .models import Capacitacion, PerfilCapacitacion, Recuperacion, Reprogramacion

FECHA = forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')
HORA = forms.TimeInput(attrs={'type': 'time'}, format='%H:%M')  # sin step: cualquier minuto tecleado es válido


def activos():
    return PerfilCapacitacion.objects.filter(activo=True).select_related('trabajador')


class PersonaChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return obj.nombre


class PersonasChoice(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj):
        return obj.nombre + (f' · {obj.cargo}' if obj.cargo else '')


class CheckboxPersonas(forms.CheckboxSelectMultiple):
    """Cada casilla lleva nombre, cargo y correo para el selector con etiquetas y autocompletado (JS)."""
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        opcion = super().create_option(name, value, label, selected, index, subindex, attrs)
        perfil = getattr(value, 'instance', None)
        if perfil is not None:
            opcion['attrs'].update({'data-nombre': perfil.nombre, 'data-correo': perfil.correo_acceso,
                                    'data-cargo': perfil.cargo or ''})
        return opcion


def correo_lims(trabajador):
    return (trabajador.correo_contacto or trabajador.user.email or '').strip().lower()


def personal_lims_sin_perfil():
    """Personal del LIMS (usuario activo, con correo) que aún no está en capacitaciones."""
    from django.db.models import Q
    return (TrabajadorProfile.objects.filter(user__is_active=True, perfil_capacitacion__isnull=True)
            .filter(Q(correo_contacto__gt='') | Q(user__email__gt='')).select_related('user', 'rol')
            .order_by('nombre_completo'))


class CheckboxLims(forms.CheckboxSelectMultiple):
    """Personal del LIMS que se puede convocar: al guardar se le da de alta en capacitaciones con su ficha."""
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        opcion = super().create_option(name, value, label, selected, index, subindex, attrs)
        t = getattr(value, 'instance', None)
        if t is not None:
            opcion['attrs'].update({'data-nombre': t.nombre_completo, 'data-correo': correo_lims(t),
                                    'data-cargo': t.rol.nombre if t.rol_id else '', 'data-lims': '1'})
        return opcion


class LimsChoice(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj):
        return format_html('{}<br><small>{} · del LIMS, se agrega al personal de capacitaciones</small>',
                           obj.nombre_completo, correo_lims(obj))


class ConvocadosChoice(PersonasChoice):
    """Nombre · cargo y, debajo, el correo (para buscar y para reconocer a quién se convoca)."""
    def label_from_instance(self, obj):
        return format_html('{}<br><small>{}</small>', super().label_from_instance(obj), obj.correo_acceso)


class IngresarForm(forms.Form):
    correo = forms.EmailField(label='Correo', widget=forms.EmailInput(attrs={
        'autocomplete': 'email', 'autofocus': True, 'placeholder': 'nombre@grupovicaf.com'}))


class CodigoForm(forms.Form):
    codigo = forms.CharField(label='Código de 6 dígitos', max_length=12, widget=forms.TextInput(attrs={
        'inputmode': 'numeric', 'autocomplete': 'one-time-code', 'autofocus': True, 'pattern': '[0-9 ]*'}))


class CapacitacionForm(forms.ModelForm):
    capacitador = PersonaChoice(queryset=PerfilCapacitacion.objects.none(), required=False,
                                label='Capacitador (personal VICAF)')
    convocados = ConvocadosChoice(queryset=PerfilCapacitacion.objects.none(), required=False,
                                  widget=CheckboxPersonas, label='Personal convocado')
    todos = forms.BooleanField(required=False, label='Convocar a todos los activos')
    del_lims = LimsChoice(queryset=TrabajadorProfile.objects.none(), required=False, widget=CheckboxLims,
                          label='Personal del LIMS (aún no está en capacitaciones)')
    por_correo = forms.CharField(
        required=False, label='Convocar por correo', widget=forms.Textarea(attrs={
            'rows': 2, 'placeholder': 'ana@grupovicaf.com, luis@grupovicaf.com'}),
        help_text='Pega uno o varios correos del personal (separados por coma, espacio o salto de línea). '
                  'Quien aún no está en el personal se da de alta primero en Personal, como en el piloto.')

    class Meta:
        model = Capacitacion
        # La hora no va en el plan anual (Decisión Gerente 2026-12-22): se define después en la ficha.
        fields = ['tema', 'clasificacion', 'tipo', 'duracion_horas', 'fecha_programada', 'capacitador',
                  'capacitador_externo']
        widgets = {'fecha_programada': FECHA}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['capacitador'].queryset = activos()
        self.fields['convocados'].queryset = activos()
        self.fields['del_lims'].queryset = personal_lims_sin_perfil()
        self.fields['clasificacion'].required = True  # como el piloto; lo viejo puede seguir vacío en la base
        self.fields['tipo'].label = 'Origen'
        self.fields['tipo'].help_text = 'Interna, externa o réplica interna de una externa.'
        if self.instance.capacitador_id:  # quien ya dictó sigue elegible aunque hoy esté de baja
            self.fields['capacitador'].queryset = activos() | PerfilCapacitacion.objects.filter(
                pk=self.instance.capacitador_id)
        if self.instance.pk:
            self.fields['fecha_programada'].disabled = True
            self.fields['fecha_programada'].help_text = 'Para cambiarla usa «Reprogramar».'
        if self.solo_datos:
            # Ya dictada o cancelada: se corrigen sus datos; la convocatoria y la asistencia quedan como están.
            self.fields['fecha_programada'].help_text = ''
            for campo in ('convocados', 'todos', 'del_lims', 'por_correo'):
                del self.fields[campo]
            return
        if self.instance.pk:
            self.initial.setdefault('convocados', list(self.instance.convocatorias.values_list('perfil_id', flat=True)))

    @property
    def solo_datos(self):
        return bool(self.instance.pk) and self.instance.estado != Capacitacion.PROGRAMADA

    def clean_por_correo(self):
        """Correos pegados → perfiles activos. Como el piloto, solo se convoca a personal registrado y activo:
        un correo desconocido o de baja no se convoca (RR. HH. lo da de alta o lo reactiva en Personal)."""
        correos, malos = [], []
        for c in re.split(r'[\s,;]+', (self.cleaned_data.get('por_correo') or '').strip().lower()):
            if not c:
                continue
            try:
                validate_email(c)
            except ValidationError:
                malos.append(c)
                continue
            if c not in correos:
                correos.append(c)
        if malos:
            raise ValidationError('Correo no válido: ' + ', '.join(malos[:5]))
        existentes = {p.correo_acceso: p for p in
                      PerfilCapacitacion.objects.filter(correo_acceso__in=correos).select_related('trabajador')}
        errores = []
        desconocidos = [c for c in correos if c not in existentes]
        if desconocidos:
            errores.append('No está en el personal (dalo de alta en Personal): ' + ', '.join(desconocidos))
        de_baja = [c for c, p in existentes.items() if not p.activo]
        if de_baja:
            errores.append('Está de baja (reactívalo en Personal): ' + ', '.join(de_baja))
        if errores:
            raise ValidationError(errores)
        return list(existentes.values())

    def clean(self):
        datos = super().clean()
        if not datos.get('capacitador') and not (datos.get('capacitador_externo') or '').strip():
            self.add_error('capacitador', 'Elige al capacitador o escribe el nombre del capacitador externo.')
        if self.solo_datos:
            datos['convocados'] = None
            return datos
        convocados = list(activos()) if datos.get('todos') else list(datos.get('convocados') or [])
        nuevos = list(datos.get('del_lims') or [])
        usados = set(PerfilCapacitacion.objects.filter(correo_acceso__in=[correo_lims(t) for t in nuevos])
                     .values_list('correo_acceso', flat=True))
        if usados:
            self.add_error('del_lims', 'Ese correo ya lo usa otra persona en capacitaciones: ' + ', '.join(sorted(usados)))
        datos['del_lims'] = nuevos
        ya = {p.pk for p in convocados}
        convocados += [p for p in (datos.get('por_correo') or []) if p.pk not in ya]
        datos['convocados'] = convocados
        if not convocados and not nuevos and 'por_correo' not in self.errors:
            self.add_error('convocados', 'Convoca al menos a una persona.')
        return datos


class ReprogramarForm(forms.Form):
    fecha_nueva = forms.DateField(label='Fecha nueva', widget=FECHA)
    hora_nueva = forms.TimeField(label='Hora nueva', widget=HORA, required=False,
                                 help_text='Opcional. Vacía: se mantiene la hora que tenga.')
    categoria = forms.ChoiceField(label='Categoría del motivo', choices=Reprogramacion.CATEGORIAS)
    motivo = forms.CharField(label='Motivo', max_length=200)
    detalle = forms.CharField(label='Detalle', required=False, widget=forms.Textarea(attrs={'rows': 3}))


class CancelarForm(forms.Form):
    motivo = forms.CharField(label='Motivo de la cancelación', max_length=200)


class CorregirEvidenciaForm(forms.Form):
    """Solo RR. HH.: cambia el archivo (y, entre registro firmado y examen, el tipo) de una evidencia ya subida."""
    tipo = forms.ChoiceField(label='Tipo', required=False)
    archivo = forms.FileField(label='Archivo nuevo', required=False,
                              help_text='Déjalo vacío para conservar el actual. El anterior queda guardado.')
    motivo = forms.CharField(label='Motivo de la corrección', max_length=200)

    def __init__(self, *args, evidencia=None, **kwargs):
        super().__init__(*args, **kwargs)
        from .models import Evidencia
        from .operaciones import TIPOS_INTERCAMBIABLES
        if evidencia is not None and evidencia.tipo in TIPOS_INTERCAMBIABLES:
            self.fields['tipo'].choices = [(k, v) for k, v in Evidencia.TIPOS if k in TIPOS_INTERCAMBIABLES]
            self.fields['tipo'].initial = evidencia.tipo
        else:
            del self.fields['tipo']


# Fotos de la sesión: varias por envío, como etiquetas (pedido de RR. HH., 2026-12-22). Sin tope fijo de fotos por
# capacitación; por envío se acepta hasta MAX_FOTOS para no saturar el servidor (cada una hasta 10 MB).
MAX_FOTOS = 30


class VariosArchivos(forms.ClearableFileInput):
    allow_multiple_selected = True


class VariasFotosField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault('widget', VariosArchivos(attrs={'accept': 'image/*', 'multiple': True, 'data-fotos': ''}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        unico = super().clean
        if isinstance(data, (list, tuple)) and data:
            if len(data) > MAX_FOTOS:
                raise ValidationError(f'Sube hasta {MAX_FOTOS} fotos a la vez.')
            return [unico(d, initial) for d in data]
        resultado = unico(data, initial)
        return [resultado] if resultado else []


class FotosForm(forms.Form):
    fotos = VariasFotosField(label='Fotos de la sesión')


class EjecucionForm(forms.Form):
    fecha_real = forms.DateField(label='Fecha en que se dictó', widget=FECHA)
    asistentes = PersonasChoice(queryset=PerfilCapacitacion.objects.none(), widget=forms.CheckboxSelectMultiple,
                                label='Asistentes')
    fotos = VariasFotosField(label='Fotos de la sesión', help_text='Agrega una o varias; puedes sumar más después.')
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


class SelectFicha(forms.Select):
    """Cada opción lleva nombre y correo de la ficha del LIMS para llenar el formulario solo (JS)."""
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        opcion = super().create_option(name, value, label, selected, index, subindex, attrs)
        t = getattr(value, 'instance', None)
        if t is not None:
            opcion['attrs'].update({'data-nombre': t.nombre_completo, 'data-correo': correo_lims(t)})
        return opcion


class FichaChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f'{obj.nombre_completo} · {correo_lims(obj) or "sin correo"}'


class PersonaForm(forms.Form):
    trabajador = FichaChoice(
        queryset=TrabajadorProfile.objects.none(), required=False, label='Ya trabaja en el LIMS',
        widget=SelectFicha(attrs={'data-ficha-lims': '1'}),
        help_text='Al elegirlo se llenan su nombre y correo con los de su ficha. Si no está en el LIMS, déjalo vacío '
                  'y escribe sus datos.')
    nombre = forms.CharField(label='Nombre completo', max_length=255, required=False)
    correo = forms.EmailField(label='Correo de acceso', required=False)
    cargo = forms.CharField(max_length=120, required=False)
    area = forms.CharField(label='Área', max_length=120, required=False)

    def __init__(self, *args, editar=False, **kwargs):
        super().__init__(*args, **kwargs)
        if editar:
            del self.fields['trabajador']
            del self.fields['nombre']
        else:
            self.fields['trabajador'].queryset = TrabajadorProfile.objects.filter(
                perfil_capacitacion__isnull=True, user__is_active=True).select_related('user').order_by(
                'nombre_completo')

    def clean(self):
        datos = super().clean()
        t = datos.get('trabajador')
        if 'nombre' in self.fields and not t and not (datos.get('nombre') or '').strip():
            self.add_error('nombre', 'Escribe el nombre o elige a la persona del LIMS.')
        if t and not datos.get('correo') and correo_lims(t):
            datos['correo'] = correo_lims(t)  # el de su ficha, si no se escribió otro
        if not datos.get('correo') and 'correo' not in self.errors:
            self.add_error('correo', 'Escribe el correo al que le llegará el código.')
        return datos


class AmpliarForm(forms.Form):
    desde = forms.DateField(label='Nueva apertura', widget=FECHA)


class HoraForm(forms.Form):
    hora_inicio = forms.TimeField(label='Hora de inicio', widget=HORA)


class ConfiguracionForm(forms.ModelForm):
    """Reglas de evaluación (piloto: Configuración). Se aplican al publicar el primer examen de cada capacitación."""
    RECORDATORIOS = [(-1, 'Desactivado'), (0, 'El último día'), (1, '1 día antes'), (2, '2 días antes'),
                     (3, '3 días antes')]
    dias_recordatorio = forms.TypedChoiceField(label='Recordatorio', choices=RECORDATORIOS, coerce=int)

    class Meta:
        from .models import ConfiguracionCapacitacion
        model = ConfiguracionCapacitacion
        fields = ['peso_reaccion', 'umbral', 'meses_espera', 'dias_ventana', 'dias_recordatorio']
        help_texts = {
            'peso_reaccion': 'El conocimiento pesa el resto. La implementación no suma puntos.',
            'meses_espera': 'Con 0 meses la evaluación se habilita desde la fecha de ejecución.',
            'dias_ventana': 'La apertura cuenta como primer día.',
        }

    def clean_peso_reaccion(self):
        v = self.cleaned_data['peso_reaccion']
        if not 0 <= v <= 100:
            raise ValidationError('Entre 0 y 100.')
        return v

    def clean_umbral(self):
        v = self.cleaned_data['umbral']
        if not 0 <= v <= 5:
            raise ValidationError('Entre 0 y 5.')
        return v

    def clean_meses_espera(self):
        v = self.cleaned_data['meses_espera']
        if v > 12:
            raise ValidationError('Hasta 12 meses.')
        return v

    def clean_dias_ventana(self):
        v = self.cleaned_data['dias_ventana']
        if not 1 <= v <= 365:
            raise ValidationError('Entre 1 y 365 días.')
        return v
