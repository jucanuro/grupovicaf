#!/usr/bin/env bash
# Prueba de restauración: baja de la copia un archivo al azar y comprueba que es idéntico al original.
# No escribe nada en R2 ni en el origen: solo lee y deja el archivo en /tmp (que se borra al terminar).
set -euo pipefail
ENV_FILE="${1:-/var/www/projects/grupovicaf/.respaldo_externo.env}"
if [ -z "${RESPALDO_ORIGEN:-}" ]; then
    set -a; . "$ENV_FILE"; set +a
    export RCLONE_CONFIG_R2_TYPE=s3 RCLONE_CONFIG_R2_PROVIDER=Cloudflare RCLONE_CONFIG_R2_ENV_AUTH=false
    export RCLONE_CONFIG_R2_ACCESS_KEY_ID="$R2_ACCESS_KEY" RCLONE_CONFIG_R2_SECRET_ACCESS_KEY="$R2_SECRET_KEY"
    export RCLONE_CONFIG_R2_ENDPOINT="$R2_ENDPOINT" RCLONE_CONFIG_R2_NO_CHECK_BUCKET=true
    ORIGEN="r2:${R2_BUCKET_ORIGEN:-vicaf-correo}"; COPIA="r2:${R2_BUCKET_RESPALDO:-vicaf-correo-respaldo}/correo"
else
    ORIGEN="$RESPALDO_ORIGEN"; COPIA="$RESPALDO_DESTINO_CORREO"
fi
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
archivo="$(rclone lsf "$COPIA" --files-only -R | shuf -n 1)"
[ -n "$archivo" ] || { echo "La copia está vacía."; exit 1; }
rclone copyto "$COPIA/$archivo" "$TMP/restaurado"
if rclone lsf "$ORIGEN/$archivo" >/dev/null 2>&1; then
    rclone copyto "$ORIGEN/$archivo" "$TMP/original"
    cmp -s "$TMP/original" "$TMP/restaurado" && echo "OK: '$archivo' restaurado y es idéntico al original." || { echo "DIFIERE: $archivo"; exit 1; }
else
    echo "OK: '$archivo' se pudo restaurar ($(stat -c%s "$TMP/restaurado") bytes). El original ya no existe en el origen: la copia lo conserva."
fi
