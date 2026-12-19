#!/usr/bin/env bash
set -euo pipefail

# Deploy to a dedicated directory on a Linux host with Docker Compose v2+.
# --check validates the local configuration without any network calls.
cd "$(dirname "${BASH_SOURCE[0]}")/.."
if [[ $# -gt 1 || ( $# -eq 1 && ${1:-} != --check ) ]]; then
  echo "Usage: scripts/deploy-ecs.sh [--check]" >&2
  exit 2
fi
if [[ ! -f .env.production || -L .env.production ]]; then
  echo "Provide a dedicated .env.production using .env.production.example." >&2
  exit 1
fi

if command -v docker-compose >/dev/null; then
  compose=(docker-compose)
else
  compose=(docker compose)
fi
# Inspect only the configured API environment. Do not log the resolved JSON.
env -i PATH="$PATH" "${compose[@]}" --env-file .env.production -f docker-compose.production.yml config --format json |
  python3 backend/scripts/release_preflight.py --compose
if [[ ${1:-} == --check ]]; then
  exit 0
fi

: "${ECS_HOST:?Set ECS_HOST to the server IPv4 address or hostname}"
: "${ECS_USER:=root}"
: "${ECS_DIR:=/opt/weight-bet}"
if [[ ! $ECS_HOST =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*$ ||
      ! $ECS_USER =~ ^[a-z_][a-z0-9_-]*$ ||
      ! $ECS_DIR =~ ^(/[a-z0-9][a-z0-9_-]*)+$ ]]; then
  echo "Invalid ECS_HOST, ECS_USER or ECS_DIR." >&2
  exit 2
fi

remote="${ECS_USER}@${ECS_HOST}"
ssh_opts=(-o StrictHostKeyChecking=yes)
release="$(ssh "${ssh_opts[@]}" "$remote" "umask 077 && mkdir -p '$ECS_DIR' && mktemp -d '$ECS_DIR/release.XXXXXXXX'")"
if [[ ! $release =~ ^$ECS_DIR/release\.[[:alnum:]]{8}$ ]]; then
  echo "Unexpected release directory returned by server." >&2
  exit 1
fi

# Each build starts from an empty backend-only tree. Keep a stable Compose
# project name so upgrades reuse the database and photo volumes.
python3 scripts/package_backend.py - |
  ssh "${ssh_opts[@]}" "$remote" "tar -xzf - -C '$release'"
scp "${ssh_opts[@]}" .env.production "$remote:$release/.env.production"
ssh "${ssh_opts[@]}" "$remote" "set -eu
  cd '$release'
  chmod 600 .env.production
  if docker compose version >/dev/null 2>&1; then
    set -- docker compose
  else
    set -- docker-compose
  fi
  \"\$@\" --project-name '${ECS_DIR##*/}' --env-file .env.production -f docker-compose.production.yml up --build --wait --wait-timeout 180"
echo "Compose services healthy at $ECS_HOST, release $release. Verify the public HTTPS endpoint separately."
