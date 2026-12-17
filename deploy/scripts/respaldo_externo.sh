#!/usr/bin/env bash
# Respaldo externo (R2): copia los adjuntos del correo y los respaldos diarios a un bucket APARTE y bloqueado.
#
#   · SOLO COPIA. Nunca usa sync, move, delete ni purge: lo que se borre en el origen se conserva en la copia.
#   · No sobrescribe (--ignore-existing): el bucket de respaldo tiene bloqueo de retención y no lo admitiría.
#   · La copia entre buckets de la misma cuenta es del lado de Cloudflare: no pasa por este servidor.
#   · Verifica que no falte nada (rclone check) y avisa por correo si algo falla (core avisar_respaldo).
#
# Variables (archivo /var/www/projects/grupovicaf/.respaldo_externo.env, permisos 600; ver su .example):
#   R2_ENDPOINT, R2_ACCESS_KEY, R2_SECRET_KEY, R2_BUCKET_ORIGEN (vicaf-correo), R2_BUCKET_RESPALDO (vicaf-correo-respaldo)
# Solo para pruebas: RESPALDO_ORIGEN / RESPALDO_DESTINO_CORREO / RESPALDO_DESTINO_SERVIDOR / RESPALDO_AVISO_CMD.
set -uo pipefail

PROJECT_DIR="${PROJECT_DIR:-/var/www/projects/grupovicaf}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/grupovicaf}"
ESTADO="${RESPALDO_EXTERNO_ESTADO:-$BACKUP_DIR/respaldo_externo.estado}"
AVISO_CMD="${RESPALDO_AVISO_CMD:-$PROJECT_DIR/venv/bin/python $PROJECT_DIR/manage.py avisar_respaldo}"

if [ -z "${RESPALDO_ORIGEN:-}" ]; then
    : "${R2_ENDPOINT:?falta R2_ENDPOINT}"; : "${R2_ACCESS_KEY:?falta R2_ACCESS_KEY}"; : "${R2_SECRET_KEY:?falta R2_SECRET_KEY}"
    export RCLONE_CONFIG_R2_TYPE=s3 RCLONE_CONFIG_R2_PROVIDER=Cloudflare RCLONE_CONFIG_R2_ENV_AUTH=false
    export RCLONE_CONFIG_R2_ACCESS_KEY_ID="$R2_ACCESS_KEY" RCLONE_CONFIG_R2_SECRET_ACCESS_KEY="$R2_SECRET_KEY"
    export RCLONE_CONFIG_R2_ENDPOINT="$R2_ENDPOINT" RCLONE_CONFIG_R2_NO_CHECK_BUCKET=true
    ORIGEN="r2:${R2_BUCKET_ORIGEN:-vicaf-correo}"
    DESTINO_CORREO="r2:${R2_BUCKET_RESPALDO:-vicaf-correo-respaldo}/correo"
    DESTINO_SERVIDOR="r2:${R2_BUCKET_RESPALDO:-vicaf-correo-respaldo}/servidor"
else
    ORIGEN="$RESPALDO_ORIGEN"; DESTINO_CORREO="$RESPALDO_DESTINO_CORREO"; DESTINO_SERVIDOR="$RESPALDO_DESTINO_SERVIDOR"
fi

# Pocas transferencias a la vez: el servidor tiene poca memoria. Nada de borrar ni sobrescribir.
OPC=(--ignore-existing --transfers 2 --checkers 4 --retries 3 --low-level-retries 5 --stats-one-line --log-level NOTICE)

avisar() {  # $1 asunto, $2 mensaje
    echo "[respaldo-externo] $(date -Iseconds) — $1: $2" >&2
    $AVISO_CMD --asunto "$1" --mensaje "$2" >/dev/null 2>&1 || echo "[respaldo-externo] no se pudo enviar el aviso" >&2
}
fallar() { avisar "Respaldo externo: FALLÓ" "$1"; exit 1; }

echo "[respaldo-externo] $(date -Iseconds) — copiando adjuntos del correo (sin borrar, sin sobrescribir)..."
rclone copy "$ORIGEN" "$DESTINO_CORREO" "${OPC[@]}" || fallar "No se pudieron copiar los adjuntos del correo."

if [ -d "$BACKUP_DIR" ]; then
    echo "[respaldo-externo] $(date -Iseconds) — copiando respaldos recientes de la base y de archivos..."
    rclone copy "$BACKUP_DIR" "$DESTINO_SERVIDOR" "${OPC[@]}" --max-age 3d \
        --include "*.dump" --include "*.tar.gz" || fallar "No se pudieron copiar los respaldos de la base."
fi

echo "[respaldo-externo] $(date -Iseconds) — verificando que no falte nada en la copia..."
if ! rclone check "$ORIGEN" "$DESTINO_CORREO" --one-way --size-only --quiet 2>/tmp/respaldo_externo_check.$$; then
    # Pudo llegar correo nuevo mientras copiábamos: se reintenta una vez antes de dar la alarma.
    rclone copy "$ORIGEN" "$DESTINO_CORREO" "${OPC[@]}" || fallar "Reintento de copia fallido."
    if ! rclone check "$ORIGEN" "$DESTINO_CORREO" --one-way --size-only --quiet 2>/tmp/respaldo_externo_check.$$; then
        faltan="$(grep -c 'not in' /tmp/respaldo_externo_check.$$ || true)"
        rm -f /tmp/respaldo_externo_check.$$
        fallar "Faltan archivos en la copia (${faltan:-varios}). Revisar con: rclone check $ORIGEN $DESTINO_CORREO --one-way"
    fi
fi
rm -f /tmp/respaldo_externo_check.$$

n_origen="$(rclone lsf "$ORIGEN" --files-only -R 2>/dev/null | wc -l)"
n_copia="$(rclone lsf "$DESTINO_CORREO" --files-only -R 2>/dev/null | wc -l)"
mkdir -p "$(dirname "$ESTADO")"
printf '{"ultimo_ok":"%s","archivos_origen":%s,"archivos_copia":%s}\n' "$(date -Iseconds)" "$n_origen" "$n_copia" > "$ESTADO"
echo "[respaldo-externo] $(date -Iseconds) — OK: origen $n_origen archivos, copia $n_copia (la copia puede tener más: conserva lo borrado)"
