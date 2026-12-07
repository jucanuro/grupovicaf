# VCF-APP — Paridad del correo: escritorio vs. app (2026-12-05)

[Decisión Gerente 2026-12-05] (amplía D-VCF-005): la app debe tener **todas las funciones del correo de escritorio**
y un diseño moderno en claro y oscuro. Se mantienen de D-VCF-005: imágenes remotas bloqueadas, sin modo offline,
Android primero. No se escribió en REGISTRO_DECISIONES (lo hace el Gerente).

Regla de construcción: la API no tiene lógica propia. Las reglas viven en `correo/` y las usan la web y la app:
`acciones.py` (archivar, mover, spam…), `gestion.py` (seguimiento, etiquetas, notas, tareas, vínculos),
`respuestas.py` (responder/reenviar, firmas), `buscador.py` (búsqueda con filtros), `cotizacion.py` («+ Cotización»).
Las pantallas web siguen igual (312 pruebas del correo web en verde tras el cambio).

| Función del correo de escritorio | Antes en la app | Ahora | Endpoint |
|---|---|---|---|
| Cuentas y carpetas con contador | Sí | Sí, con rol por cuenta | `GET correo/cuentas/` |
| Bandeja de 20 con «Cargar más» | Sí | Sí | `GET …/carpetas/<id>/hilos/` |
| Filtros rápidos (míos, sin asignar, vencidos, prioridad, etiqueta) | No | Sí | `…/hilos/?asignado=&vencidos=&prioridad=&etiqueta=` |
| Fijar conversación | No | Sí | `POST correo/acciones/` (`fijar`/`desfijar`) |
| Archivar, eliminar, spam / no spam, mover | No | Sí (deslizar, selección múltiple y dentro del hilo) | `POST correo/acciones/` |
| Leído / no leído (en bloque) | Solo no leído en el hilo | Sí | `POST correo/acciones/` |
| Crear y borrar carpetas personales | No | Sí (menú lateral) | `POST/DELETE correo/cuentas/<slug>/carpetas/[<id>/]` |
| Leer hilo, aviso de suplantación, imágenes bloqueadas | Sí | Sí | `GET correo/hilos/<id>/` |
| Adjuntos: ver y descargar | Solo descargar | Ver (visor) y Descargar | `GET correo/adjuntos/<id>/enlace/` (`url_ver`) |
| Responder, a todos, reenviar con firma y cita | Respuesta directa | Como borrador editable (Para/CC/CCO, adjuntos, firma) | `POST correo/borradores/` (`responder_a`, `modo`) |
| Respuestas rápidas y plantillas | No | Sí | `plantillas_rapidas` del hilo, `GET correo/plantillas/` |
| Elegir firma | No | Sí (las firmas se editan en la web) | `GET correo/firmas/`, `PATCH borradores/<id>/` (`firma_id`) |
| Redactar con CC/CCO y adjuntos | Para/CC | Para/CC/CCO | `correo/borradores/…` |
| Seguir un borrador guardado | No | Sí (tocar en Borradores) | `GET correo/borradores/<id>/` |
| Adjuntar oferta (PDF de cotización) | No | Sí | `GET correo/cotizaciones/`, `POST borradores/<id>/cotizacion/` |
| Reintentar envío fallido | No | Sí | `POST correo/mensajes/<id>/reintentar/` |
| Responsable, estado (6), prioridad, plazo y plazo de la cuenta | Asignar y atendido | Completo | `POST correo/hilos/<id>/seguimiento/` |
| Etiquetas (poner y crear) | No | Sí | `GET correo/etiquetas/`, `PUT correo/hilos/<id>/etiquetas/` |
| Notas internas | No | Sí | `POST/DELETE correo/hilos/<id>/notas/` |
| Tareas con responsable y vencimiento | No | Sí | `POST correo/hilos/<id>/tareas/[<id>/]` |
| Vínculos con cotización, proyecto, OS, informe | No | Sí | `POST/DELETE correo/hilos/<id>/vinculos/` |
| Requerimientos viejos | No | Solo lectura | en `GET correo/hilos/<id>/` |
| Bitácora (actividad) | No | Sí | `eventos` en `GET correo/hilos/<id>/` |
| Vencimientos (panel) | No | Pestaña «Pendientes» | `GET correo/vencimientos/` |
| «+ Cotización» desde el correo | No | Sí; continúa en el LIMS | `GET/POST correo/hilos/<id>/cotizacion/`, `GET correo/clientes/` |
| Historial del contacto / empresa | No | Sí | `GET correo/contacto/?correo=&empresa=1` |
| Búsqueda avanzada (cuenta, carpeta, fechas, adjuntos, tipo, estado, etiqueta) | Solo texto | Sí | `GET correo/buscar/` |
| Avisos de correo nuevo | Sí (FCM) | Sí | `dispositivos/` |
| Tema claro / oscuro | Según el sistema | Sistema, claro u oscuro (se recuerda) | — |

## Fuera de la app (siguen en la web)

- Editar firmas y administrar cuentas y accesos (pantallas de administración).
- Imprimir.
- Mostrar imágenes remotas: bloqueadas por D-VCF-005.
- «+ Cotización» termina en el LIMS web: el número de oferta se asigna al guardar allí y pide la sesión web.
- Requerimientos de ensayo viejos: solo lectura (el ensayo sale siempre de una cotización, HU-LIMS-50).
