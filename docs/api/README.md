# API de la app móvil (VCF-APP) — v1: autenticación y correo

App `api`. Solo existe en el sitio del laboratorio (`SITE_ROLE=lab`, host
`laboratorio.grupovicaf.com`); la web pública y el host del correo responden 404.
Decisiones del Gerente (2026-12-03): módulo VCF-APP, access 15 min y refresh 7 días con rotación, 10/min por IP y 5/min por usuario, sin permiso extra para usar la app, cambio de contraseña desde la app.

Contrato completo en [`openapi-v1.yaml`](openapi-v1.yaml) (también en
`GET /api/v1/schema/` con sesión del LIMS o JWT).

Base en producción: `https://laboratorio.grupovicaf.com/api/v1/`
Base en local (Docker): `http://localhost:8100/api/v1/` (o el `LAB_HOST_PORT` que uses).

## Endpoints

| Método | Ruta | Auth | Qué hace |
|---|---|---|---|
| POST | `auth/login/` | — | `{username, password}` → `{access, refresh, access_expira_en, usuario}`. `username` acepta el usuario o el correo de la ficha (como el login web). |
| POST | `auth/refresh/` | — | `{refresh}` → `{access, refresh, access_expira_en}`. **Rota**: el refresh usado deja de servir. |
| POST | `auth/logout/` | — | `{refresh}` → 204. Anula ese refresh (lista negra). |
| GET | `auth/me/` | Bearer | Usuario, ficha de trabajador, rol y permisos `módulo.acción`. |
| POST | `auth/cambiar-clave/` | Bearer | `{clave_actual, clave_nueva}` → mismo cuerpo que el login. Apaga la clave temporal, anula los refresh de todos los celulares y entrega tokens nuevos para este. Errores 400 por campo: `{"clave_actual": [...], "clave_nueva": [...]}`. |

`usuario` (login) y `auth/me/` devuelven lo mismo:

```json
{
  "id": 12, "username": "tecnico1", "email": "tecnico1@grupovicaf.com",
  "nombre_completo": "Ana Técnica", "titulo_profesional": "Bach.",
  "foto": "https://laboratorio.grupovicaf.com/media/trabajadores_fotos/ana.jpg",
  "es_superusuario": false, "debe_cambiar_clave": false,
  "trabajador_id": 4, "rol": {"id": 3, "nombre": "Técnico"},
  "permisos": ["ensayos.registrar", "ensayos.ver"]
}
```

Los permisos son los mismos códigos que usa el LIMS web
(`trabajador_tiene_permiso`): el superusuario los tiene todos y un usuario sin
ficha de trabajador, ninguno. Lista blanca: nunca salen firma electrónica,
teléfono, RUC, montos ni vouchers.

## Correo (v1: leer y responder · v1.1: redactar y buscar)

Decisiones del Gerente (2026-12-03, DP-APP-01 a 06): leer y responder en v1 (HU-APP-01 a 05 y 07); redactar nuevo,
búsqueda y avisos push en v1.1; Android primero; sin cache offline; imágenes remotas bloqueadas; la app de correo se
publica después del corte de MX. Doc: `proc/VCF-APP_HU_CU_correo_v2.md`.

No hay lógica de correo propia en `api/correo.py`: reutiliza la del correo web. El acceso pasa por `correo/cuentas.py`
(404 si la cuenta no es del usuario, 403 si su rol no alcanza), la lista y la lectura por `correo/presentacion.py`, el
HTML por `correo/sanitizar.py`, las respuestas por `correo/respuestas.py` (lo mismo que usa la web al responder) y el
envío por la tarea Celery `enviar_mensaje` (cola `correo`). La app nunca recibe credenciales SMTP, el `.eml` crudo,
el Message-ID ni el texto de error del servidor de envío.

