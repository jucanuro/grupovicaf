# App móvil VICAF (Flutter)

App Android del personal de Grupo VICAF. Empieza por el **correo** (HU-APP-01 a 09);
después vendrán LIMS, agenda y el resto (ver mockups en el canvas del proyecto).

Consume la API REST `/api/v1/` del LIMS (contrato: `../docs/api/openapi-v1.yaml`).
La app **no tiene lógica de negocio propia**: permisos, destinatarios sugeridos, firma,
cita del original, sanitización y envío los decide el servidor (`correo/respuestas.py`,
el mismo código que la web). La app nunca ve credenciales SMTP.

## Qué hace

Diseño 2026-12 (claro y oscuro, `lib/tema.dart`): azul VICAF con degradado a índigo, tarjetas redondeadas, botones
tipo píldora e iconos redondeados. Paridad con el correo de escritorio: `../docs/api/paridad-correo-app.md`.

| Pantalla | Archivo | Qué hace |
|---|---|---|
| Entrar | `lib/pantallas/login.dart` | Usuario o correo + contraseña (JWT). Clave temporal: obliga a cambiarla. |
| Inicio | `lib/pantallas/inicio.dart` | Barra inferior: Correo (con no leídos), Pendientes y Más. |
| Bandeja | `lib/pantallas/bandeja.dart` | Buscador, filtros rápidos (míos, sin asignar, vencidos, alta, etiqueta), 20 por página con «Cargar más» (Decisión Gerente 2026-12-03), deslizar para archivar/eliminar, selección múltiple (leído, fijar, spam, mover), cuentas y carpetas en el menú (crear/borrar carpetas personales). |
| Conversación | `lib/pantallas/hilo.dart` | Pestañas Conversación (avisos, adjuntos Ver/Descargar, reintentar, respuestas rápidas), Seguimiento (responsable, estado, prioridad, plazo, etiquetas, tareas, notas, vínculos, «+ Cotización») y Actividad (bitácora). |
| Redactar / responder | `lib/pantallas/redactar.dart` | Siempre un borrador en el servidor con autoguardado: nuevo, respuesta, reenvío o borrador guardado. Para/CC/CCO, adjuntos y oferta del LIMS, firma, plantillas; el servidor pone firma y cita. |
| Buscar | `lib/pantallas/buscar.dart` | La búsqueda de la web con filtros (cuenta, carpeta, adjuntos y tipo, fechas, estado, etiqueta). |
| Cotización | `lib/pantallas/cotizacion.dart` | «+ Cotización»: revisa lo leído del correo y continúa en el LIMS. |
| Contacto | `lib/pantallas/contacto.dart` | Historial con la persona o su empresa y sus cotizaciones. |
| Pendientes | `lib/pantallas/pendientes.dart` | Plazos y tareas del correo (todos o míos), vencidos primero. |
| Más | `lib/pantallas/mas.dart` | Perfil, tema (sistema/claro/oscuro), firmas, cambiar contraseña, cerrar sesión. |
| Capacitaciones | `lib/pantallas/capacitaciones/` | Más → Capacitaciones (HU-APP-40 a 45, paridad con `capacitaciones.<dominio>`; solo usuarios del LIMS con perfil de capacitaciones). Portal (Pendientes, Mis capacitaciones, A mi cargo, Resultados), responder la evaluación (la nota la calcula el servidor), registrar ejecución con asistencia y fotos, examen en línea del capacitador, recuperaciones, avisos y, para RR. HH., plan, ficha, programar/editar, reprogramar, definir hora, cancelar, eliminar (solo lo que el servidor permite: con evidencias solo se cancela), publicar examen, resultados y retroalimentación, indicadores, inasistencias, personal, historial, configuración y descargas (CSV/Excel/FOR-008/ZIP por enlace firmado de 60 s). API `api/capacitaciones.py`. El ingreso por código sigue solo en la web. |
| Avisos | `lib/push.dart` | FCM: solo remitente y asunto; tocar el aviso abre el hilo. Apagado si no se compila con Firebase. |

