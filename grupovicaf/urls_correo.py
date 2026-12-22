"""URLconf del host del correo (email.<dominio>).

Lo activa correo.middleware.CorreoHostMiddleware en el rol 'lab'. No incluye
admin/ ni ninguna ruta del LIMS.
"""
from django.urls import path

from correo import views_correo as v
from correo import views_firmas as f
from correo import views_redactar as r
from correo import views_seguimiento as sg
from correo import views_admin as ad
from correo import views_pwa as pwa
from correo import webhooks as wh

handler403 = 'correo.views_correo.sin_permiso'

urlpatterns = [
    # App instalable (PWA)
    path('manifest.webmanifest', pwa.manifiesto, name='manifest'),
    path('sw.js', pwa.service_worker, name='service_worker'),

    # Sesión
    path('entrar/', v.entrar, name='entrar'),
    path('login/', v.ir_al_login, name='login'),
    path('salir/', v.salir, name='salir'),

    # Bandejas y carpetas
    path('', v.bandeja, name='bandeja'),
    path('c/<slug:cuenta>/bandeja/', v.bandeja, name='bandeja_cuenta'),
    path('c/<slug:cuenta>/carpeta/<int:carpeta_id>/', v.carpeta_vista, name='carpeta'),
    path('c/<slug:cuenta>/carpetas/nueva/', v.carpeta_nueva, name='carpeta_nueva'),
    path('c/<slug:cuenta>/carpeta/<int:carpeta_id>/eliminar/', v.carpeta_eliminar, name='carpeta_eliminar'),

    # Lectura y acciones
    path('m/<int:pk>/', v.mensaje_completo, name='mensaje'),
    path('m/<int:pk>/cuerpo/', v.mensaje_cuerpo, name='mensaje_cuerpo'),
    path('m/<int:pk>/imprimir/', v.imprimir, name='imprimir'),
    path('m/<int:pk>/reintentar/', r.reintentar, name='reintentar'),
    path('acciones/', v.acciones, name='acciones'),
    path('h/<int:pk>/asignar/', v.asignar, name='asignar'),
    path('h/<int:pk>/atendido/', v.atendido, name='atendido'),

    # Seguimiento: estado, etiquetas, notas, tareas, vínculos, requerimientos y vencimientos
    path('h/<int:pk>/seguimiento/', sg.seguimiento, name='seguimiento'),
    path('h/<int:pk>/etiquetas/', sg.etiquetas, name='etiquetas'),
    path('h/<int:pk>/notas/', sg.nota_crear, name='nota_crear'),
    path('h/<int:pk>/notas/<int:nota_id>/borrar/', sg.nota_borrar, name='nota_borrar'),
    path('h/<int:pk>/tareas/', sg.tarea_crear, name='tarea_crear'),
    path('h/<int:pk>/tareas/<int:tarea_id>/hecha/', sg.tarea_hecha, name='tarea_hecha'),
    path('h/<int:pk>/vincular/', sg.vincular, name='vincular'),
    path('h/<int:pk>/vinculos/<int:vinculo_id>/quitar/', sg.vinculo_quitar, name='vinculo_quitar'),
    path('h/<int:pk>/requerimiento/', sg.requerimiento_nuevo, name='requerimiento_nuevo'),
    path('h/<int:pk>/cotizacion/', sg.cotizacion_desde_correo, name='cotizacion_desde_correo'),
    path('requerimientos/<int:req_id>/', sg.requerimiento_editar, name='requerimiento_editar'),
    path('vencimientos/', sg.vencimientos, name='vencimientos'),
    path('etiquetas.css', sg.etiquetas_css, name='etiquetas_css'),
    path('api/plantillas/<int:pk>/', sg.api_plantilla, name='api_plantilla'),
    path('a/<str:token>/', v.adjunto, name='adjunto'),
    path('a/<str:token>/ver/', v.adjunto_visor, name='adjunto_visor'),

    # Búsqueda e historial
    path('buscar/', v.buscar, name='buscar'),
    path('api/buscar/', v.api_buscar, name='api_buscar'),
    path('api/avisos/', v.api_avisos, name='api_avisos'),
    path('contacto/', v.contacto, name='contacto'),

    # Redactar
    path('redactar/', r.redactar, name='redactar'),
    path('redactar/<int:pk>/', r.borrador, name='borrador'),
    path('redactar/<int:pk>/guardar/', r.guardar, name='borrador_guardar'),
    path('redactar/<int:pk>/enviar/', r.enviar, name='borrador_enviar'),
    path('redactar/<int:pk>/descartar/', r.descartar, name='borrador_descartar'),
    path('redactar/<int:pk>/deshacer/', r.deshacer, name='borrador_deshacer'),
    path('redactar/<int:pk>/firma/', r.firma_bloque_cambiar, name='borrador_firma'),
    path('redactar/<int:pk>/firma/vista/', r.firma_bloque_vista, name='borrador_firma_vista'),
    path('redactar/<int:pk>/adjuntos/', r.adjuntos, name='borrador_adjuntos'),
    path('redactar/<int:pk>/adjuntos/<int:adjunto_id>/quitar/', r.adjunto_quitar, name='borrador_adjunto_quitar'),
    path('redactar/<int:pk>/cotizacion/', r.adjuntar_cotizacion_vista, name='borrador_cotizacion'),
    path('api/contactos/', r.api_contactos, name='api_contactos'),
    path('api/cotizaciones/', r.api_cotizaciones, name='api_cotizaciones'),

    # Firmas
    path('firmas/', f.firmas, name='firmas'),
    path('firmas/nueva/', f.firma_editar, name='firma_nueva'),
    path('firmas/previa/', f.firma_previa, name='firma_previa'),
    path('firmas/<int:pk>/', f.firma_editar, name='firma_editar'),
    path('firmas/<int:pk>/eliminar/', f.firma_eliminar, name='firma_eliminar'),
    path('firmas/<int:pk>/vista/', f.firma_vista, name='firma_vista'),

    # Administrar cuentas y accesos (Paso 3)
    path('administrar/', ad.lista, name='admin_cuentas'),
    path('administrar/nueva/', ad.crear, name='admin_cuenta_crear'),
    path('administrar/<slug:slug>/', ad.detalle, name='admin_cuenta'),
    path('administrar/<slug:slug>/guardar/', ad.guardar, name='admin_cuenta_guardar'),
    path('administrar/<slug:slug>/accesos/', ad.acceso_dar, name='admin_acceso_dar'),
    path('administrar/<slug:slug>/accesos/<int:pk>/rol/', ad.acceso_rol, name='admin_acceso_rol'),
    path('administrar/<slug:slug>/accesos/<int:pk>/quitar/', ad.acceso_quitar, name='admin_acceso_quitar'),

    # Correo real (Pasos 4 y 5): sin sesión, con secreto compartido
    path('api/entrante/', wh.cloudflare_entrante, name='webhook_entrante'),
    path('api/ses/<str:token>/', wh.ses_eventos, name='webhook_ses'),
]
