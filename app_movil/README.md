# App móvil VICAF (Flutter)

App Android del personal de Grupo VICAF. Empieza por el **correo** (HU-APP-01 a 09);
después vendrán LIMS, agenda y el resto (ver mockups en el canvas del proyecto).

Consume la API REST `/api/v1/` del LIMS (contrato: `../docs/api/openapi-v1.yaml`).
La app **no tiene lógica de negocio propia**: permisos, destinatarios sugeridos, firma,
cita del original, sanitización y envío los decide el servidor (`correo/respuestas.py`,
el mismo código que la web). La app nunca ve credenciales SMTP.

## Qué hace

| Pantalla | Archivo | Qué hace |
|---|---|---|
| Entrar | `lib/pantallas/login.dart` | Usuario o correo + contraseña (JWT). Clave temporal: obliga a cambiarla. |
| Bandeja | `lib/pantallas/bandeja.dart` | Cuentas y carpetas en el menú lateral; 20 por página, «Cargar más» y «Mostrando 1–20 de N» (Decisión Gerente 2026-12-03); esqueleto al cargar y estado vacío. |
| Hilo | `lib/pantallas/hilo.dart` | Mensajes (abiertos el último y los nuevos), aviso de posible suplantación, «Falló el envío», imágenes externas bloqueadas, adjuntos con enlace firmado (300 s), asignar y atendido. |
| Responder / reenviar | `lib/pantallas/responder.dart` | Texto plano; el servidor agrega firma y cita. Una clave única por envío evita duplicados si la red falla. |
| Redactar | `lib/pantallas/redactar.dart` | Borrador en el servidor con autoguardado, varias cuentas, adjuntos hasta 25 MB. |
| Buscar | `lib/pantallas/buscar.dart` | La misma búsqueda que la web, de 20 en 20. |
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
igual, sin avisos.

CI: `.github/workflows/app-movil.yml` analiza, prueba y deja un APK de prueba en
Actions → «Artifacts» (`vicaf-apk`, 14 días). Ese APK va firmado con la clave de depuración:
sirve para instalarlo a mano y probar, no para la Play Store (la firma de publicación queda
pendiente).