Seguridad: tokens en el almacenamiento cifrado de Android (`flutter_secure_storage`), el
access se renueva solo una vez por 401 (el refresh rota), sin copia de seguridad de la app
(`allowBackup=false`), sin http en release. El HTML del correo se pinta con widgets nativos
(`flutter_widget_from_html_core`), no con un WebView: no hay JavaScript que ejecutar, y cada
enlace muestra su destino real antes de abrirse.

## Probar en el navegador (local, lo más rápido)

Para ver las pantallas sin emulador ni celular. Solo para pruebas: la app que se publica es la de Android.

```bash
# 1. LIMS local (Docker) con un usuario y correos de ejemplo
docker compose -f docker-compose.dev.yml up -d
docker compose -f docker-compose.dev.yml exec lab python manage.py createsuperuser
docker compose -f docker-compose.dev.yml exec lab python manage.py seed_correo_demo --usuario <usuario>

# 2. App en http://localhost:5000 (ábrela en Chrome de Windows; en WSL «localhost» llega igual)
cd app_movil
flutter pub get
flutter run -d web-server --web-port 5000 --dart-define=API_URL=http://localhost:8100/api/v1
```

La API acepta el navegador gracias a `api/cors_dev.py`: CORS solo con `DEBUG=True`, solo en `/api/v1/` y solo desde
`http://localhost:<puerto>` o `http://127.0.0.1:<puerto>` (`API_CORS_ORIGENES_DEV` para cambiarlo). En producción no
existe. En el navegador no hay avisos push ni cámara nativa. Si el LIMS usa otro `LAB_HOST_PORT`, cambia el 8100.

## Comandos

```bash
flutter pub get
flutter analyze
flutter test                         # pruebas con un servidor falso (sin red)

# Contra el LIMS local (con `python manage.py seed_correo_demo --usuario <u>`):
API_URL=http://127.0.0.1:8100/api/v1 API_USUARIO=<u> API_CLAVE=<clave> flutter test test/contrato_test.dart

# Emulador Android contra el LIMS local (10.0.2.2 = el PC; http solo se permite en debug)
flutter run --dart-define=API_URL=http://10.0.2.2:8100/api/v1

# APK para producción
flutter build apk --release --dart-define=API_URL=https://laboratorio.grupovicaf.com/api/v1
```

Avisos push: crear el proyecto de Firebase de VICAF, app Android `com.grupovicaf.app`, y
compilar con `--dart-define=FCM_API_KEY=… FCM_APP_ID=… FCM_SENDER_ID=… FCM_PROYECTO=…`
(en el servidor, `FCM_CREDENCIALES` y `FCM_PROYECTO` del `.env`). Sin ellos la app funciona
igual, sin avisos. En el CI esos cuatro valores van como *variables* del repositorio
(Settings → Secrets and variables → Actions → Variables) con el mismo nombre. El aviso usa el
canal «correo» (importancia alta, `MainActivity.kt`).

CI: `.github/workflows/app-movil.yml` analiza, prueba y deja un APK de prueba en
Actions → «Artifacts» (`vicaf-apk`, 14 días). Sin firma configurada va con la clave de
depuración: sirve para probar, pero un APK nuevo puede no instalarse encima del anterior.

### Firma de publicación

Se crea una sola vez y se guarda fuera del repo (si se pierde, no se puede actualizar la app
instalada):

```bash
docker run --rm -it --user "$(id -u):$(id -g)" -v "$HOME/claves-vicaf:/k" eclipse-temurin:21 \
  keytool -genkeypair -keystore /k/vicaf.jks -alias vicaf -keyalg RSA -keysize 2048 -validity 10000
```

En GitHub → Settings → Secrets and variables → Actions: `ANDROID_KEYSTORE_BASE64`
(`base64 -w0 ~/claves-vicaf/vicaf.jks`) y `ANDROID_KEYSTORE_CLAVE` (la contraseña).
Para compilar en local, `android/key.properties` con `storeFile` (ruta al `.jks`),
`storePassword`, `keyAlias=vicaf` y `keyPassword`.
