#!/bin/sh
# Meet Halfway - update the app on the cloud server.
#
# Run from the project folder on the server:   ./docker/deploy.sh
#
# Gets the latest code from GitHub, rebuilds the web image and restarts only
# the containers that changed. The database volume is kept.
set -e

cd "$(dirname "$0")/.."

git pull --ff-only

# A new cache name for each commit, so browsers replace the files they saved
# for offline use (see PWA_CACHE_VERSION in config/settings.py).
PWA_CACHE_VERSION=$(git rev-parse --short HEAD)
export PWA_CACHE_VERSION

docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build

# Remove the image layers the previous build left behind.
docker image prune -f
