#!/usr/bin/env bash
# Usage: ./restore.sh dumps/lostfound_YYYYMMDD_HHMMSS.dump
# Restores into a NEW database called lostfound_restored so the live data is never touched.
set -euo pipefail
docker exec campusfinder-db psql -U postgres -c "DROP DATABASE IF EXISTS lostfound_restored" -c "CREATE DATABASE lostfound_restored"
docker exec -i campusfinder-db pg_restore -U postgres -d lostfound_restored < "$1"
docker exec campusfinder-db psql -U postgres -d lostfound_restored -c "SELECT count(*) AS items FROM items"
