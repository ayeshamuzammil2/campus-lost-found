#!/usr/bin/env bash
# Logical backup of the CampusFinder database from the Docker container.
set -euo pipefail
mkdir -p "$(dirname "$0")/dumps"
FILE="$(dirname "$0")/dumps/lostfound_$(date +%Y%m%d_%H%M%S).dump"
docker exec campusfinder-db pg_dump -U postgres -Fc lostfound > "$FILE"
echo "Backup written to $FILE"
