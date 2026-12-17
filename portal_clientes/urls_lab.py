from django.urls import path

from . import views_lab as v

app_name = 'portal_lab'

urlpatterns = [
    path('', v.bandeja, name='bandeja'),
    path('accesos/<int:pk>/aprobar/', v.aprobar, name='aprobar'),
    path('accesos/<int:pk>/rechazar/', v.rechazar, name='rechazar'),
    path('accesos/<int:pk>/revocar/', v.revocar, name='revocar'),
    path('invitar/', v.invitar, name='invitar'),
    path('invitaciones/<int:pk>/cancelar/', v.cancelar_invitacion, name='cancelar_invitacion'),
]