| Método | Ruta | Rol mínimo | Qué hace |
|---|---|---|---|
| GET | `correo/cuentas/` | lectura | Mis cuentas (personales primero) con rol, no leídos y carpetas con contador. `[]` si no tiene ninguna o le falta `correo.ver`. |
| GET | `correo/cuentas/<slug>/carpetas/<id>/hilos/?p=1&por_pagina=20` | lectura | Conversaciones de la carpeta, la más reciente primero, 20 por página (hasta 50): `{pagina, paginas, por_pagina, total, desde, hasta, hay_mas, resultados}`. |
| GET | `correo/hilos/<id>/?carpeta=<id>` | lectura | Mensajes del hilo (antiguo → reciente, sin borradores) con `cuerpo_html` limpio. **Lo marca leído** y deja «abrió» en la bitácora, como la web. `carpeta` solo hace falta para ver lo que está en Papelera o No deseado. |
| POST | `correo/hilos/<id>/leido/` | gestiona | `{leido: true\|false}` (marcar no leído). |
| GET | `correo/adjuntos/<id>/enlace/` | lectura | `{url, expira_en: 300, nombre, tipo_mime, tamano}`. Enlace firmado al host del correo; no necesita token; en prod redirige a R2. Pedirlo justo antes de descargar. |
| POST | `correo/hilos/<id>/responder/` | gestiona | `{modo: responder\|responder_todos\|reenviar, texto \| html, mensaje_id?, para?, cc?, clave?}` → **202** `{id, hilo_id, estado_envio: "en_cola", asunto, para, cc}`. |
| POST | `correo/hilos/<id>/asignar/` | gestiona | `{usuario_id}` (`null` = quitar) → `{asignacion}`. Solo a alguien de `asignables` del hilo. |
| POST | `correo/hilos/<id>/atendido/` | gestiona | `{atendido: true\|false}` → `{asignacion}`. Idempotente. |


### Redactar, buscar y contactos (v1.1, HU-APP-06 y 08)

Mismas reglas que la web. El borrador vive en el servidor (carpeta Borradores de la cuenta: también se ve en la web) y lo
edita quien gestiona la cuenta. La firma predeterminada de la cuenta (o la personal «para nuevos») va como bloque
aparte: editar el texto nunca la borra.

| Método | Ruta | Rol mínimo | Qué hace |
|---|---|---|---|
| POST | `correo/borradores/` | gestiona | `{cuenta, para?, cc?, cco?, asunto?, texto \| html}` → **201** borrador. |
| GET · PATCH · DELETE | `correo/borradores/<id>/` | gestiona | Ver, guardar solo los campos enviados (la cuenta no cambia), descartar (204). |
| POST | `correo/borradores/<id>/adjuntos/` | gestiona | `multipart/form-data` con `archivo` (foto de la cámara o archivo). Hasta 25 MB en total. → 201 borrador. |
| DELETE | `correo/borradores/<id>/adjuntos/<adjunto_id>/` | gestiona | Quita el adjunto → borrador. |
| POST | `correo/borradores/<id>/enviar/` | gestiona | **202** `{id, hilo_id, estado_envio: "en_cola", deshacer_segundos}`. 400 sin destinatarios o con más de 25 MB. |
| POST | `correo/mensajes/<id>/deshacer/` | quien lo envió | «Deshacer» (HU-LIMS-62): mientras espera en la Bandeja de salida (`deshacer_segundos`, 10 por defecto) vuelve a Borradores con lo escrito y los adjuntos; devuelve el borrador. **409** si ya salió o se está enviando. También sirve para `hilos/<id>/responder/`. |
| GET | `correo/contactos/?q=` | — | Sugerencias para Para/CC: recientes, cuentas y equipo VICAF, clientes del LIMS (con `clientes.ver`). |
| GET | `correo/buscar/?q=&cuenta=&carpeta=&de=&para=&desde=&hasta=&adjunto=1&p=` | lectura | La búsqueda de la web, solo en mis cuentas, hasta 100 resultados de 20 en 20. Sin filtros, vacía. Abrir un resultado = `correo/hilos/<hilo_id>/`. |

