#!/usr/bin/env bash
# Backup diario de Postgres (pg_dump -F c) + mediafiles y fotos de ensayos
# (tar.gz), retención 7 días. Pensado para correr como vicafbackup.service (systemd), que ya
# inyecta las variables de /var/www/projects/grupovicaf/.env vía
# EnvironmentFile. Ejecutable a mano para probar: ./deploy/scripts/backup.sh
set -euo pipefail

PROJECT_DIR="/var/www/projects/grupovicaf"
BACKUP_DIR="/var/backups/grupovicaf"
RETENTION_DIAS="${RETENTION_DIAS:-30}"   # 30 días (antes 7): los correos y la base son lo más valioso
FECHA="$(date +%Y%m%d_%H%M%S)"

mkdir -p "$BACKUP_DIR"

: "${DB_NAME:?falta DB_NAME en el entorno}"
: "${DB_USER:?falta DB_USER en el entorno}"
: "${DB_PASSWORD:?falta DB_PASSWORD en el entorno}"
DB_HOST="${DB_HOST:-127.0.0.1}"
DB_PORT="${DB_PORT:-5432}"

echo "[backup] $(date -Iseconds) — volcando Postgres ($DB_NAME)..."
PGPASSWORD="$DB_PASSWORD" pg_dump \
    -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" \
    -F c -f "$BACKUP_DIR/grupovicaf_${FECHA}.dump" \
    "$DB_NAME"

echo "[backup] $(date -Iseconds) — empaquetando mediafiles..."
tar -czf "$BACKUP_DIR/mediafiles_${FECHA}.tar.gz" \
    -C "$PROJECT_DIR" mediafiles

# Fotos y videos de los ensayos: carpeta privada, fuera de mediafiles.
ENSAYOS_DIR="${ENSAYOS_FOTOS_DIR:-$PROJECT_DIR/ensayos_privado}"
if [ -d "$ENSAYOS_DIR" ]; then
    echo "[backup] $(date -Iseconds) — empaquetando fotos de ensayos..."
    tar -czf "$BACKUP_DIR/ensayos_${FECHA}.tar.gz" \
        -C "$(dirname "$ENSAYOS_DIR")" "$(basename "$ENSAYOS_DIR")"
fi

# PDF de informes: carpeta privada, fuera de mediafiles (los entregan las vistas con sesión).
INFORMES_DIR="${INFORMES_PRIVADO_DIR:-$PROJECT_DIR/informes_privado}"
if [ -d "$INFORMES_DIR" ]; then
    echo "[backup] $(date -Iseconds) — empaquetando informes privados..."
    tar -czf "$BACKUP_DIR/informes_${FECHA}.tar.gz" \
        -C "$(dirname "$INFORMES_DIR")" "$(basename "$INFORMES_DIR")"
fi

echo "[backup] $(date -Iseconds) — purgando backups de más de ${RETENTION_DIAS} días..."
find "$BACKUP_DIR" -maxdepth 1 -type f \
    \( -name 'grupovicaf_*.dump' -o -name 'mediafiles_*.tar.gz' -o -name 'ensayos_*.tar.gz' -o -name 'informes_*.tar.gz' \) \
    -mtime "+${RETENTION_DIAS}" -delete

echo "[backup] $(date -Iseconds) — listo: $BACKUP_DIR/grupovicaf_${FECHA}.dump, $BACKUP_DIR/mediafiles_${FECHA}.tar.gz"
