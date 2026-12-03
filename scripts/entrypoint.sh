#!/bin/sh
set -e

echo "Applying database migrations..."
flask db upgrade

if [ "${SEED_DEMO_ON_START:-false}" = "true" ]; then
    echo "Seeding demo data (idempotent)..."
    python scripts/seed_demo_data.py
fi

exec "$@"
