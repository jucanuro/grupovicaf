"""URLconf del host de capacitaciones (capacitaciones.<dominio>, HU-LIMS-80 a 92).

Lo activa capacitaciones.middleware.CapacitacionesHostMiddleware en el rol 'lab'. Sin admin ni rutas del LIMS.
"""
from django.urls import path

from capacitaciones import views as v

handler403 = 'capacitaciones.views.sin_permiso'
handler404 = 'capacitaciones.views.no_encontrado'

urlpatterns = [
    path('', v.raiz, name='raiz'),
    # Ingreso: una sola vía, código por correo
    path('ingresar/', v.ingresar, name='ingresar'),
    path('ingresar/codigo/', v.codigo, name='codigo'),
    # Acceso directo desde el LIMS (enlace firmado de un solo uso)
    path('entrar/', v.entrar, name='entrar'),
    path('salir/', v.salir, name='salir'),

    # Portal del trabajador
    path('portal/', v.portal, name='portal'),
    path('mis/<int:pk>/examen/', v.dar_examen, name='dar_examen'),
    path('mis/<int:pk>/reapertura/', v.pedir_reapertura, name='pedir_reapertura'),
    path('dictar/<int:pk>/ejecucion/', v.registrar_ejecucion, name='registrar_ejecucion'),
    path('dictar/<int:pk>/examen/', v.entregar_examen, name='entregar_examen'),
    path('recuperaciones/<int:pk>/', v.recuperacion, name='recuperacion'),
    path('evidencias/<int:pk>/', v.evidencia, name='evidencia'),
    path('avisos/', v.avisos, name='avisos'),
    path('avisos/<int:pk>/leido/', v.aviso_leido, name='aviso_leido'),
    path('avisos/todos-leidos/', v.avisos_leidos, name='avisos_leidos'),

    # RR. HH.
    path('plan/', v.plan, name='plan'),
    path('plan/nueva/', v.capacitacion_form, name='capacitacion_nueva'),
    path('plan/<int:pk>/', v.capacitacion, name='capacitacion'),
    path('plan/<int:pk>/editar/', v.capacitacion_form, name='capacitacion_editar'),
    path('plan/<int:pk>/reprogramar/', v.reprogramar, name='reprogramar'),
    path('plan/<int:pk>/cancelar/', v.cancelar, name='cancelar'),
    path('plan/<int:pk>/eliminar/', v.eliminar, name='eliminar'),
    path('plan/<int:pk>/fotos/', v.agregar_fotos, name='agregar_fotos'),
    path('evidencias/<int:pk>/quitar/', v.quitar_foto, name='quitar_foto'),
    path('evidencias/<int:pk>/corregir/', v.corregir_evidencia, name='corregir_evidencia'),
    path('plan/<int:pk>/examen/', v.examen, name='examen'),
    path('plan/<int:pk>/examen/vista-previa/', v.examen_previa, name='examen_previa'),
    path('resultados/<int:pk>/', v.resultado, name='resultado'),
    path('reaperturas/<int:pk>/', v.resolver_reapertura, name='resolver_reapertura'),
    path('convocatorias/<int:pk>/ampliar/', v.ampliar, name='ampliar'),
    path('personal/', v.personal, name='personal'),
    path('personal/nuevo/', v.persona_form, name='persona_nueva'),
    path('personal/<int:pk>/', v.persona_form, name='persona_editar'),
    path('personal/<int:pk>/estado/', v.persona_estado, name='persona_estado'),
    path('historial/', v.historial, name='historial'),

    # Fase 2 del piloto: seguimiento, FOR-008, exportaciones, indicadores, inasistencias y configuración
    path('plan/<int:pk>/reabrir/', v.reabrir, name='reabrir'),
    path('plan/<int:pk>/hora/', v.definir_hora, name='definir_hora'),
    path('plan/<int:pk>/resultados.csv', v.resultados_csv, name='resultados_csv'),
    path('plan/<int:pk>/resultados.xlsx', v.resultados_csv, {'ext': 'xlsx'}, name='resultados_xlsx'),
    path('plan/<int:pk>/expediente.zip', v.expediente, name='expediente'),
    path('plan/exportar.csv', v.plan_csv, name='plan_csv'),
    path('plan/exportar.xlsx', v.plan_csv, {'ext': 'xlsx'}, name='plan_xlsx'),
    path('plan/expedientes/', v.expedientes_lote, name='expedientes_lote'),
    path('descargas/<str:nombre>/', v.descargar_lote, name='descargar_lote'),
    path('resultados/<int:pk>/formato/', v.formato, name='formato'),
    path('resultados/<int:pk>/retroalimentacion/', v.retroalimentacion, name='retroalimentacion'),
    path('indicadores/', v.indicadores, name='indicadores'),
    path('inasistencias/', v.inasistencias, name='inasistencias'),
    path('inasistencias/exportar.csv', v.inasistencias_csv, name='inasistencias_csv'),
    path('inasistencias/exportar.xlsx', v.inasistencias_csv, {'ext': 'xlsx'}, name='inasistencias_xlsx'),
    path('configuracion/', v.configuracion, name='configuracion'),
]
