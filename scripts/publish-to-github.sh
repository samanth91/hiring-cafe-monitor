#!/usr/bin/env bash
# Create public repo on samanth91 and push (requires: gh auth login)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

REPO_NAME="${1:-hiring-cafe-monitor}"
GITHUB_USER="${GITHUB_USER:-samanth91}"

if ! gh auth status >/dev/null 2>&1; then
  echo "Not logged into GitHub. Run:"
  echo "  gh auth login -h github.com -p ssh -s repo -w"
  exit 1
fi

if gh repo view "${GITHUB_USER}/${REPO_NAME}" >/dev/null 2>&1; then
  echo "Repo already exists: https://github.com/${GITHUB_USER}/${REPO_NAME}"
else
  gh repo create "${REPO_NAME}" \
    --public \
    --source=. \
    --remote=origin \
    --description "Monitor hiring.cafe, ATS-tailor resumes, and apply via REST API"
fi

git remote remove origin 2>/dev/null || true
git remote add origin "git@github.com:${GITHUB_USER}/${REPO_NAME}.git"
git push -u origin main

echo ""
echo "Published: https://github.com/${GITHUB_USER}/${REPO_NAME}"