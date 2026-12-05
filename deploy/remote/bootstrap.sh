#!/usr/bin/env bash
# Runs on a fresh Ubuntu VM: installs docker, nginx and certbot and lays out what apply.sh expects.
# Safe to rerun.
set -euo pipefail

readonly PROJECT_DIR="$HOME/tracker"
readonly DEPLOY_DIR="$PROJECT_DIR/deploy"
readonly FRONTEND_ROOT=/srv/tracker/frontend
readonly DOMAIN=kunansy.ru
readonly DOCKER_NETWORK=tracker-net
readonly KEYRINGS_DIR=/etc/apt/keyrings
# The uid the data directory belongs to on the current VM.
readonly DATA_OWNER=10001:10001

die() {
    echo "error: $*" >&2
    exit 1
}

apt_install() {
    sudo DEBIAN_FRONTEND=noninteractive apt-get install --yes --quiet "$@"
}

add_apt_repository() {
    local name=$1 key_url=$2 repository=$3

    sudo curl --fail --silent --show-error --location --output "$KEYRINGS_DIR/$name.asc" "$key_url"
    sudo chmod a+r "$KEYRINGS_DIR/$name.asc"
    echo "deb [arch=$(dpkg --print-architecture) signed-by=$KEYRINGS_DIR/$name.asc] $repository" |
        sudo tee "/etc/apt/sources.list.d/$name.list" >/dev/null
}

install_packages() {
    local codename

    # shellcheck source=/dev/null
    codename=$(. /etc/os-release && echo "$VERSION_CODENAME")

    sudo apt-get update --quiet
    apt_install ca-certificates curl snapd
    sudo install -m 0755 -d "$KEYRINGS_DIR"

    add_apt_repository docker https://download.docker.com/linux/ubuntu/gpg \
        "https://download.docker.com/linux/ubuntu $codename stable"
    # The site config uses `http2 on`, which the distribution nginx is too old for.
    add_apt_repository nginx https://nginx.org/keys/nginx_signing.key \
        "https://nginx.org/packages/mainline/ubuntu $codename nginx"

    sudo apt-get update --quiet
    apt_install docker-ce docker-ce-cli containerd.io docker-compose-plugin nginx

    sudo snap install --classic certbot
    sudo ln -sf /snap/bin/certbot /usr/local/bin/certbot

    sudo usermod --append --groups docker "$(id -un)"
    sudo systemctl enable --now docker nginx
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
    [[ -f $DEPLOY_DIR/env && -f $DEPLOY_DIR/htpasswd ]] || die "deploy.sh did not upload the secrets"

    install -m 600 "$DEPLOY_DIR/env" "$PROJECT_DIR/.env"
    sudo install -m 644 "$DEPLOY_DIR/htpasswd" /etc/nginx/.htpasswd
    rm "$DEPLOY_DIR/env" "$DEPLOY_DIR/htpasswd"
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

install_packages
create_layout
install_secrets
obtain_certificate "$1"

cat <<EOF
The VM is prepared; deploy.sh now deploys every component.
An empty stand then needs its storage, run on the VM:
  docker exec -it tracker-app python3 /app/tracker/main.py
  docker exec -it tracker-app python3 -m tracker.backup.main --restore
EOF
