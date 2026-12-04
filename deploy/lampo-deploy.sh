#!/usr/bin/env bash
# Lampo: update production from GitHub.
#
#   sudo lampo-deploy            # latest main
#   sudo lampo-deploy <ref>      # a specific branch, tag or commit
#
# Steps: fetch (as the lampo user, with the deploy key) -> pip -> tests -> frontend
# build -> file swap -> service restart -> health check.
# If fetching, tests or the build fail, production is left untouched.
# Install: deploy/setup-deploy.sh
#
# Settings: /etc/lampo/deploy.env (root:root, 644), at least the repository:
#   LAMPO_REPO=https://github.com/<user>/<repo>.git
# Optional (defaults below): LAMPO_SRC, LAMPO_BACKEND, LAMPO_FRONTEND, LAMPO_VITE_BASE, LAMPO_HEALTH
set -euo pipefail

CONF=/etc/lampo/deploy.env
if [[ -f $CONF ]]; then
  # shellcheck source=/dev/null
  source "$CONF"
fi
REPO="${LAMPO_REPO:?Set LAMPO_REPO in $CONF (e.g. LAMPO_REPO=https://github.com/user/repo.git)}"
SRC="${LAMPO_SRC:-/var/lib/lampo/src}"
BACKEND="${LAMPO_BACKEND:-/var/www/lampo-backend}"
FRONTEND="${LAMPO_FRONTEND:-/var/www/lampo-frontend}"
VITE_BASE="${LAMPO_VITE_BASE:-/lampo/}"
HEALTH="${LAMPO_HEALTH:-http://127.0.0.1:8000/api/health}"

REF="${1:-main}"
if [[ ! "$REF" =~ ^[A-Za-z0-9._/-]{1,100}$ ]]; then
  echo "Invalid ref: $REF" >&2; exit 2
fi
[[ $EUID -eq 0 ]] || { echo "Run with sudo: sudo lampo-deploy" >&2; exit 2; }

exec 9>/run/lampo-deploy.lock
flock -n 9 || { echo "Another deploy is already running." >&2; exit 1; }

as_lampo() { sudo -u lampo -H env GIT_SSH_COMMAND="ssh -i /var/lib/lampo/.ssh/github_deploy -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes" "$@"; }
step() { printf '\n==> %s\n' "$*"; }

step "Fetching code ($REF)"
if [[ ! -d $SRC/.git ]]; then
  as_lampo git clone --quiet "$REPO" "$SRC"
fi
# Switching repositories only needs a change of LAMPO_REPO
as_lampo git -C "$SRC" remote set-url origin "$REPO"
as_lampo git -C "$SRC" fetch --quiet --prune --tags origin
if as_lampo git -C "$SRC" rev-parse --verify --quiet "origin/$REF" >/dev/null; then
  TARGET="origin/$REF"
else
  TARGET="$REF"
fi
as_lampo git -C "$SRC" checkout --quiet --detach "$TARGET"
as_lampo git -C "$SRC" reset --quiet --hard "$TARGET"
as_lampo git -C "$SRC" clean --quiet -fdx -e frontend/node_modules
COMMIT=$(as_lampo git -C "$SRC" log -1 --format='%h %s')
echo "    $COMMIT"

step "Python dependencies"
as_lampo "$BACKEND/venv/bin/pip" install --quiet --disable-pip-version-check -r "$SRC/backend/requirements.txt"

step "Tests"
as_lampo bash -c "cd '$SRC/backend' && '$BACKEND/venv/bin/python' -m pytest -q -p no:cacheprovider" | tail -n 3

step "Frontend build (VITE_BASE=$VITE_BASE)"
as_lampo bash -c "cd '$SRC/frontend' && npm ci --no-audit --no-fund --loglevel=error && VITE_BASE='$VITE_BASE' npm run build --silent" | tail -n 5
[[ -f $SRC/frontend/dist/index.html ]] || { echo "The build did not produce index.html" >&2; exit 1; }

step "Swapping files"
rsync -a --delete --exclude venv/ --exclude __pycache__/ --exclude .pytest_cache/ "$SRC/backend/" "$BACKEND/"
chown -R lampo:lampo "$BACKEND"
rsync -a --delete "$SRC/frontend/dist/" "$FRONTEND/"
chown -R root:root "$FRONTEND" && chmod -R a+rX "$FRONTEND"

step "Restarting the service"
systemctl restart lampo
for _ in $(seq 1 45); do
  if curl -fs "$HEALTH" >/dev/null; then break; fi
  sleep 2
done
if ! curl -fs "$HEALTH" >/dev/null; then
  echo "The service is not responding. End of the log:" >&2
  journalctl -u lampo --no-pager -n 30 >&2
  exit 1
fi

# System configuration is not updated automatically; report if the repository has a different version
step "Comparing configuration files"
changed=0
check() {  # check <repo-file> <installed>
  if [[ -f $2 ]] && ! cmp -s "$SRC/deploy/$1" "$2"; then
    echo "    NOTE: deploy/$1 differs from $2"; changed=1
  fi
}
check lampo.service /etc/systemd/system/lampo.service
check lampo-www.override.conf /etc/systemd/system/lampo.service.d/override.conf
check nginx-lampo.conf /etc/nginx/snippets/lampo.conf
check nginx-lampo-proxy.conf /etc/nginx/snippets/lampo-proxy.conf
check nginx-lampo-ratelimit.conf /etc/nginx/conf.d/lampo-ratelimit.conf
check lampo-deploy.sh /usr/local/bin/lampo-deploy
[[ $changed -eq 0 ]] && echo "    ok, the installed configuration matches the repository"

step "Done: $COMMIT"
curl -s "$HEALTH"; echo
