# Capacitaciones — puesta en marcha (HU-LIMS-80 a 92)

Módulo `capacitaciones` en `capacitaciones.grupovicaf.com`, servido por el mismo proceso del LIMS (`vicaflab`), igual
que el correo (DP-LIMS-80). Sin servicios nuevos. **Todo paso en producción se consulta antes con el Gerente.**

## 1. DNS (Cloudflare, lo hace el Gerente)
Registro `A capacitaciones → 35.153.197.74`, **Solo DNS (nube gris)**, como `email` y `clientes`.

## 2. Código y base
Con el despliegue de siempre (`./deploy/scripts/backup.sh` y luego `./deploy/deploy.sh main`):
- Migraciones nuevas: `capacitaciones 0001_initial` (tablas nuevas, no toca otras) y `0002_permisos`
  (permisos `capacitaciones.ver` y `capacitaciones.administrar`, sin rol por defecto).
- Reinicia `vicaflab`, `vicafworker` y `vicafbeat` (beat trae la tarea diaria `capacitaciones.tasks.barrido_diario`, 07:00).

## 3. `.env` de producción
```
CAPACITACIONES_HOST=capacitaciones.grupovicaf.com
CAPACITACIONES_REMITENTE=Capacitaciones VICAF <capacitaciones@grupovicaf.com>
CAPACITACIONES_RESPONDER_A=<correo de RR. HH. que recibe respuestas>
```
Si el `.env` define `ALLOWED_HOSTS` o `CSRF_TRUSTED_ORIGINS`, `prod.py` agrega el host solo. Los correos salen por el
mismo SMTP de SES del módulo de correo (`CORREO_ENVIO=smtp`, `CORREO_SMTP_*`); el dominio ya está verificado en SES.

## 4. nginx + certificado
```
sudo cp deploy/nginx/vicafcapacitaciones.conf /etc/nginx/sites-available/vicafcapacitaciones
sudo ln -s /etc/nginx/sites-available/vicafcapacitaciones /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d capacitaciones.grupovicaf.com
```
No se toca el archivo del laboratorio ni el del correo.

## 5. Administrador inicial (P-CAP-02)
```
SITE_ROLE=lab DJANGO_SETTINGS_MODULE=grupovicaf.settings.prod \
  python manage.py capacitaciones_alta --correo <correo RR. HH.> --usuario <usuario LIMS>
```
Luego, en el LIMS, Administración > Roles: dar «Administrar capacitaciones» al rol de RR. HH. (y «Ver capacitaciones»
al Gerente si lo quiere). El resto del personal lo agrega RR. HH. desde **Personal** en la plataforma.

## 6. Prueba
Entrar a https://capacitaciones.grupovicaf.com con el correo del administrador, recibir el código y crear una
capacitación de prueba con una sola persona de prueba antes de convocar al personal real.

## Reversión
Quitar el enlace de `sites-enabled/vicafcapacitaciones` y recargar nginx deja el módulo fuera de línea sin tocar el LIMS.
Las tablas quedan (no se borran datos).
