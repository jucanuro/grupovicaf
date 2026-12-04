"""Autenticación de la app móvil (VCF-APP): login, renovar, salir y «quién soy».

Todo es JWT en cabecera; la API no toca la cookie de sesión del LIMS web.
"""
from django.conf import settings
from django.contrib.auth import get_user_model
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.authentication import BaseAuthentication, SessionAuthentication
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.settings import api_settings as jwt_settings
from rest_framework_simplejwt.tokens import RefreshToken
from drf_spectacular.views import SpectacularAPIView

from core.views import CambiarClaveForm
from trabajadores.models import TrabajadorProfile
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from .perfil import perfil_de
from .serializers import (
    CambiarClaveSerializer, ErroresCampoSerializer, ErrorSerializer, LoginRespuestaSerializer, LoginSerializer, LogoutSerializer,
    RefreshRespuestaSerializer, UsuarioSerializer,
)
from .throttles import CambiarClaveThrottle, LoginIPThrottle, LoginUsuarioThrottle, RefreshThrottle

TAG = 'Autenticación'


class SinCredenciales(BaseAuthentication):
    """Para login/refresh/logout: no lee credenciales, pero hace que DRF
    responda 401 (con WWW-Authenticate) y no 403 cuando algo falla."""

    def authenticate(self, request):
        return None

    def authenticate_header(self, request):
        return 'Bearer realm="api"'


def _segundos_access():
    return int(settings.SIMPLE_JWT['ACCESS_TOKEN_LIFETIME'].total_seconds())


