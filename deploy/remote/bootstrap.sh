#!/usr/bin/env bash
# Runs on a fresh Ubuntu VM: installs docker, nginx and certbot and lays out what apply.sh expects.
# Safe to rerun.
set -euo pipefail

readonly PROJECT_DIR="$HOME/tracker"
readonly DEPLOY_DIR="$PROJECT_DIR/deploy"
readonly FRONTEND_ROOT=/srv/tracker/frontend
readonly DOMAIN=kunansy.ru
readonly DOCKER_NETWORK=tracker-net
# The uid the data directory belongs to on the current VM.
readonly DATA_OWNER=10001:10001

die() {
    echo "error: $*" >&2
    exit 1
}

# shellcheck source=deploy/remote/system.sh
. "$DEPLOY_DIR/system.sh"

install_packages() {
    apt_get update
    apt_get install ca-certificates curl snapd nftables

    add_apt_repository docker https://download.docker.com/linux/ubuntu/gpg \
        "https://download.docker.com/linux/ubuntu $(os_codename) stable"
    configure_repositories
    configure_ssh
    apt_get install docker-ce docker-ce-cli containerd.io docker-compose-plugin nginx
    require_nginx_version

    sudo snap install --classic certbot
    sudo ln -sf /snap/bin/certbot /usr/local/bin/certbot

    sudo usermod --append --groups docker "$(id -un)"
    sudo systemctl enable --now docker nginx
    configure_docker
    configure_fail2ban
}

create_layout() {
    sudo mkdir -p "$FRONTEND_ROOT"
    sudo chown "$(id -un):$(id -gn)" "$FRONTEND_ROOT"

    mkdir -p "$PROJECT_DIR/data"
    sudo chown "$DATA_OWNER" "$PROJECT_DIR/data"

    if ! sudo docker network inspect "$DOCKER_NETWORK" >/dev/null 2>&1; then
        sudo docker network create "$DOCKER_NETWORK" >/dev/null
    fi
}

install_secrets() {
    [[ -f $DEPLOY_DIR/env && -f $DEPLOY_DIR/env.backup ]] || die "deploy.sh did not upload the env files"

    install -m 600 "$DEPLOY_DIR/env" "$PROJECT_DIR/.env"
    install -m 600 "$DEPLOY_DIR/env.backup" "$PROJECT_DIR/.env.backup"
}

remove_uploaded_secrets() {
    rm -f "$DEPLOY_DIR/env" "$DEPLOY_DIR/env.backup"
}

obtain_certificate() {
    local email=$1

    if sudo test -d "/etc/letsencrypt/live/$DOMAIN"; then
        return
    fi
    sudo certbot certonly --nginx --domain "$DOMAIN" \
        --non-interactive --agree-tos --email "$email" ||
        die "no certificate for $DOMAIN: point its DNS A record to this VM and rerun"
}

[[ $# -eq 1 ]] || die "usage: bootstrap.sh <letsencrypt-email>"

trap remove_uploaded_secrets EXIT

install_packages
create_layout
install_secrets
obtain_certificate "$1"

cat <<EOF
The VM is prepared; deploy.sh now starts OpenBao and creates the database.
After the first deploy an empty stand needs its storage, run on the VM:
  docker exec -it tracker-app python3 /app/tracker/main.py
  docker exec -it tracker-app python3 -m tracker.backup.main --restore
Nobody can log in until a user exists:
  docker exec -it tracker-app python3 -m tracker.auth.cli create <username>
EOF
