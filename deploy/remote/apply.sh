#!/usr/bin/env bash
# Runs on the VM: applies one component from the files deploy.sh uploaded next to this script.
set -euo pipefail

# The directory name is the compose project name, and the data volumes are named after it.
readonly PROJECT_DIR="$HOME/tracker"
readonly DEPLOY_DIR="$PROJECT_DIR/deploy"
readonly COMPOSE_FILE="$PROJECT_DIR/docker-compose.yml"
readonly FRONTEND_ROOT=/srv/tracker/frontend
readonly RELEASE_URL=https://github.com/kunansy/ReadingTracker/releases/download
readonly NGINX_DIR=/etc/nginx
# deploy/nginx mirrors the layout of /etc/nginx.
readonly NGINX_SOURCE_DIR="$DEPLOY_DIR/nginx"
# Where the site lived before it moved to conf.d; two files for one server_name conflict.
readonly NGINX_LEGACY_FILES=(sites-enabled/kunansy.ru sites-available/kunansy.ru)
readonly FIREWALL_SOURCE_DIR="$DEPLOY_DIR/firewall"
readonly FIREWALL_RULES=/etc/tracker/firewall.nft
readonly FIREWALL_PREVIOUS_RULES=/run/tracker-firewall.previous.nft
readonly FIREWALL_ROLLBACK_SCRIPT=/usr/local/sbin/tracker-firewall-rollback
readonly FIREWALL_ROLLBACK_UNIT=tracker-firewall-rollback
readonly FIREWALL_ROLLBACK_SECONDS=90
readonly FIREWALL_UNIT=tracker-firewall.service
# New connections a container must still be able to open with the firewall loaded:
# to a neighbour container, to the site by its public address and to the internet.
readonly FIREWALL_PROBE_CONTAINER=tracker-app
readonly FIREWALL_PROBE_TARGETS=(tracker-db:5432 kunansy.ru:443 github.com:443)
readonly KEEP_RELEASES=5
readonly HEALTH_TIMEOUT_SECONDS=120
readonly TRACKER_SERVICES=(tracker-app tracker-matview-refresher)
readonly ALL_SERVICES=(tracker-db tracker-search tracker-backup "${TRACKER_SERVICES[@]}")

die() {
    echo "error: $*" >&2
    exit 1
}

timestamp() {
    date +%Y%m%d-%H%M%S
}

# shellcheck source=deploy/remote/system.sh
. "$DEPLOY_DIR/system.sh"

compose() {
    docker compose --project-directory "$PROJECT_DIR" --file "$COMPOSE_FILE" \
        --env-file "$PROJECT_DIR/.env" --env-file "$DEPLOY_DIR/versions.env" "$@"
}

install_compose() {
    local new="$DEPLOY_DIR/docker-compose.yml"

    docker compose --project-directory "$PROJECT_DIR" --file "$new" \
        --env-file "$PROJECT_DIR/.env" --env-file "$DEPLOY_DIR/versions.env" config --quiet ||
        die "the uploaded docker-compose.yml is not valid"

    if [[ -f $COMPOSE_FILE ]] && ! cmp -s "$new" "$COMPOSE_FILE"; then
        cp -p "$COMPOSE_FILE" "$COMPOSE_FILE.bak-$(timestamp)"
    fi
    cp "$new" "$COMPOSE_FILE"
}

container_state() {
    docker inspect \
        --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$1"
}

# Every service sets container_name equal to its service name.
wait_healthy() {
    local container=$1 state=unknown
    local deadline=$((SECONDS + HEALTH_TIMEOUT_SECONDS))

    while ((SECONDS < deadline)); do
        state=$(container_state "$container")
        case $state in
            healthy | running) return 0 ;;
        esac
        sleep 2
    done

    docker logs --tail 30 "$container" >&2 || true
    die "$container is '$state' after ${HEALTH_TIMEOUT_SECONDS}s"
}

deploy_services() {
    local service

    install_compose
    compose pull --quiet "$@"
    compose up --detach --no-build --no-deps "$@"
    for service in "$@"; do
        wait_healthy "$service"
    done
}

ensure_frontend_root() {
    if [[ ! -w $FRONTEND_ROOT ]]; then
        sudo mkdir -p "$FRONTEND_ROOT"
        sudo chown "$(id -un):$(id -gn)" "$FRONTEND_ROOT"
    fi
    mkdir -p "$FRONTEND_ROOT/releases"
}

