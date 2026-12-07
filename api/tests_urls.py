"""URLconf solo para pruebas: un endpoint cualquiera con los permisos por defecto."""
from django.urls import include, path
from rest_framework.response import Response
from rest_framework.views import APIView


class Prueba(APIView):
    def get(self, request):
        return Response({'ok': True})


urlpatterns = [
    path('api/v1/', include('api.urls', namespace='api')),
    path('api/v1/prueba/', Prueba.as_view()),
]