### Paridad con el correo de escritorio [Decisión Gerente 2026-12-05]

Tabla completa: `paridad-correo-app.md`. Todas reutilizan `correo/acciones.py` y `correo/gestion.py` (las mismas
funciones que las vistas web); rol «gestiona» salvo lectura.

| Método | Ruta | Qué hace |
|---|---|---|
| POST | `correo/acciones/` | `{accion: leido\|no_leido\|archivar\|eliminar\|spam\|no_spam\|mover\|fijar\|desfijar, hilos[], mensajes[], origen?, destino?}` → `{detail}`. |
| POST · DELETE | `correo/cuentas/<slug>/carpetas/[<id>/]` | Crear `{nombre}` o borrar una carpeta personal (sus correos vuelven a Entrada). |
| POST | `correo/hilos/<id>/seguimiento/` | Solo lo que cambia: `{usuario_id, estado, prioridad, vence_en, plazo: "cuenta"}` → `{asignacion}`. |
| GET · PUT | `correo/etiquetas/`, `correo/hilos/<id>/etiquetas/` | Catálogo; poner `{ids[], nueva?}`. |
| POST · DELETE | `correo/hilos/<id>/notas/[<id>/]` | Nota interna; borra el autor o quien administra. |
| POST | `correo/hilos/<id>/tareas/[<id>/]` | Crear `{titulo, responsable_id, vence_en, prioridad, aviso_horas}` o marcar `{hecha}`. |
| POST · DELETE | `correo/hilos/<id>/vinculos/[<id>/]` | `{tipo: cotizacion\|proyecto\|solicitud\|informe, codigo}`. |
| GET | `correo/plantillas/?hilo=`, `correo/firmas/` | Plantillas de respuesta y firmas que puedo usar (se editan en la web). |
| POST | `correo/mensajes/<id>/reintentar/` | Reintentar un envío fallido (202). |
| GET | `correo/vencimientos/?mios=1` | Plazos de conversaciones y tareas, vencidos primero. |
| GET · POST | `correo/hilos/<id>/cotizacion/` | «+ Cotización»: propuesta leída del correo / `{url}` firmada a «Nueva cotización» del LIMS (requiere `cotizaciones.crear`). |
| GET | `correo/clientes/?q=`, `correo/cotizaciones/?q=` | Buscar cliente y cotización. |
| POST | `correo/borradores/<id>/cotizacion/` | Adjuntar el PDF de una oferta. |
| GET | `correo/contacto/?correo=&empresa=1` | Historial con un contacto o su empresa. |

`POST correo/borradores/` acepta también `{responder_a, modo, plantilla?}`: arma la respuesta o el reenvío como en la
web (destinatarios, asunto, firma; la cita se agrega al enviar). `PATCH` acepta `firma_id` (`null` = sin firma). La
bandeja acepta `asignado`, `estado`, `prioridad`, `etiqueta` y `vencidos=1`; la búsqueda, además `asunto`, `cliente`,
`proyecto`, `responsable`, `estado`, `etiqueta` y `tipo_archivo`.

La app guarda el borrador en el servidor cada pocos segundos mientras se escribe (PATCH) y al salir; así nada se
pierde si se corta la señal (sin cache offline en v1).


### Avisos push de correo nuevo (v1.1, HU-APP-09)

| Método | Ruta | Qué hace |
|---|---|---|
| POST | `dispositivos/` | `{token, plataforma: android\|ios}` → `{registrado, avisos_activos}`. Al entrar y cada vez que Firebase entregue un token nuevo. |
| DELETE | `dispositivos/` | `{token}` → 204. Al cerrar sesión, antes de `auth/logout/`. |

