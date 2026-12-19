"""Formularios del ensayo de compresión: datos FOR-004 de la probeta
(HU-LIMS-11), equipos (HU-LIMS-12) y sesión de ensayo (HU-LIMS-13)."""
from decimal import Decimal

from django import forms
from django.utils import timezone

from .models import Equipo, MuestraDetalle, SesionEnsayo

CLASE_CAMPO = 'mt-1 w-full rounded-xl border border-slate-300 px-3 py-2.5 text-base bg-white'


def _estilar(form):
    for campo in form.fields.values():
        campo.widget.attrs.setdefault('class', CLASE_CAMPO)


MPA_A_KGCM2 = Decimal('10.1972')


class DatosProbetaForm(forms.ModelForm):
    # El formato FOR-009 marca f'c en kg/cm² o en MPa: se guarda siempre en kg/cm².
    fc_unidad = forms.ChoiceField(
        choices=[('kgcm2', 'kg/cm²'), ('mpa', 'MPa')], initial='kgcm2', required=False,
        label="Unidad de f'c",
    )

    class Meta:
        model = MuestraDetalle
        fields = [
            'codigo_cliente', 'elemento_estructural', 'fc_diseno',
            'fecha_fabricacion', 'hora_moldeo', 'edad_ensayo_dias', 'material', 'tipo_probeta',
            'estandar_probeta',
        ]
        widgets = {
            'fecha_fabricacion': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'hora_moldeo': forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'),
            'fc_diseno': forms.NumberInput(attrs={'step': '0.01', 'min': '0', 'inputmode': 'decimal'}),
            'edad_ensayo_dias': forms.NumberInput(attrs={'min': '0', 'inputmode': 'numeric'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _estilar(self)
        self.fields['fc_diseno'].label = "f'c (kg/cm²)"
        self.fields['codigo_cliente'].label = "ID de la muestra (del cliente)"
        self.fields['fecha_fabricacion'].label = "Fabricación"
        self.fields['edad_ensayo_dias'].label = "Edad (días)"

    def clean(self):
        datos = super().clean()
        fc = datos.get('fc_diseno')
        if fc is not None and datos.get('fc_unidad') == 'mpa':
            datos['fc_diseno'] = (fc * MPA_A_KGCM2).quantize(Decimal('0.01'))
        return datos

    def clean_fecha_fabricacion(self):
        fecha = self.cleaned_data.get('fecha_fabricacion')
        if fecha and fecha > timezone.localdate():
            raise forms.ValidationError("La fecha de fabricación no puede ser futura.")
        return fecha


class DatosClienteProbetaForm(DatosProbetaForm):
    """Lo que el técnico copia de la solicitud al empezar: los datos que da el cliente."""
    class Meta(DatosProbetaForm.Meta):
        fields = ['codigo_cliente', 'elemento_estructural', 'fc_diseno', 'fecha_fabricacion', 'hora_moldeo', 'edad_ensayo_dias']

    field_order = ['codigo_cliente', 'elemento_estructural', 'fc_diseno', 'fc_unidad', 'fecha_fabricacion', 'edad_ensayo_dias']


class EquipoForm(forms.ModelForm):
    class Meta:
        model = Equipo
        fields = [
            'codigo', 'nombre', 'tipo', 'marca', 'modelo', 'serie', 'ubicacion', 'responsable', 'estado',
            'fecha_calibracion', 'vence_calibracion', 'certificado',
            'frecuencia_calibracion_meses', 'frecuencia_verificacion_meses', 'frecuencia_mantenimiento_meses',
            'proxima_verificacion', 'proximo_mantenimiento', 'activo',
        ]
        widgets = {
            'fecha_calibracion': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'vence_calibracion': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'proxima_verificacion': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'proximo_mantenimiento': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _estilar(self)
        self.fields['activo'].widget.attrs['class'] = 'h-5 w-5 rounded border-slate-300'
        if 'estado' in self.fields:
            self.fields['estado'].required = False  # vacío = se conserva (o «operativo» si es nuevo)

    def clean(self):
        datos = super().clean()
        if 'estado' in self.fields and not datos.get('estado'):
            datos['estado'] = self.instance.estado or 'operativo'
        cal, vence = datos.get('fecha_calibracion'), datos.get('vence_calibracion')
        if cal and vence and vence < cal:
            self.add_error('vence_calibracion', "El vencimiento no puede ser anterior a la calibración.")
        # HU-LIMS-71: con frecuencia y sin vencimiento, se calcula desde la última calibración.
        frecuencia = datos.get('frecuencia_calibracion_meses')
        if cal and frecuencia and not vence:
            from .models import _sumar_meses
            datos['vence_calibracion'] = _sumar_meses(cal, frecuencia)
        return datos


class EventoEquipoForm(forms.ModelForm):
    """HU-LIMS-71: verificación, mantenimiento o cambio de estado en la hoja de vida."""
    class Meta:
        from .models import EventoEquipo
        model = EventoEquipo
        fields = ['tipo', 'fecha', 'resultado', 'estado_nuevo', 'descripcion', 'adjunto']
        widgets = {
            'fecha': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'descripcion': forms.Textarea(attrs={'rows': 3}),
        }

    EXTENSIONES = ('.pdf', '.jpg', '.jpeg', '.png', '.xlsx', '.xls', '.docx')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _estilar(self)
        self.fields['tipo'].choices = [c for c in self.fields['tipo'].choices if c[0] != 'calibracion']

    def clean_adjunto(self):
        archivo = self.cleaned_data.get('adjunto')
        if archivo and hasattr(archivo, 'name'):
            import os
            if os.path.splitext(archivo.name)[1].lower() not in self.EXTENSIONES:
                raise forms.ValidationError("Sube un PDF, una imagen, un Excel o un Word.")
            if archivo.size > 15 * 1024 * 1024:
                raise forms.ValidationError("El archivo pasa de 15 MB.")
        return archivo

    def clean(self):
        datos = super().clean()
        tipo = datos.get('tipo')
        if tipo in ('verificacion', 'mantenimiento') and not datos.get('resultado'):
            self.add_error('resultado', "Indica si resultó conforme o no conforme.")
        if tipo == 'estado' and not datos.get('estado_nuevo'):
            self.add_error('estado_nuevo', "Elige el estado nuevo del equipo.")
        return datos


def _tiene_ajuste_ambiente(equipo, fecha):
    """¿El termohigrómetro tiene certificado vigente con puntos válidos de T y HR? (REQ-LIMS-R10)"""
    from .certificados import SinCertificado, ajustes_ambiente
    from .models import CertificadoCalibracion
    cert = CertificadoCalibracion.vigente_a(equipo, fecha)
    if cert is None:
        return False
    try:
        ajustes_ambiente(cert.datos)
    except SinCertificado:
        return False
    return True


class AbrirSesionForm(forms.ModelForm):
    class Meta:
        model = SesionEnsayo
        fields = (['fecha', 'temperatura_inicial', 'humedad_inicial']
                  + [c for c, _ in SesionEnsayo.EQUIPOS + SesionEnsayo.ACCESORIOS] + ['neopreno_usos'])
        widgets = {
            'fecha': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'temperatura_inicial': forms.NumberInput(attrs={'step': '0.1', 'inputmode': 'decimal'}),
            'humedad_inicial': forms.NumberInput(attrs={'step': '0.1', 'inputmode': 'decimal'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _estilar(self)
        hoy = timezone.localdate()
        self.fields['fecha'].widget.attrs['max'] = hoy.isoformat()
        etiquetas = dict(Equipo.TIPOS)
        for campo, tipo in SesionEnsayo.EQUIPOS + SesionEnsayo.ACCESORIOS:
            disponibles = Equipo.disponibles(tipo, hoy)
            self.fields[campo].queryset = disponibles
            self.fields[campo].required = True
            self.fields[campo].label = etiquetas[tipo]
            self.fields[campo].empty_label = "Elige…"
            if not self.is_bound and disponibles.count() == 1:
                self.initial[campo] = disponibles.first().pk
        self.fields['neopreno_usos'].required = True
        self.fields['neopreno_usos'].label = "N.º de usos de neoprenos"
        self.fields['neopreno_usos'].widget.attrs.update({'placeholder': 'Ej.: 59-60', 'maxlength': '20'})
        # Comprobación funcional de equipos (Sí / No por pregunta).
        for clave, equipo, pregunta, _ in SesionEnsayo.COMPROBACION:
            self.fields['comp_' + clave] = forms.TypedChoiceField(
                label=pregunta, choices=[('1', 'Sí'), ('0', 'No')], widget=forms.RadioSelect,
                coerce=lambda v: v == '1', error_messages={'required': "Responde Sí o No."},
            )
            self.fields['comp_' + clave].equipo = equipo

    def campos_comprobacion(self):
        return [self['comp_' + clave] for clave, _, _, _ in SesionEnsayo.COMPROBACION]

    def clean_fecha(self):
        fecha = self.cleaned_data['fecha']
        if fecha > timezone.localdate():
            raise forms.ValidationError("La fecha no puede ser futura.")
        return fecha

    def clean(self):
        datos = super().clean()
        _validar_ambiente(self, datos, 'temperatura_inicial', 'humedad_inicial')
        for clave, equipo, _, esperado in SesionEnsayo.COMPROBACION:
            respuesta = datos.get('comp_' + clave)
            if respuesta is not None and respuesta != esperado:
                self.add_error('comp_' + clave, f"{equipo} no pasa la comprobación: no se puede ensayar con él. "
                                                "Avisa al supervisor.")
        fecha = datos.get('fecha')
        if fecha:
            for campo, _ in SesionEnsayo.EQUIPOS + SesionEnsayo.ACCESORIOS:
                equipo = datos.get(campo)
                if equipo and equipo.vencido(fecha):
                    self.add_error(campo, f"{equipo.codigo} tiene la calibración vencida para esa fecha.")
                elif equipo and not equipo.operativo:
                    # HU-LIMS-71: fuera de servicio, en calibración o en mantenimiento.
                    self.add_error(campo, f"{equipo.codigo} está {equipo.get_estado_display().lower()}: no se puede usar.")
            termo = datos.get('termohigrometro')
            if termo and not self.errors and not _tiene_ajuste_ambiente(termo, fecha):
                # REQ-LIMS-R10: sin puntos de calibración no se abre la sesión.
                self.add_error('termohigrometro', f"{termo.codigo} no tiene certificado vigente con puntos "
                                                  f"de T y HR para el {fecha:%d/%m/%Y}.")
        return datos

    def save(self, commit=True):
        sesion = super().save(commit=False)
        sesion.comprobacion = {
            clave: self.cleaned_data['comp_' + clave] for clave, _, _, _ in SesionEnsayo.COMPROBACION
        }
        sesion.corregir_ambiente()  # REQ-LIMS-R08: lectura cruda y corregida
        if commit:
            sesion.save()
        return sesion


class CerrarSesionForm(forms.ModelForm):
    class Meta:
        model = SesionEnsayo
        fields = ['temperatura_final', 'humedad_final']
        widgets = {
            'temperatura_final': forms.NumberInput(attrs={'step': '0.1', 'inputmode': 'decimal'}),
            'humedad_final': forms.NumberInput(attrs={'step': '0.1', 'inputmode': 'decimal'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _estilar(self)

        for campo in self.fields.values():
            campo.required = True

    def clean(self):
        datos = super().clean()
        _validar_ambiente(self, datos, 'temperatura_final', 'humedad_final')
        return datos

    def save(self, commit=True):
        from .certificados import SinCertificado
        sesion = super().save(commit=False)
        try:
            sesion.corregir_ambiente()
        except SinCertificado:
            # Sesiones abiertas antes del certificado: quedan sin T/HR corregidas.
            pass
        if commit:
            sesion.save()
        return sesion


def _validar_ambiente(form, datos, campo_t, campo_hr):
    t, hr = datos.get(campo_t), datos.get(campo_hr)
    if t is not None and not (Decimal('-10') <= t <= Decimal('50')):
        form.add_error(campo_t, "La temperatura debe estar entre -10 y 50 °C.")
    if hr is not None and not (Decimal('0') <= hr <= Decimal('100')):
        form.add_error(campo_hr, "La humedad relativa debe estar entre 0 y 100 %.")
