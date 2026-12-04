"""Registro del celular para avisos push (HU-APP-09)."""
from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from . import push
from .models import DispositivoMovil
from .serializers import ErrorSerializer

TAG = 'Avisos'


class DispositivoSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=512, help_text='Token de Firebase Cloud Messaging de este celular.')
    plataforma = serializers.ChoiceField(choices=[DispositivoMovil.ANDROID, DispositivoMovil.IOS], default='android')


class QuitarDispositivoSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=512)


class DispositivosView(APIView):
    @extend_schema(
        tags=[TAG], operation_id='dispositivo_registrar', summary='Registrar este celular para avisos de correo',
        description='Llamar al entrar y cada vez que Firebase entregue un token nuevo. Si el token era de otra '
                    'persona (celular compartido), pasa a quien está ahora. `avisos_activos` es falso mientras el '
                    'servidor no tenga configurado Firebase.',
        request=DispositivoSerializer,
        responses={200: inline_serializer('DispositivoRegistrado', {
            'registrado': serializers.BooleanField(), 'avisos_activos': serializers.BooleanField()}),
            401: OpenApiResponse(ErrorSerializer)},
    )
    def post(self, request):
        entrada = DispositivoSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        d = entrada.validated_data
        DispositivoMovil.objects.update_or_create(
            token=d['token'], defaults={'usuario': request.user, 'plataforma': d['plataforma'], 'activo': True},
        )
        return Response({'registrado': True, 'avisos_activos': push.activos()})

    @extend_schema(
        tags=[TAG], operation_id='dispositivo_quitar', summary='Dejar de recibir avisos en este celular',
        description='Llamar al cerrar sesión, antes de `auth/logout/`.',
        request=QuitarDispositivoSerializer,
        responses={204: OpenApiResponse(description='Listo (también si el token no existía).')},
    )
    def delete(self, request):
        entrada = QuitarDispositivoSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        DispositivoMovil.objects.filter(usuario=request.user, token=entrada.validated_data['token']).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
