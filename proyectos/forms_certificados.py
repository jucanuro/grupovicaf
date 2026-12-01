"""Formulario de un certificado de calibración (HU-LIMS-52, REQ-LIMS-R11 a R13).
Los campos dependen del tipo de equipo; `datos` queda con la forma que lee
proyectos/certificados.py y proyectos/incertidumbre.py."""
from decimal import Decimal

from django import forms

from .certificados import SinCertificado, ajustes_ambiente
from .models import Equipo

FILAS_PRENSA = 10  # tabla del certificado PRC-001: 10 cargas con su incertidumbre


class CertificadoForm(forms.Form):
    numero = forms.CharField(max_length=80, label="N.º de certificado")
    fecha_emision = forms.DateField(label="Fecha de emisión", widget=forms.DateInput(attrs={'type': 'date'}))
    vigente_desde = forms.DateField(label="Vigente desde", widget=forms.DateInput(attrs={'type': 'date'}))
    vigente_hasta = forms.DateField(label="Vigente hasta (vacío si sigue vigente)", required=False,
                                    widget=forms.DateInput(attrs={'type': 'date'}))

    def __init__(self, *args, tipo, **kwargs):
        super().__init__(*args, **kwargs)
        self.tipo = tipo
        numerico = {'step': 'any', 'inputmode': 'decimal'}
        if tipo == Equipo.TIPO_TERMOHIGROMETRO:
            for magnitud, nombre in (('t', 'Temperatura'), ('h', 'Humedad relativa')):
                for i in range(1, 4):
                    self.fields[f'{magnitud}_lec{i}'] = forms.DecimalField(
                        label=f"{nombre} · lectura del equipo {i}", widget=forms.NumberInput(attrs=numerico))
                    self.fields[f'{magnitud}_cor{i}'] = forms.DecimalField(
                        label=f"{nombre} · corrección {i}", widget=forms.NumberInput(attrs=numerico))
        elif tipo == Equipo.TIPO_VERNIER:
            for campo, etiqueta in (('x', 'X'), ('a', 'a'), ('y', 'Y'), ('b', 'b'), ('c', 'c'), ('d', 'd'),
                                    ('k', 'k (factor de cobertura)'), ('resolucion_mm', 'Resolución (mm)')):
                self.fields[campo] = forms.DecimalField(label=etiqueta, widget=forms.NumberInput(attrs=numerico))
        elif tipo == Equipo.TIPO_PRENSA:
            self.fields['resolucion_kn'] = forms.DecimalField(
                label="Resolución (kN)", widget=forms.NumberInput(attrs=numerico))
            for i in range(1, FILAS_PRENSA + 1):
                self.fields[f'carga{i}'] = forms.DecimalField(
                    label=f"Carga nominal {i} (kN)", required=False, widget=forms.NumberInput(attrs=numerico))
                self.fields[f'u{i}'] = forms.DecimalField(
                    label=f"Incertidumbre expandida {i} (%, k = 2)", required=False,
                    widget=forms.NumberInput(attrs=numerico))
        for campo in self.fields.values():
            campo.widget.attrs.setdefault('class', 'mt-1 w-full rounded-xl border border-slate-300 px-3 py-2.5 bg-white')

    def bloques_termo(self):
        """Temperatura y humedad, cada una con sus 3 pares (lectura, corrección), para la plantilla."""
        return [
            {'etiqueta': nombre, 'pares': [(self[f'{m}_lec{i}'], self[f'{m}_cor{i}']) for i in range(1, 4)]}
            for m, nombre in (('t', 'Temperatura'), ('h', 'Humedad relativa'))
        ]

    def filas_prensa(self):
        """Las 10 filas (carga, incertidumbre) de la tabla de la prensa, para la plantilla."""
        return [(self[f'carga{i}'], self[f'u{i}']) for i in range(1, FILAS_PRENSA + 1)]

    def clean(self):
        datos = super().clean()
        desde, hasta = datos.get('vigente_desde'), datos.get('vigente_hasta')
        if desde and hasta and hasta < desde:
            self.add_error('vigente_hasta', "La vigencia termina antes de empezar.")
        if self.errors:
            return datos
        self.datos = self._armar_datos(datos)
        return datos

    def _armar_datos(self, d):
        if self.tipo == Equipo.TIPO_TERMOHIGROMETRO:
            datos = {
                'temperatura': [{'lectura': str(d[f't_lec{i}']), 'correccion': str(d[f't_cor{i}'])} for i in range(1, 4)],
                'humedad': [{'lectura': str(d[f'h_lec{i}']), 'correccion': str(d[f'h_cor{i}'])} for i in range(1, 4)],
            }
            try:
                ajustes_ambiente(datos)
            except SinCertificado as exc:
                raise forms.ValidationError(str(exc))
            return datos
        if self.tipo == Equipo.TIPO_VERNIER:
            return {k: str(d[k]) for k in ('x', 'a', 'y', 'b', 'c', 'd', 'k', 'resolucion_mm')}
        # Prensa: la tabla de cargas con su incertidumbre (al menos dos filas completas).
        filas = []
        for i in range(1, FILAS_PRENSA + 1):
            carga, u = d.get(f'carga{i}'), d.get(f'u{i}')
            if carga is None and u is None:
                continue
            if carga is None or u is None:
                raise forms.ValidationError(f"La fila {i} de la tabla necesita carga e incertidumbre.")
            filas.append((carga, u))
        if len(filas) < 2:
            raise forms.ValidationError("La tabla de la prensa necesita al menos dos cargas con su incertidumbre.")
        filas.sort(key=lambda f: f[0])
        if len({c for c, _ in filas}) != len(filas):
            raise forms.ValidationError("Las cargas de la tabla no pueden repetirse.")
        return {
            'tabla': [{'carga_kn': str(c), 'u_pct': str(u)} for c, u in filas],
            'resolucion_kn': str(d['resolucion_kn']),
        }
