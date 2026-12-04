from django.urls import path

from . import correo, dispositivos, views

app_name = 'api'

urlpatterns = [
    path('auth/login/', views.LoginView.as_view(), name='login'),
    path('auth/refresh/', views.RefreshView.as_view(), name='refresh'),
    path('auth/logout/', views.LogoutView.as_view(), name='logout'),
    path('auth/me/', views.MeView.as_view(), name='me'),
    path('auth/cambiar-clave/', views.CambiarClaveView.as_view(), name='cambiar_clave'),
    path('correo/cuentas/', correo.CuentasView.as_view(), name='correo_cuentas'),
    path('correo/cuentas/<slug:slug>/carpetas/<int:carpeta_id>/hilos/', correo.HilosView.as_view(), name='correo_hilos'),
    path('correo/hilos/<int:pk>/', correo.HiloView.as_view(), name='correo_hilo'),
    path('correo/hilos/<int:pk>/leido/', correo.LeidoView.as_view(), name='correo_leido'),
    path('correo/hilos/<int:pk>/responder/', correo.ResponderView.as_view(), name='correo_responder'),
    path('correo/hilos/<int:pk>/asignar/', correo.AsignarView.as_view(), name='correo_asignar'),
    path('correo/hilos/<int:pk>/atendido/', correo.AtendidoView.as_view(), name='correo_atendido'),
    path('correo/adjuntos/<int:pk>/enlace/', correo.EnlaceAdjuntoView.as_view(), name='correo_adjunto_enlace'),
    path('correo/borradores/', correo.BorradoresView.as_view(), name='correo_borradores'),
    path('correo/borradores/<int:pk>/', correo.BorradorView.as_view(), name='correo_borrador'),
    path('correo/borradores/<int:pk>/adjuntos/', correo.AdjuntosBorradorView.as_view(), name='correo_borrador_adjuntos'),
    path('correo/borradores/<int:pk>/adjuntos/<int:adjunto_id>/', correo.AdjuntoBorradorView.as_view(),
         name='correo_borrador_adjunto'),
    path('correo/borradores/<int:pk>/enviar/', correo.EnviarBorradorView.as_view(), name='correo_borrador_enviar'),
    path('correo/contactos/', correo.ContactosView.as_view(), name='correo_contactos'),
    path('correo/buscar/', correo.BuscarView.as_view(), name='correo_buscar'),
    path('dispositivos/', dispositivos.DispositivosView.as_view(), name='dispositivos'),
    path('schema/', views.EsquemaView.as_view(), name='schema'),
]
