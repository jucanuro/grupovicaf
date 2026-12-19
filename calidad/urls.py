from django.urls import path

from . import views

app_name = 'calidad'

urlpatterns = [
    path('', views.inicio, name='inicio'),
    path('nc/nueva/', views.nueva_nc, name='nueva_nc'),
    path('nc/<int:nc_id>/', views.detalle_nc, name='detalle_nc'),
    path('quejas/nueva/', views.nueva_queja, name='nueva_queja'),
    path('quejas/<int:queja_id>/', views.detalle_queja, name='detalle_queja'),
]
