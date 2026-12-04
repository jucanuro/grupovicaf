# API de la app móvil (VCF-APP) — v1: autenticación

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

## Errores

| Código | Cuándo | Qué hace la app |
|---|---|---|
| 400 | Faltan campos | Mostrar validación |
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
| `API_NUM_PROXIES` | 0 (dev), 1 (prod) | Proxies delante de gunicorn, para leer la IP real de `X-Forwarded-For` |

Los límites usan el cache (Redis DB 0). Limpiar el cache reinicia los contadores.

## Despliegue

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