Cuando llega un correo a la Bandeja de entrada de una cuenta, la tarea `api.tasks.avisar_correo_nuevo` (cola `correo`)
avisa a cada celular de quien ve esa cuenta: título = remitente, texto = asunto, `data = {tipo: "correo", hilo_id, cuenta}`
para abrir `correo/hilos/<hilo_id>/` al tocarlo. **Nunca el cuerpo ni adjuntos.** Un aviso por conversación (el nuevo
reemplaza al anterior). Nada de No deseado, enviados ni borradores. Canal Android: `correo`.

Apagado hasta configurar Firebase: crear el proyecto de Firebase de VICAF, una cuenta de servicio con permiso de
Firebase Cloud Messaging, dejar su JSON en el servidor fuera del repo (legible por `www-data`) y poner su ruta en
`FCM_CREDENCIALES` del `.env`; reiniciar `vicafworker` y `vicaflab`. Los tokens que Firebase da por muertos se apagan solos.

### Responder

- Sale de la misma cuenta del hilo, con la firma predeterminada de la cuenta (o la personal «para respuestas»), el
  asunto `RE:`/`RV:` y la cita del original, igual que la web. Queda en la Bandeja de salida y Celery lo envía.
- Sin `para`/`cc` se usan los destinatarios de la web (responder: el remitente; a todos: además los demás, sin las
  cuentas de VICAF). Si la app los manda, reemplazan a los sugeridos. Reenviar exige `para` y conserva los adjuntos.
- `texto` es lo normal (se escapa y se pasa a párrafos). `html` se sanitiza igual que en la web.
- Sin `mensaje_id` se responde al último mensaje del hilo (fuera de Papelera y No deseado).
- `clave`: un UUID que genera la app por cada respuesta. Si se corta la señal y la app reintenta con la misma clave,
  devuelve el mismo mensaje y no envía dos veces (1 hora).
- Límite: 20 respuestas por minuto por usuario (`API_CORREO_RESPONDER_LIMITE`); al pasarlo, 429 con `Retry-After`.
- Si el correo rebota, el mensaje queda `estado_envio: "fallido"` (se ve al abrir el hilo otra vez) y se puede
  reintentar con `correo/mensajes/<id>/reintentar/`.

### Bandeja en la app [Decisión Gerente 2026-12-03]

- 20 conversaciones por página y botón **«Cargar más»** al final (sin scroll infinito). Encima del botón:
  «Mostrando 1–`hasta` de `total`». `hay_mas: false` = ocultar el botón.
- Al cargar la página siguiente, descartar las filas cuyo `id` ya está en la lista (si llegó correo nuevo, la lista se
  corre). Tirar hacia abajo para actualizar vuelve a pedir la página 1.
- Diseño de la fila: ver `docs/api/diseno-bandeja-app.html`.

### Mostrar un correo en la app

- `cuerpo_html` ya viene sin scripts, sin `on*` y sin `javascript:`; las imágenes remotas vienen como
  `data-src-bloqueada` (no cargan). Pintarlo **sin JavaScript** y sin cargar recursos de red, salvo las imágenes
  del propio correo (`cid:`), que traen un enlace firmado del host del correo de 300 s. La app Flutter
  (`app_movil/`) lo pinta con widgets nativos (`flutter_widget_from_html_core`), sin WebView.
- Reenviar acepta `texto` vacío (sin comentario); responder no.
- Si `sin_verificar` es `true`, mostrar el aviso de posible suplantación como en la web.
- Sin cache offline en v1: solo lo último abierto, en memoria.

## LIMS (pestaña Inicio de la app)

| Método | Ruta | Auth | Qué hace |
|---|---|---|---|
| GET | `lims/dashboard/?periodo=mes\|6m\|12m\|rango&desde=&hasta=` | Bearer | Mismas cifras que `/dashboard/` del LIMS web (HU-APP-10 a 14). Sale de `core/dashboard.py` sin lógica propia; lista blanca en `api/dashboard.py` (sin montos, RUC ni nombres de clientes). |

- Lo ve todo usuario activo, como la web [Decisión Gerente 2026-12-09]. Las vencidas no dependen del periodo y,
  para quien no tiene `ensayos.ver_todos`, solo cuentan las solicitudes con ensayos suyos.