download_frontend_release() {
    local version=$1 release=$2
    local archive="frontend-$version.tar.gz"
    local work asset

    work=$(mktemp -d "$FRONTEND_ROOT/download.XXXXXX")
    # shellcheck disable=SC2064
    trap "rm -rf '$work'" EXIT

    curl --fail --silent --show-error --location \
        --output "$work/$archive" "$RELEASE_URL/$version/$archive" ||
        die "no frontend bundle is published for version $version"
    curl --fail --silent --show-error --location \
        --output "$work/$archive.sha256" "$RELEASE_URL/$version/$archive.sha256"
    (cd "$work" && sha256sum --check --quiet "$archive.sha256") ||
        die "checksum mismatch for $archive"

    mkdir "$work/release"
    tar -xzf "$work/$archive" -C "$work/release"
    [[ -f $work/release/index.html ]] || die "$archive has no index.html"
    # nginx answers a brotli client with the .br alone, see include/precompressed.conf.
    while read -r asset; do
        [[ -f $asset.br ]] || die "$archive has no precompressed ${asset##*/}.br"
    done < <(find "$work/release/assets" -type f \( -name '*.js' -o -name '*.css' \))
    chmod -R a+rX "$work/release"

    rm -rf "$release"
    mv "$work/release" "$release"
    rm -rf "$work"
    trap - EXIT
}

prune_frontend_releases() {
    local active=$1 old

    find "$FRONTEND_ROOT/releases" -mindepth 1 -maxdepth 1 -type d -printf '%T@ %f\n' |
        sort -rn |
        awk -v keep="$KEEP_RELEASES" 'NR > keep { print $2 }' |
        while read -r old; do
            [[ $old == "$active" ]] || rm -rf "${FRONTEND_ROOT:?}/releases/${old:?}"
        done
}

deploy_frontend() {
    local version=$FRONTEND_VERSION
    local release="$FRONTEND_ROOT/releases/$version"

    ensure_frontend_root
    if [[ ! -f $release/index.html ]]; then
        download_frontend_release "$version" "$release"
    fi
    touch "$release"

    ln -sfn "releases/$version" "$FRONTEND_ROOT/current.new"
    mv -T "$FRONTEND_ROOT/current.new" "$FRONTEND_ROOT/current"
    prune_frontend_releases "$version"
}

nginx_path_exists() {
    sudo test -e "$1" || sudo test -L "$1"
}

restore_nginx() {
    local backup=$1 path
    shift

    for path in "$@"; do
        sudo rm -f "$NGINX_DIR/$path"
        if nginx_path_exists "$backup/$path"; then
            sudo cp -a "$backup/$path" "$NGINX_DIR/$path"
        fi
    done
    sudo rm -rf "$backup"
}

