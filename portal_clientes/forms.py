from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.forms import AuthenticationForm, PasswordResetForm

from .models import MembresiaCliente

User = get_user_model()


def ruc_valido(ruc):
    """Dígito verificador del RUC peruano (módulo 11). 10 = persona natural, 20 = empresa."""
    if len(ruc) != 11 or not ruc.isdigit() or ruc[:2] not in ('10', '15', '17', '20'):
        return False
    pesos = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]
    resto = 11 - sum(int(d) * p for d, p in zip(ruc[:10], pesos)) % 11
    digito = {10: 0, 11: 1}.get(resto, resto)
    return digito == int(ruc[10])


class IngresarForm(AuthenticationForm):
    username = forms.EmailField(label="Correo", widget=forms.EmailInput(attrs={
        'autocomplete': 'email', 'autofocus': True, 'placeholder': 'nombre@empresa.com'}))
    password = forms.CharField(label="Clave", strip=False, widget=forms.PasswordInput(attrs={
        'autocomplete': 'current-password', 'placeholder': 'Tu clave'}))

    error_messages = {
        'invalid_login': "Correo o clave incorrectos. Si recién te registraste, primero verifica tu correo.",
        'inactive': "Tu cuenta aún no está activa. Revisa el correo de verificación.",
    }

    def clean_username(self):
        return self.cleaned_data['username'].strip().lower()


class RegistroForm(forms.Form):
    nombres = forms.CharField(label="Nombres", max_length=75)
    apellidos = forms.CharField(label="Apellidos", max_length=75)
    dni = forms.RegexField(label="DNI", regex=r'^\d{8}$', error_messages={'invalid': "El DNI tiene 8 dígitos."},
                           widget=forms.TextInput(attrs={'inputmode': 'numeric', 'maxlength': 8, 'placeholder': '8 dígitos'}))
    celular = forms.RegexField(label="Celular", regex=r'^9\d{8}$',
                               error_messages={'invalid': "Escribe un celular de 9 dígitos que empiece con 9."},
                               widget=forms.TextInput(attrs={'inputmode': 'tel', 'maxlength': 9, 'placeholder': '9XXXXXXXX'}))
    correo = forms.EmailField(label="Correo", widget=forms.EmailInput(attrs={
        'autocomplete': 'email', 'placeholder': 'Usa el de tu trabajo'}))
    clave = forms.CharField(label="Clave", strip=False, widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}),
                            help_text="Mínimo 10 caracteres; no solo números.")
    acepta = forms.BooleanField(label="Acepto los términos de uso y el tratamiento de mis datos personales (Ley 29733).")

    def clean_correo(self):
        return self.cleaned_data['correo'].strip().lower()

    def clean(self):
        datos = super().clean()
        clave = datos.get('clave')
        if clave:
            temporal = User(username=datos.get('correo') or '', email=datos.get('correo') or '',
                            first_name=datos.get('nombres') or '', last_name=datos.get('apellidos') or '')
            try:
                password_validation.validate_password(clave, temporal)
            except forms.ValidationError as e:
                self.add_error('clave', e)
        return datos


class SolicitudAccesoForm(forms.Form):
    ruc = forms.CharField(label="RUC de la empresa", max_length=11, widget=forms.TextInput(attrs={
        'inputmode': 'numeric', 'maxlength': 11, 'placeholder': '11 dígitos'}))
    razon_social = forms.CharField(label="Razón social", max_length=255, required=False,
                                   help_text="Solo si la empresa aún no es cliente del laboratorio.")
    cargo = forms.CharField(label="Tu cargo", max_length=120, widget=forms.TextInput(attrs={
        'placeholder': 'Ej.: Residente de obra'}))

    def clean_ruc(self):
        ruc = self.cleaned_data['ruc'].strip()
        if not ruc_valido(ruc):
            raise forms.ValidationError("Ese RUC no es válido. Revisa los 11 dígitos.")
        return ruc


class RespuestaCotizacionForm(forms.Form):
    decision = forms.ChoiceField(choices=[('acepta', 'Acepta'), ('rechaza', 'Rechaza')])
    motivo = forms.CharField(max_length=500, required=False, widget=forms.Textarea(attrs={'rows': 3}))
    orden_compra = forms.FileField(required=False, label="Orden de compra o voucher (opcional)")

    EXTENSIONES = ('.pdf', '.jpg', '.jpeg', '.png')
    MAX_BYTES = 10 * 1024 * 1024

    def clean_orden_compra(self):
        archivo = self.cleaned_data.get('orden_compra')
        if archivo:
            if not archivo.name.lower().endswith(self.EXTENSIONES):
                raise forms.ValidationError("Sube un PDF o una foto (JPG o PNG).")
            if archivo.size > self.MAX_BYTES:
                raise forms.ValidationError("El archivo pasa de 10 MB.")
        return archivo

    def clean(self):
        datos = super().clean()
        if datos.get('decision') == 'rechaza' and not (datos.get('motivo') or '').strip():
            self.add_error('motivo', "Cuéntanos el motivo para mejorar la oferta.")
        return datos


class RecuperarClaveForm(PasswordResetForm):
    """Solo envía el enlace a cuentas del portal (nunca al personal del laboratorio)."""

    def get_users(self, email):
        return (u for u in super().get_users(email) if hasattr(u, 'cuenta_portal'))

    def send_mail(self, subject_template_name, email_template_name, context, from_email, to_email,
                  html_email_template_name=None):
        """Por Celery (regla 7), como el resto de correos del portal."""
        from django.template import loader

        from .tasks import enviar_correo_portal
        asunto = ''.join(loader.render_to_string(subject_template_name, context).splitlines())
        texto = loader.render_to_string(email_template_name, context)
        html = loader.render_to_string(html_email_template_name, context) if html_email_template_name else ''
        enviar_correo_portal.delay(to_email, asunto, texto, html)


ROLES_INVITABLES = MembresiaCliente.ROLES
