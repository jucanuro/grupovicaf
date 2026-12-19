from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from . import views

app_name = 'portal'

urlpatterns = [
    path('', views.inicio, name='inicio'),
    path('ingresar/', views.IngresarView.as_view(), name='ingresar'),
    path('salir/', views.salir, name='salir'),
    path('registro/', views.registro, name='registro'),
    path('google/', views.google_iniciar, name='google'),
    path('google/volver/', views.google_volver, name='google_volver'),
    path('registro/enviado/', views.registro_enviado, name='registro_enviado'),
    path('verificar/<uidb64>/<token>/', views.verificar, name='verificar'),
    path('invitacion/<str:token>/', views.invitacion, name='invitacion'),
    path('acceso/', views.acceso, name='acceso'),
    path('empresa/cambiar/', views.cambiar_empresa, name='cambiar_empresa'),
    path('clave/olvide/', views.RecuperarClaveView.as_view(), name='clave_olvide'),
    path('clave/enviada/', auth_views.PasswordResetDoneView.as_view(
        template_name='portal_clientes/clave_enviada.html'), name='clave_enviada'),
    path('clave/nueva/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(
        template_name='portal_clientes/clave_nueva.html', success_url=reverse_lazy('portal:clave_lista')),
        name='clave_nueva'),
    path('clave/lista/', auth_views.PasswordResetCompleteView.as_view(
        template_name='portal_clientes/clave_lista.html'), name='clave_lista'),
    path('cotizaciones/', views.cotizaciones, name='cotizaciones'),
    path('cotizaciones/<int:pk>/', views.cotizacion, name='cotizacion'),
    path('cotizaciones/<int:pk>/responder/', views.responder_cotizacion, name='responder_cotizacion'),
    path('cotizaciones/<int:pk>/aprobar/', views.aprobar_cotizacion, name='aprobar_cotizacion'),
    path('cotizaciones/<int:pk>/pdf/', views.cotizacion_pdf, name='cotizacion_pdf'),
    path('proyectos/', views.proyectos, name='proyectos'),
    path('proyectos/<int:pk>/', views.proyecto, name='proyecto'),
    path('informes/', views.informes, name='informes'),
    path('informes/<int:pk>/pdf/', views.informe_pdf, name='informe_pdf'),
    path('quejas/nueva/', views.queja, name='queja'),
    path('empresa/', views.empresa, name='empresa'),
]