- `comercial.tasa_aceptacion` es `null` si nada se decidió: la app muestra «—», no 0 %.
- Series: `comercial.por_mes` (una fila por mes del periodo), `laboratorio.ensayos_semana` (12 semanas),
  `clientes.nuevos_por_mes` (12 meses) e `informes.emitidos_por_mes`.

### Panel de proyectos · HU-APP-20 a 22

| Método | Ruta | Permiso | Qué hace |
|---|---|---|---|
| GET | `lims/panel/proyectos/?q=&tab=&periodo=hoy\|todas\|rango&desde=&hasta=&pagina=` | `proyectos.ver` | El panel de escritorio (`proyectos/avance.py`): proyectos abiertos de 20 en 20, con su cotización, % de avance, etapas por muestra (por ingresar, recibidas, en ensayo, con informe), acción más urgente y pestaña. `periodo=hoy` por defecto (movimiento del día). |
| GET | `lims/panel/proyectos/<id>/` | `proyectos.ver` | Lo mismo de un proyecto, con descripción y qué puede hacer el usuario con las muestras. |
| GET | `lims/recepciones/?proyecto_id=` | `muestras.ver` | Las recepciones de ese proyecto (las de su cotización). |

El proyecto nace de una cotización aprobada y de él cuelgan muestras, ensayos, resultados e informes. Sin montos ni voucher.

### Muestras (recepciones) · HU-APP-15 a 19

| Método | Ruta | Permiso | Qué hace |
|---|---|---|---|
| GET | `lims/recepciones/?q=&filtro=hoy\|semana\|sin_solicitud&pagina=` | `muestras.ver` | 20 por página (hasta 50). Cada fila: N°, cliente, proyecto, cotización, procedencia, n.º de muestras y estado (`sin_solicitud`, `pendiente`, `proceso`, `finalizado`). `puede_crear`. |
| GET | `lims/recepciones/<id>/` | `muestras.ver` | Cabecera y muestras con código V-M, tipo, cantidad, unidad, masa y estado de su ensayo. `puede_editar`. |
| POST | `lims/recepciones/` | `muestras.crear` | `{proyecto_id, responsable_cliente, telefono, procedencia, fecha_recepcion?, fecha_muestreo?, clave?, muestras: [{tipo_muestra_id, cantidad, unidad_medida_id?, masa, descripcion?, observaciones?}]}` → 201 con el detalle. |
| POST | `lims/recepciones/<id>/muestras/` | `muestras.editar` | `{muestras: [...], clave?}`: agrega a continuación. |
| POST | `lims/recepciones/<id>/pdf/` | `muestras.ver` | `{url, expira_en: 300}`: el PDF de la web por enlace firmado, sin sesión. |
| POST | `lims/recepciones/<id>/whatsapp/` | `muestras.ver` | `{telefono?}` → `{url}` con el mismo texto que la web. |
| GET | `lims/proyectos/?q=` | `muestras.crear` | Proyectos abiertos con cotización (hasta 50) para una recepción nueva. |
| GET | `lims/catalogos/muestras/` | `muestras.ver` | Tipos de muestra y unidades activas. |

El guardado es el mismo de la web (`proyectos/recepciones.py`): procedencia y quien entrega en mayúsculas,
ítems a continuación y código de laboratorio al guardar. `clave` (UUID de la app) evita registrar dos veces
si la app reintenta. Sin RUC, montos, vouchers ni código confidencial.

## Errores

| Código | Cuándo | Qué hace la app |
|---|---|---|
| 400 | Faltan campos o no son válidos (por campo: `{"para": [...]}`) | Mostrar validación |
| 403 | Clave temporal, o rol insuficiente en esa cuenta de correo | Ocultar la acción (usar `puede_gestionar`) |
| 404 | No existe o no es de tus cuentas (no se distingue a propósito) | Volver a la lista |
| 401 | Login: «Usuario o contraseña incorrectos.» (mismo texto si el usuario no existe o está inactivo). Otras rutas: token vencido o inválido | En `me`/otras: probar `refresh` una vez; si también da 401, volver al login |
| 429 | Demasiados intentos. Trae `Retry-After` (segundos) | Mostrar «Espera N segundos» |

