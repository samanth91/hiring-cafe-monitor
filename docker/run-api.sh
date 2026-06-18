#!/usr/bin/env bash
# macOS / Linux — start the REST API in Docker
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker is not installed. Install Docker Desktop:"
  echo "  macOS:   https://docs.docker.com/desktop/setup/install/mac-install/"
  echo "  Linux:   https://docs.docker.com/engine/install/"
  exit 1
fi

mkdir -p data/resumes data/logs resume

echo "Building image..."
docker compose build api

echo "Initializing config and resume templates..."
docker compose --profile tools run --rm init

echo "Starting API on http://localhost:${HCM_API_PORT:-8080}"
docker compose up api -d

echo ""
echo "Ready!"
echo "  Health:  curl http://localhost:${HCM_API_PORT:-8080}/health"
echo "  Docs:    http://localhost:${HCM_API_PORT:-8080}/docs"
echo "  Logs:    docker compose logs -f api"
echo "  Stop:    docker compose down"
echo ""
echo "Run pipeline:"
echo '  curl -X POST http://localhost:'"${HCM_API_PORT:-8080}"'/api/v1/pipeline \'
echo '    -H "Content-Type: application/json" \'
echo '    -d '"'"'{"steps":{"fetch":true,"prepare_resumes":true,"apply":true}}'"'"