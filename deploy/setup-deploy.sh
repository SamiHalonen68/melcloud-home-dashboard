#!/usr/bin/env bash
# One-time setup of the lampo-deploy command (run with sudo on the server):
#   sudo bash setup-deploy.sh <admin-user> <repository-url>
#   e.g. sudo bash setup-deploy.sh admin https://github.com/user/melcloud-home-dashboard.git
#
# Fetch a public repository over HTTPS (no deploy key needed);
# a private one over SSH with the deploy key created below.
#
# - writes the repository URL to /etc/lampo/deploy.env (if it doesn't exist yet)
# - installs git, rsync, nodejs and npm
# - creates a deploy key for the lampo user (/var/lib/lampo/.ssh/github_deploy)
#   and pins GitHub's official SSH host keys
# - installs /usr/local/bin/lampo-deploy
# - allows the admin user to run only `sudo lampo-deploy` without a password
set -euo pipefail
ADMIN="${1:?Give the admin user name, e.g. sudo bash setup-deploy.sh admin <repository-url>}"
REPO="${2:-}"
HERE="$(cd "$(dirname "$0")" && pwd)"
[[ $EUID -eq 0 ]] || { echo "Run with sudo" >&2; exit 2; }
id "$ADMIN" >/dev/null

install -d -o root -g lampo -m 750 /etc/lampo
if [[ ! -f /etc/lampo/deploy.env ]]; then
  [[ -n $REPO ]] || { echo "Give the repository URL as the second argument (or create /etc/lampo/deploy.env yourself)" >&2; exit 2; }
  printf 'LAMPO_REPO=%q\n' "$REPO" > /etc/lampo/deploy.env
  chmod 644 /etc/lampo/deploy.env
elif [[ -n $REPO ]]; then
  echo "/etc/lampo/deploy.env already exists; the repository URL was not changed (edit the file if needed)"
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq git rsync nodejs npm curl >/dev/null
echo "node $(node --version), npm $(npm --version)"

install -d -o lampo -g lampo -m 700 /var/lib/lampo/.ssh
if [[ ! -f /var/lib/lampo/.ssh/github_deploy ]]; then
  sudo -u lampo ssh-keygen -q -t ed25519 -N "" -C "lampo-deploy@$(hostname)" -f /var/lib/lampo/.ssh/github_deploy
fi
# GitHub's official host keys (https://api.github.com/meta)
cat > /var/lib/lampo/.ssh/known_hosts <<'KEYS'
github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl
github.com ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYAAAAIbmlzdHAyNTYAAABBBEmKSENjQEezOmxkZMy7opKgwFB9nkt5YRrYMjNuG5N87uRgg6CLrbo5wAdT/y6v0mKV0U2w0WZ2YB/++Tpockg=
github.com ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABgQCj7ndNxQowgcQnjshcLrqPEiiphnt+VTTvDP6mHBL9j1aNUkY4Ue1gvwnGLVlOhGeYrnZaMgRK6+PKCUXaDbC7qtbW8gIkhL7aGCsOr/C56SJMy/BCZfxd1nWzAOxSDPgVsmerOBYfNqltV9/hWCqBywINIR+5dIg6JTJ72pcEpEjcYgXkE2YEFXV1JHnsKgbLWNlhScqb2UmyRkQyytRLtL+38TGxkxCflmO+5Z8CSSNY7GidjMIZ7Q4zMjA2n1nGrlTDkzwDCsw+wqFPGQA179cnfGWOWRVruj16z6XyvxvjJwbz0wQZ75XK5tKSb7FNyeIEs4TT4jk+S4dhPeAUC5y+bDYirYgM4GC7uEnztnZyaVWQ7B381AK4Qdrwt51ZqExKbQpTUNn+EjqoTwvqNj4kqx5QUCI0ThS/YkOxJCXmPUWZbhjpCg56i+2aB6CmK2JGhn57K5mj0MNdBXA4/WnwH6XoPWJzK5Nyu2zB3nAZp+S5hpQs+p1vN1/wsjk=
KEYS
chown lampo:lampo /var/lib/lampo/.ssh/known_hosts && chmod 644 /var/lib/lampo/.ssh/known_hosts

install -o root -g root -m 755 "$HERE/lampo-deploy.sh" /usr/local/bin/lampo-deploy

echo "$ADMIN ALL=(root) NOPASSWD: /usr/local/bin/lampo-deploy, /usr/local/bin/lampo-deploy *" > /etc/sudoers.d/lampo-deploy
chmod 440 /etc/sudoers.d/lampo-deploy
visudo -cf /etc/sudoers.d/lampo-deploy >/dev/null

# Keep the public key for adding to GitHub (the admin cannot read lampo's home)
install -o "$ADMIN" -m 644 /var/lib/lampo/.ssh/github_deploy.pub /tmp/lampo-deploy-key.pub
echo
echo "Done. For a private repository, add this public key to it as a read-only deploy key:"
cat /var/lib/lampo/.ssh/github_deploy.pub
