#!/bin/sh
set -e

BACKUP_DIR="${BACKUP_DIR:-./backups}"
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
mkdir -p "$BACKUP_DIR"

echo "Backing up PostgreSQL database..."
docker compose exec -T db pg_dump -U "${POSTGRES_USER:-yula_user}" "${POSTGRES_DB:-yula_hrms}" > "$BACKUP_DIR/yula_hrms_${TIMESTAMP}.sql"

echo "Backing up uploads (resumes, documents, payslips, logos)..."
tar -czf "$BACKUP_DIR/yula_uploads_${TIMESTAMP}.tar.gz" -C . uploads

echo "Backup completed in $BACKUP_DIR:"
ls -lh "$BACKUP_DIR/yula_hrms_${TIMESTAMP}.sql" "$BACKUP_DIR/yula_uploads_${TIMESTAMP}.tar.gz"
