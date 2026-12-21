from django.urls import path

from . import views_lab

app_name = 'capacitaciones'

urlpatterns = [
    path('abrir/', views_lab.abrir, name='abrir'),
]