deploy_nginx() {
    local backup path
    local -a managed touched

    [[ -f $FRONTEND_ROOT/current/index.html ]] ||
        die "no frontend release is active, deploy frontend first"
    require_nginx_version

    mapfile -t managed < <(cd "$NGINX_SOURCE_DIR" && find . -type f -printf '%P\n' | sort)
    [[ ${#managed[@]} -gt 0 ]] || die "no nginx config was uploaded"
    touched=("${managed[@]}" "${NGINX_LEGACY_FILES[@]}")

    backup=$(sudo mktemp -d)
    for path in "${touched[@]}"; do
        if nginx_path_exists "$NGINX_DIR/$path"; then
            sudo mkdir -p "$backup/$(dirname "$path")"
            sudo cp -a "$NGINX_DIR/$path" "$backup/$path"
        fi
    done

    for path in "${NGINX_LEGACY_FILES[@]}"; do
        sudo rm -f "$NGINX_DIR/$path"
    done
    for path in "${managed[@]}"; do
        sudo install -D -m 644 "$NGINX_SOURCE_DIR/$path" "$NGINX_DIR/$path"
    done

    if ! sudo nginx -t; then
        restore_nginx "$backup" "${touched[@]}"
        die "nginx rejected the new config, the previous one is restored"
    fi
    sudo rm -rf "$backup"

    if systemctl is-active --quiet nginx; then
        sudo systemctl reload nginx
    else
        sudo systemctl start nginx
    fi
    # fail2ban resolves the log path glob when it loads; a new site adds a log file.
    if systemctl is-active --quiet fail2ban; then
        sudo systemctl reload fail2ban
    fi
}

firewall_is_loaded() {
    sudo nft list table inet tracker_firewall >/dev/null 2>&1
}

# Loads the rules and arms a timer that takes them back; confirm_firewall disarms it.
deploy_firewall() {
    command -v nft >/dev/null || apt_get install nftables
    sudo nft --check --file "$FIREWALL_SOURCE_DIR/firewall.nft" ||
        die "nft rejected the new firewall rules, nothing is changed"

    if firewall_is_loaded && sudo test -f "$FIREWALL_RULES"; then
        sudo cp "$FIREWALL_RULES" "$FIREWALL_PREVIOUS_RULES"
    else
        sudo rm -f "$FIREWALL_PREVIOUS_RULES"
    fi
    sudo install -D -m 644 "$FIREWALL_SOURCE_DIR/firewall.nft" "$FIREWALL_RULES"
    sudo install -D -m 755 "$FIREWALL_SOURCE_DIR/rollback.sh" "$FIREWALL_ROLLBACK_SCRIPT"
    sudo install -D -m 644 "$FIREWALL_SOURCE_DIR/$FIREWALL_UNIT" "/etc/systemd/system/$FIREWALL_UNIT"
    sudo systemctl daemon-reload

    sudo systemctl stop "$FIREWALL_ROLLBACK_UNIT.timer" 2>/dev/null || true
    sudo systemctl reset-failed "$FIREWALL_ROLLBACK_UNIT.service" 2>/dev/null || true
    sudo systemd-run --quiet --unit="$FIREWALL_ROLLBACK_UNIT" \
        --on-active="$FIREWALL_ROLLBACK_SECONDS" "$FIREWALL_ROLLBACK_SCRIPT"
    sudo nft --file "$FIREWALL_RULES"
    echo "firewall rules are loaded; they roll back in ${FIREWALL_ROLLBACK_SECONDS}s unless confirmed"
}

check_container_network() {
    local target

    if ! docker inspect "$FIREWALL_PROBE_CONTAINER" >/dev/null 2>&1; then
        echo "$FIREWALL_PROBE_CONTAINER is not deployed yet, container traffic is not checked"
        return 0
    fi
    for target in "${FIREWALL_PROBE_TARGETS[@]}"; do
        docker exec "$FIREWALL_PROBE_CONTAINER" python3 -c \
            'import socket, sys; socket.create_connection((sys.argv[1], int(sys.argv[2])), 5)' \
            "${target%:*}" "${target#*:}" 2>/dev/null ||
            die "$FIREWALL_PROBE_CONTAINER cannot reach $target with the new firewall rules; they roll back on their own"
    done
}

confirm_firewall() {
    firewall_is_loaded || die "the firewall rules are not loaded, the rollback has already run"
    check_container_network
    sudo systemctl stop "$FIREWALL_ROLLBACK_UNIT.timer"
    sudo rm -f "$FIREWALL_PREVIOUS_RULES"
    sudo systemctl enable --quiet "$FIREWALL_UNIT"
    sudo systemctl start "$FIREWALL_UNIT"
    if systemctl is-active --quiet fail2ban; then
        sudo systemctl reload fail2ban
    fi
    sudo nft list table inet tracker_firewall
}

deploy_system() {
    configure_system
    upgrade_system
    require_nginx_version
    sudo nginx -t
    if ! systemctl is-active --quiet nginx; then
        sudo systemctl start nginx
    fi
    docker image prune --force >/dev/null
    report_reboot || true
}

running_version() {
    local image

    image=$(docker inspect --format '{{.Config.Image}}' "$1" 2>/dev/null) || {
        echo absent
        return
    }
    echo "${image##*:}"
}

active_frontend_version() {
    local target

    target=$(readlink "$FRONTEND_ROOT/current" 2>/dev/null) || {
        echo absent
        return
    }
    basename "$target"
}

show_status() {
    local format='%-26s %-10s %-10s %s\n'

    # shellcheck disable=SC2059
    {
        printf "$format" COMPONENT PINNED RUNNING STATE
        printf "$format" tracker-app "$TRACKER_VERSION" \
            "$(running_version tracker-app)" "$(container_state tracker-app 2>/dev/null || echo absent)"
        printf "$format" tracker-matview-refresher "$TRACKER_VERSION" \
            "$(running_version tracker-matview-refresher)" \
            "$(container_state tracker-matview-refresher 2>/dev/null || echo absent)"
        printf "$format" tracker-backup "$BACKUP_VERSION" \
            "$(running_version tracker-backup)" "$(container_state tracker-backup 2>/dev/null || echo absent)"
        printf "$format" tracker-search "$SEARCH_VERSION" \
            "$(running_version tracker-search)" "$(container_state tracker-search 2>/dev/null || echo absent)"
        printf "$format" frontend "$FRONTEND_VERSION" "$(active_frontend_version)" -
        printf "$format" nginx ">=$NGINX_MIN_VERSION" \
            "$(installed_nginx_version)" "$(systemctl is-active nginx || true)"
        printf "$format" fail2ban - - "$(systemctl is-active fail2ban || true)"
        printf "$format" firewall - - "$(systemctl is-active "$FIREWALL_UNIT" || true)"
    }
}

[[ $# -eq 1 ]] || die "usage: apply.sh <component>"

# shellcheck source=/dev/null
. "$DEPLOY_DIR/versions.env"

case $1 in
    tracker) deploy_services "${TRACKER_SERVICES[@]}" ;;
    backup) deploy_services tracker-backup ;;
    search) deploy_services tracker-search ;;
    frontend) deploy_frontend ;;
    nginx) deploy_nginx ;;
    system) deploy_system ;;
    firewall)
        deploy_firewall
        exit 0
        ;;
    firewall-confirm) confirm_firewall ;;
    all)
        deploy_frontend
        deploy_services "${ALL_SERVICES[@]}"
        deploy_nginx
        ;;
    status) ;;
    *) die "unknown component '$1'" ;;
esac

show_status