class LoginView(APIView):
    authentication_classes = [SinCredenciales]
    permission_classes = [AllowAny]
    throttle_classes = [LoginIPThrottle, LoginUsuarioThrottle]

    @extend_schema(
        tags=[TAG], operation_id='auth_login', auth=[],
        summary='Iniciar sesión',
        description=(
            'Recibe el nombre de usuario (o el correo de la ficha) y la contraseña del LIMS. '
            'Devuelve el par de tokens y los datos del usuario. Límite de intentos por IP y por usuario: '
            'al pasarlo responde 429 con la cabecera Retry-After.'
        ),
        request=LoginSerializer,
        responses={
            200: LoginRespuestaSerializer,
            400: OpenApiResponse(description='Faltan campos.'),
            401: OpenApiResponse(ErrorSerializer, description='Usuario o contraseña incorrectos, o cuenta inactiva.'),
            429: OpenApiResponse(ErrorSerializer, description='Demasiados intentos.'),
        },
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        datos = serializer.validated_data
        return Response({
            'access': datos['access'],
            'refresh': datos['refresh'],
            'access_expira_en': _segundos_access(),
            'usuario': perfil_de(serializer.user, request),
        })


class RefreshView(APIView):
    authentication_classes = [SinCredenciales]
    permission_classes = [AllowAny]
    throttle_classes = [RefreshThrottle]

    @extend_schema(
        tags=[TAG], operation_id='auth_refresh', auth=[],
        summary='Renovar el token de acceso',
        description='Entrega un access nuevo y un refresh nuevo; el refresh usado queda anulado.',
        request=TokenRefreshSerializer,
        responses={
            200: RefreshRespuestaSerializer,
            401: OpenApiResponse(ErrorSerializer, description='Refresh inválido, vencido o ya usado: volver al login.'),
        },
    )
    def post(self, request):
        # simplejwt 5.3 no revisa si la cuenta sigue activa al renovar.
        try:
            usuario_id = RefreshToken(str(request.data.get('refresh') or ''))[jwt_settings.USER_ID_CLAIM]
        except (TokenError, KeyError) as exc:
            raise InvalidToken(str(exc))
        if not get_user_model().objects.filter(pk=usuario_id, is_active=True).exists():
            raise AuthenticationFailed('La cuenta está inactiva.', code='user_inactive')
        serializer = TokenRefreshSerializer(data=request.data, context={'request': request})
        try:
            serializer.is_valid(raise_exception=True)
        except TokenError as exc:
            raise InvalidToken(exc.args[0])
        datos = serializer.validated_data
        return Response({
            'access': datos['access'],
            'refresh': datos.get('refresh', request.data.get('refresh')),
            'access_expira_en': _segundos_access(),
        })


class LogoutView(APIView):
    authentication_classes = [SinCredenciales]
    permission_classes = [AllowAny]
    throttle_classes = [RefreshThrottle]

    @extend_schema(
        tags=[TAG], operation_id='auth_logout', auth=[],
        summary='Cerrar sesión en este celular',
        description=(
            'Anula el refresh enviado (lista negra). No hace falta un access vigente: '
            'basta con el refresh. El access que ya tenía la app vence solo a los pocos minutos.'
        ),
        request=LogoutSerializer,
        responses={
            204: OpenApiResponse(description='Sesión cerrada.'),
            400: OpenApiResponse(ErrorSerializer, description='Falta el refresh o no es válido.'),
        },
    )
    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            RefreshToken(serializer.validated_data['refresh']).blacklist()
        except TokenError:
            return Response({'detail': 'El token no es válido o ya venció.'}, status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    # Sin SinClaveTemporal: la app necesita saber que debe cambiar la clave.
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=[TAG], operation_id='auth_me',
        summary='Usuario actual, rol y permisos',
        responses={
            200: UsuarioSerializer,
            401: OpenApiResponse(ErrorSerializer, description='Sin token o token vencido: renovar con /auth/refresh/.'),
        },
    )
    def get(self, request):
        return Response(perfil_de(request.user, request))


class CambiarClaveView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [CambiarClaveThrottle]

    @extend_schema(
        tags=[TAG], operation_id='auth_cambiar_clave',
        summary='Cambiar mi contraseña',
        description=(
            'Cambia la contraseña del usuario (también la temporal). Cierra las sesiones de la app en '
            'todos los celulares y devuelve un par de tokens nuevo para este. Mismas reglas que el LIMS web.'
        ),
        request=CambiarClaveSerializer,
        responses={
            200: LoginRespuestaSerializer,
            400: OpenApiResponse(ErroresCampoSerializer, description='Clave actual incorrecta o clave nueva no válida.'),
            401: OpenApiResponse(ErrorSerializer, description='Sin token o token vencido.'),
            429: OpenApiResponse(ErrorSerializer, description='Demasiados intentos.'),
        },
    )
    def post(self, request):
        entrada = CambiarClaveSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        nueva = entrada.validated_data['clave_nueva']
        form = CambiarClaveForm(request.user, data={
            'old_password': entrada.validated_data['clave_actual'],
            'new_password1': nueva, 'new_password2': nueva,
        })
        if not form.is_valid():
            campos = {'old_password': 'clave_actual', 'new_password1': 'clave_nueva', 'new_password2': 'clave_nueva'}
            errores = {}
            for campo, lista in form.errors.items():
                errores.setdefault(campos.get(campo, 'clave_nueva'), []).extend(lista)
            return Response(errores, status=status.HTTP_400_BAD_REQUEST)
        user = form.save()
        TrabajadorProfile.objects.filter(user=user).update(debe_cambiar_clave=False)
        # Cierra la app en los demás celulares: anula todos sus refresh vigentes.
        for token in OutstandingToken.objects.filter(user=user).exclude(blacklistedtoken__isnull=False):
            BlacklistedToken.objects.get_or_create(token=token)
        refresh = RefreshToken.for_user(user)
        return Response({
            'access': str(refresh.access_token),
            'refresh': str(refresh),
            'access_expira_en': _segundos_access(),
            'usuario': perfil_de(user, request),
        })


class EsquemaView(SpectacularAPIView):
    """Contrato OpenAPI. Solo para usuarios del LIMS (sesión web o JWT)."""
    authentication_classes = [JWTAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]
