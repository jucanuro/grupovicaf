from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer


class RolSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()


class UsuarioSerializer(serializers.Serializer):
    """Contrato de ``GET /api/v1/auth/me/`` (y de ``usuario`` en el login)."""
    id = serializers.IntegerField()
    username = serializers.CharField()
    email = serializers.CharField(allow_blank=True)
    nombre_completo = serializers.CharField()
    titulo_profesional = serializers.CharField(allow_blank=True)
    foto = serializers.URLField(allow_null=True, help_text='URL absoluta de la foto de perfil o null.')
    es_superusuario = serializers.BooleanField()
    debe_cambiar_clave = serializers.BooleanField(
        help_text='True si entró con una contraseña temporal: la app debe pedir cambiarla en el LIMS web.')
    trabajador_id = serializers.IntegerField(allow_null=True)
    rol = RolSerializer(allow_null=True)
    permisos = serializers.ListField(
        child=serializers.CharField(),
        help_text='Códigos «módulo.acción» del rol, p. ej. "ensayos.registrar".')


class LoginSerializer(TokenObtainPairSerializer):
    """Usuario (o correo de la ficha) y contraseña. Mensaje de error genérico."""
    default_error_messages = {
        'no_active_account': 'Usuario o contraseña incorrectos.',
    }


class LoginRespuestaSerializer(serializers.Serializer):
    access = serializers.CharField(help_text='JWT de acceso. Va en «Authorization: Bearer <access>».')
    refresh = serializers.CharField(help_text='JWT para renovar. Guardarlo en almacenamiento seguro del celular.')
    access_expira_en = serializers.IntegerField(help_text='Segundos de vida del access.')
    usuario = UsuarioSerializer()


class RefreshRespuestaSerializer(serializers.Serializer):
    access = serializers.CharField()
    refresh = serializers.CharField(help_text='Nuevo refresh: el anterior deja de servir (rotación).')
    access_expira_en = serializers.IntegerField()


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class ErrorSerializer(serializers.Serializer):
    detail = serializers.CharField()


class CambiarClaveSerializer(serializers.Serializer):
    clave_actual = serializers.CharField(trim_whitespace=False)
    clave_nueva = serializers.CharField(
        trim_whitespace=False,
        help_text='Mismas reglas que el LIMS web: 10+ caracteres, no común, no solo números, distinta de la actual.')


class ErroresCampoSerializer(serializers.Serializer):
    clave_actual = serializers.ListField(child=serializers.CharField(), required=False)
    clave_nueva = serializers.ListField(child=serializers.CharField(), required=False)