## Reglas para el cliente Flutter

- Enviar `Authorization: Bearer <access>` en cada petición protegida.
- Guardar `refresh` en almacenamiento seguro (`flutter_secure_storage`: Keychain / Keystore), nunca en `SharedPreferences`.
- Tras cada `refresh` guardar **el nuevo refresh**: el anterior queda anulado. Si dos peticiones renuevan a la vez, la segunda recibe 401; serializar la renovación (un solo `refresh` en vuelo).
- Si `debe_cambiar_clave` es `true`, la app debe mostrar la pantalla de cambio de contraseña (`auth/cambiar-clave/`). Mientras tanto todo endpoint que no sea `auth/me/` o `auth/cambiar-clave/` responde **403** (`SinClaveTemporal`, igual que el LIMS web).
- Tras cambiar la contraseña, reemplazar los dos tokens guardados por los que devuelve la respuesta.
- Entra cualquier usuario activo del LIMS [Decisión Gerente 2026-12-03]; lo que ve cada uno lo deciden sus permisos `módulo.acción`.
- La app nativa no necesita CORS. Si algún día se compila para web, habrá que agregarlo.

## Configuración (`.env`, todo opcional)

| Variable | Por defecto | Uso |
|---|---|---|
| `API_JWT_SIGNING_KEY` | `SECRET_KEY` | Clave de firma de los JWT. Cambiarla cierra todas las sesiones de la app. |
| `API_ACCESS_MINUTOS` | 15 | Vida del access |
| `API_REFRESH_DIAS` | 7 | Vida del refresh (con rotación, se renueva mientras se use) |
| `API_LOGIN_LIMITE_IP` | `10/min` | Intentos de login por IP |
| `API_LOGIN_LIMITE_USUARIO` | `5/min` | Intentos de login por usuario o correo |
| `API_REFRESH_LIMITE` | `30/min` | Renovaciones y cierres por IP |
| `API_CAMBIAR_CLAVE_LIMITE` | `5/min` | Cambios de contraseña por usuario |
| `API_CORREO_RESPONDER_LIMITE` | `20/min` | Respuestas de correo por usuario |
| `FCM_CREDENCIALES` | vacío (apagado) | Ruta al JSON de la cuenta de servicio de Firebase para los avisos push |
| `FCM_PROYECTO` | el del JSON | Proyecto de Firebase |
| `API_NUM_PROXIES` | 0 (dev), 1 (prod) | Proxies delante de gunicorn, para leer la IP real de `X-Forwarded-For` |

Los límites usan el cache (Redis DB 0). Limpiar el cache reinicia los contadores.

## Despliegue

Correo v1.1: `migrate` (crea `api_dispositivomovil`).


1. `pip install -r requirements.txt` (nuevas: djangorestframework, djangorestframework-simplejwt, drf-spectacular).
2. `SITE_ROLE=lab ... python manage.py migrate` (crea las tablas de la lista negra de tokens `token_blacklist_*`).
3. Reiniciar `vicaflab`. nginx no cambia: `/api/` ya pasa por el `location /` del laboratorio, que envía `X-Forwarded-For` (`proxy_params`).
4. Opcional, limpieza periódica de tokens vencidos: `python manage.py flushexpiredtokens`.

## Pruebas

```bash
DJANGO_SETTINGS_MODULE=grupovicaf.settings.test_local CORREO_ENVIO=simulado SITE_ROLE=lab python manage.py test api
# Regenerar el contrato tras cambiar la API:
SITE_ROLE=lab python manage.py spectacular --file docs/api/openapi-v1.yaml --validate --fail-on-warn
```
