from django.urls import path

from . import views

app_name = 'api'

urlpatterns = [
    path('auth/login/', views.LoginView.as_view(), name='login'),
    path('auth/refresh/', views.RefreshView.as_view(), name='refresh'),
    path('auth/logout/', views.LogoutView.as_view(), name='logout'),
    path('auth/me/', views.MeView.as_view(), name='me'),
    path('auth/cambiar-clave/', views.CambiarClaveView.as_view(), name='cambiar_clave'),
    path('schema/', views.EsquemaView.as_view(), name='schema'),
]
