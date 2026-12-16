#!/usr/bin/env bash
# Grupo VICAF — actualización de despliegue (después del primer setup).
# Correr como el usuario dueño de /var/www/projects/grupovicaf (o con sudo -u).
# No toca la base de datos más allá de `migrate`; no hace backup por sí solo
# (el backup diario corre aparte, ver vicafbackup.timer) — si vas a aplicar
# una migración riesgosa, corre deploy/scripts/backup.sh a mano antes.
set -euo pipefail

PROJECT_DIR="/var/www/projects/grupovicaf"
VENV="$PROJECT_DIR/venv/bin"
RAMA="${1:-main}"

cd "$PROJECT_DIR"

echo "==> git pull origin $RAMA"
git fetch origin
git checkout "$RAMA"

# mediafiles/ es el MEDIA_ROOT real (firmas, logos, informes subidos). Si el
# pull deja de versionar archivos de ahí (VCF-INFRA T3 los sacó del repo),
# git los BORRARÍA del disco: se copian antes y se reponen después sin pisar.
RESPALDO_MEDIA=""
if [ -n "$(git diff --name-only --diff-filter=D HEAD "origin/$RAMA" -- mediafiles/)" ]; then
    RESPALDO_MEDIA="/var/backups/grupovicaf/mediafiles-predeploy-$(date +%Y%m%d-%H%M%S)"
    echo "==> el pull quita archivos de mediafiles/ del repo: copia en $RESPALDO_MEDIA"
    cp -a mediafiles "$RESPALDO_MEDIA"
fi

git pull origin "$RAMA"

if [ -n "$RESPALDO_MEDIA" ]; then
    echo "==> reponiendo en disco los archivos de mediafiles/ que git quitó"
    cp -an "$RESPALDO_MEDIA/." mediafiles/
fi

echo "==> pip install -r requirements.txt"
"$VENV/pip" install --no-cache-dir -r requirements.txt

echo "==> npm ci && build:css"
npm ci
npm run build:css

echo "==> migrate (settings.prod)"
DJANGO_SETTINGS_MODULE=grupovicaf.settings.prod "$VENV/python" manage.py migrate --noinput

echo "==> collectstatic (settings.prod)"
DJANGO_SETTINGS_MODULE=grupovicaf.settings.prod "$VENV/python" manage.py collectstatic --noinput

echo "==> check --deploy (rol web, solo informativo — no aborta el deploy)"
SITE_ROLE=web DJANGO_SETTINGS_MODULE=grupovicaf.settings.prod "$VENV/python" manage.py check --deploy || true

echo "==> restart de servicios"
sudo systemctl restart vicaflab.service
sudo systemctl restart vicafweb.service
sudo systemctl restart vicafworker.service
sudo systemctl restart vicafbeat.service
# Portal de clientes: solo si ya se instaló la unidad (sección «Portal de clientes» del INSTRUCTIVO).
HAY_CLIENTES=0
if systemctl list-unit-files vicafclientes.service --no-legend 2>/dev/null | grep -q vicafclientes; then
    HAY_CLIENTES=1
    sudo systemctl restart vicafclientes.service
fi

echo "==> healthcheck"
sleep 2
FALLO=0
PARES="vicaflab:/run/gunicorn/vicaflab.sock vicafweb:/run/gunicorn/vicafweb.sock"
[ "$HAY_CLIENTES" -eq 1 ] && PARES="$PARES vicafclientes:/run/gunicorn/vicafclientes.sock"
for par in $PARES; do
    nombre="${par%%:*}"
    sock="${par##*:}"
    if curl -s -o /dev/null -w "  %{http_code}" --unix-socket "$sock" http://localhost/ ; then
        echo "  <- $nombre ($sock) responde"
    else
        echo "  !! $nombre ($sock) no responde"
        FALLO=1
    fi
done

SERVICIOS="vicaflab vicafweb vicafworker vicafbeat"
[ "$HAY_CLIENTES" -eq 1 ] && SERVICIOS="$SERVICIOS vicafclientes"
for servicio in $SERVICIOS; do
    if ! systemctl is-active --quiet "$servicio"; then
        echo "  !! $servicio no está activo (systemctl status $servicio)"
        FALLO=1
    fi
done

if [ "$FALLO" -ne 0 ]; then
    echo "==> DEPLOY CON PROBLEMAS — revisa journalctl -u vicaflab -u vicafweb -u vicafworker -u vicafbeat"
    exit 1
fi

echo "==> deploy OK"
