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
# In /run: a reboot returns to the confirmed rules in FIREWALL_RULES.
readonly FIREWALL_UNCONFIRMED_RULES=/run/tracker-firewall.unconfirmed.nft
readonly FIREWALL_ROLLBACK_SCRIPT=/usr/local/sbin/tracker-firewall-rollback
readonly FIREWALL_ROLLBACK_UNIT=tracker-firewall-rollback
readonly FIREWALL_ROLLBACK_SECONDS=90
readonly FIREWALL_UNIT=tracker-firewall.service
readonly DISTRIBUTION_FIREWALL_UNIT=nftables.service
readonly SITE_DOMAIN=kunansy.ru
# The address the upstream in deploy/nginx/nginx.conf points to.
readonly NGINX_UPSTREAM=127.0.0.1:8001
readonly PROBE_TIMEOUT_SECONDS=5
# A path of the API that only a session opens: 401 proves the backend guards itself.
readonly GUARDED_API_PATH=/api/v1/auth/me
readonly SECRETS_CONTAINER=${SECRETS_CONTAINER:-tracker-secrets}
readonly SECRETS_KEY_SHARES=3
readonly SECRETS_KEY_THRESHOLD=2
# A tmpfs: the AppRole credentials of the services never reach the disk.
readonly SECRETS_CREDENTIALS_ROOT=${SECRETS_CREDENTIALS_ROOT:-/run/tracker-secrets}
# The docker network OpenBao serves; an AppRole logs in from its subnet alone.
readonly SECRETS_NETWORK=tracker-secrets-net
# What `apply.sh system` exits with when its work is done and OpenBao is left sealed.
readonly STAND_SEALED_STATUS=3
# The AppRole of deploy/openbao/policies and the service whose image names its user.
readonly TRACKER_ROLE=tracker
readonly TRACKER_ROLE_SERVICE=tracker-app
readonly SECRETS_DEPLOYER_ROLE=deployer
# Must equal DEPLOYER_TOKEN_MAX_TTL in deploy/openbao/configure.sh; the token reports no absolute end.
readonly DEPLOY_TOKEN_LIFETIME_SECONDS=$((365 * 24 * 3600))
readonly DEPLOY_TOKEN_WARNING_SECONDS=$((30 * 24 * 3600))
# The basic auth file of the time nginx guarded the site.
readonly NGINX_LEGACY_AUTH_FILE=/etc/nginx/.htpasswd
# New connections a container must still be able to open with the firewall loaded:
# to a neighbour container, to the site by its public address and to the internet.
readonly FIREWALL_PROBE_CONTAINER=tracker-app
readonly FIREWALL_PROBE_TARGETS=(tracker-db:5432 kunansy.ru:443 github.com:443)
readonly SSH_PORT=22
# ubuntu, whose sudo asks for no password: an escaped process with this id is root.
readonly ADMINISTRATOR_UID=1000
readonly KEEP_RELEASES=5
readonly HEALTH_TIMEOUT_SECONDS=120
# How long a container without a healthcheck must keep running without a restart.
readonly STABLE_SECONDS=${STABLE_SECONDS:-15}
readonly TRACKER_SERVICES=(tracker-app)
readonly BACKING_SERVICES=(tracker-db tracker-search tracker-backup)
# Without tracker-secrets: it is healthy only when unsealed, which takes an operator.
readonly ALL_SERVICES=("${BACKING_SERVICES[@]}" "${TRACKER_SERVICES[@]}")

die() {
    echo "error: $*" >&2
    exit 1
}

timestamp() {
    date +%Y%m%d-%H%M%S
}

# shellcheck source=deploy/remote/system.sh
. "$(dirname "${BASH_SOURCE[0]}")/system.sh"
# shellcheck source=deploy/remote/database.sh
. "$(dirname "${BASH_SOURCE[0]}")/database.sh"

compose() {
    docker compose --project-directory "$PROJECT_DIR" --file "$COMPOSE_FILE" \
        --env-file "$PROJECT_DIR/.env" --env-file "$DEPLOY_DIR/versions.env" "$@"
}

install_compose() {
    local new="$DEPLOY_DIR/docker-compose.yml"

    [[ -f $PROJECT_DIR/.env.backup ]] ||
        die "$PROJECT_DIR/.env.backup is missing: tracker-backup reads DB_PASSWORD and DRIVE_CREDS from it, see env.backup.template"

    docker compose --project-directory "$PROJECT_DIR" --file "$new" \
        --env-file "$PROJECT_DIR/.env" --env-file "$DEPLOY_DIR/versions.env" config --quiet ||
        die "the uploaded docker-compose.yml is not valid"

    if [[ -f $COMPOSE_FILE ]] && ! cmp -s "$new" "$COMPOSE_FILE"; then
        cp -p "$COMPOSE_FILE" "$COMPOSE_FILE.bak"
    fi
    cp "$new" "$COMPOSE_FILE"
}

container_state() {
    docker inspect \
        --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$1"
}

container_status() {
    docker inspect --format '{{.State.Status}}' "$1"
}

# Returns 1 when docker knows no such container and 2 when it cannot tell.
container_exists() {
    local problem

    problem=$(docker container inspect --format '{{.Id}}' "$1" 2>&1 >/dev/null) && return 0
    [[ $problem == *"No such container"* ]] && return 1
    echo "$problem" >&2
    return 2
}

container_start() {
    docker inspect --format '{{.RestartCount}} {{.State.StartedAt}}' "$1"
}

# restart: always shows a crash-looping container as running between its restarts.
# The health is left out: a sealed OpenBao runs and is unhealthy.
running_stably() {
    local container=$1 before after

    before=$(container_start "$container" 2>/dev/null) || return 1
    sleep "$STABLE_SECONDS"
    after=$(container_start "$container" 2>/dev/null) || return 1
    [[ $(container_status "$container" 2>/dev/null) == running && $after == "$before" ]]
}

# Every service sets container_name equal to its service name.
wait_healthy() {
    local container=$1 state=unknown
    local deadline=$((SECONDS + HEALTH_TIMEOUT_SECONDS))

    while ((SECONDS < deadline)); do
        # After a reboot the docker daemon may not answer yet.
        state=$(container_state "$container" 2>/dev/null) || state=absent
        case $state in
            healthy) return 0 ;;
            running) running_stably "$container" && return 0 ;;
        esac
        sleep 2
    done

    docker logs --tail 30 "$container" >&2 || true
    die "$container is '$state' after ${HEALTH_TIMEOUT_SECONDS}s"
}

wait_all_healthy() {
    local service

    for service in "$@"; do
        wait_healthy "$service"
    done
}

# Prints absent, uninitialized, sealed or unsealed, and error when docker or OpenBao does not answer.
secrets_state() {
    local status=0 report

    container_exists "$SECRETS_CONTAINER" || status=$?
    case $status in
        0) ;;
        1)
            echo absent
            return
            ;;
        *)
            echo error
            return
            ;;
    esac
    report=$(docker exec "$SECRETS_CONTAINER" bao status -format=json) || status=$?
    case $status in
        0) echo unsealed ;;
        # `bao status` exits with 2 for a sealed server, initialized or not.
        2)
            if grep -q '"initialized": *true' <<<"$report"; then
                echo sealed
            else
                echo uninitialized
            fi
            ;;
        *) echo error ;;
    esac
}

require_unsealed_secrets() {
    local state

    state=$(secrets_state)
    [[ $state == unsealed ]] ||
        die "OpenBao is $state and serves no secrets; see \"Secrets\" in README.md"
}

secrets_token=

# The token arrives on stdin, so it is in no command line and in no file.
read_secrets_token() {
    IFS= read -r secrets_token || true
    [[ -n $secrets_token ]] || die "${1:-no OpenBao token on stdin}"
}

# --env BAO_TOKEN without a value hands over the variable, which only this docker exec gets.
with_secrets_token() {
    BAO_TOKEN=$secrets_token docker exec --env BAO_TOKEN "$SECRETS_CONTAINER" "$@"
}

bao() {
    with_secrets_token bao "$@"
}

# One accessor a line, nothing when the role has none.
secret_id_accessors() {
    local role=$1 status=0 listing problem errors

    problem=$(mktemp)
    listing=$(bao list -format=json "auth/approle/role/$role/secret-id" 2>"$problem") || status=$?
    errors=$(<"$problem")
    rm -f "$problem"
    # `bao list` exits with 2 for an empty list and for a request OpenBao refuses;
    # only the refusal writes to stderr.
    case $status:$errors in
        0:*) tr -d '[]" \n' <<<"$listing" | tr ',' '\n' | awk 'NF' ;;
        2:) ;;
        *) die "cannot list the secret ids of the AppRole $role: $errors" ;;
    esac
}

service_image() {
    compose config --images "$1" || die "docker-compose.yml names no image for $1"
}

# The user a credential file must belong to: the one the image of the service runs as.
service_owner() {
    local image

    image=$(service_image "$1")
    # shellcheck disable=SC2016
    docker run --rm --entrypoint sh "$image" -c 'echo "$(id -u):$(id -g)"'
}

install_credential() {
    local directory=$1 name=$2 owner=$3 value=$4

    # A new file moved over the old one: a starting process never reads half of it.
    sudo install -m 0400 -o "${owner%:*}" -g "${owner#*:}" /dev/stdin "$directory/$name.new" <<<"$value"
    sudo mv "$directory/$name.new" "$directory/$name"
}

# The token of the deploy has a last day that no renewal moves.
warn_about_deploy_token_end() {
    local created left

    created=$(bao token lookup -field=creation_time) && [[ $created =~ ^[0-9]+$ ]] ||
        die "cannot read when the OpenBao token of the deploy was issued"
    left=$((created + DEPLOY_TOKEN_LIFETIME_SECONDS - $(date +%s)))
    if ((left < DEPLOY_TOKEN_WARNING_SECONDS)); then
        echo "warning: the OpenBao token of the deploy ends in $((left / 86400)) days; run: make secrets-deploy-token" >&2
    fi
}

# Hands the role a new secret id next to the ones it already has.
issue_credentials() {
    local role=$1 service=$2
    local directory="$SECRETS_CREDENTIALS_ROOT/$role"
    local owner role_id secret_id

    # A periodic token lives as long as it keeps being renewed.
    bao token renew >/dev/null ||
        die "cannot renew the OpenBao token of the deploy; see \"Secrets\" in README.md"
    warn_about_deploy_token_end
    role_id=$(bao read -field=role_id "auth/approle/role/$role/role-id") ||
        die "cannot read the role id of the AppRole $role; if the role does not exist, run: make secrets-configure"
    secret_id=$(bao write -force -field=secret_id "auth/approle/role/$role/secret-id") ||
        die "cannot issue a secret id of the AppRole $role"

    owner=$(service_owner "$service")
    sudo install -d -m 0500 -o "${owner%:*}" -g "${owner#*:}" "$directory"
    install_credential "$directory" role_id "$owner" "$role_id"
    install_credential "$directory" secret_id "$owner" "$secret_id"
}

# revoke_secret_ids <role> <accessors, one a line>
revoke_secret_ids() {
    local role=$1 accessor

    while IFS= read -r accessor; do
        [[ -n $accessor ]] || continue
        bao write "auth/approle/role/$role/secret-id-accessor/destroy" \
            secret_id_accessor="$accessor" >/dev/null
    done <<<"$2"
}

# Reads the secrets with the credentials the container was given.
# An image from before OpenBao has no tracker.secret_store and takes its secrets from .env:
# without that import it would pass.
check_secrets_login() {
    docker exec "$1" python3 -c 'import tracker.secret_store; from tracker.common import settings' ||
        die "$1 cannot read its secrets from OpenBao, or its image is older than OpenBao; the earlier secret ids are kept"
}

check_all_secrets_logins() {
    local service

    for service in "${TRACKER_SERVICES[@]}"; do
        check_secrets_login "$service"
    done
}

has_credentials() {
    sudo test -s "$SECRETS_CREDENTIALS_ROOT/$1/secret_id"
}

# docker-compose.yml leaves the settings of the server to gunicorn.conf.py. An image from before
# that starts the default worker on the loopback of the container and serves nothing.
require_server_settings() {
    local image

    image=$(service_image "$TRACKER_ROLE_SERVICE")
    docker run --rm --entrypoint grep "$image" -q '^worker_class' /app/gunicorn.conf.py ||
        die "$image is older than the server settings in gunicorn.conf.py: deploy it from its own tag, 'git switch --detach <version>' and 'make deploy-tracker'"
}

# verify_and_revoke_tracker <accessors, one a line>
# The earlier secret ids go only after every container has read its secrets with the new one.
verify_and_revoke_tracker() {
    wait_all_healthy "${TRACKER_SERVICES[@]}"
    check_all_secrets_logins
    revoke_secret_ids "$TRACKER_ROLE" "$1"
}

# The containers come up with a secret id of their own; every earlier one stops working.
deploy_tracker() {
    local replaced

    lock_database
    require_no_database_upgrade
    require_unsealed_secrets
    install_compose
    compose pull --quiet "${TRACKER_SERVICES[@]}"
    require_server_settings
    replaced=$(secret_id_accessors "$TRACKER_ROLE")
    issue_credentials "$TRACKER_ROLE" "$TRACKER_ROLE_SERVICE"
    # Recreated even when nothing else changed: the containers must start with the new secret id.
    compose up --detach --no-build --no-deps --force-recreate "${TRACKER_SERVICES[@]}"
    verify_and_revoke_tracker "$replaced"
}

deploy_secrets() {
    local config_hash

    install_compose
    compose pull --quiet "$SECRETS_CONTAINER"
    config_hash=$(sha256sum "$DEPLOY_DIR/openbao/config.hcl") ||
        die "cannot read the config of OpenBao, $DEPLOY_DIR/openbao/config.hcl"
    # A label of the container: OpenBao reads config.hcl only when it starts,
    # so compose recreates the container for a changed one, and it comes up sealed.
    OPENBAO_CONFIG_HASH=${config_hash%% *} \
        compose up --detach --no-build --no-deps "$SECRETS_CONTAINER"
    running_stably "$SECRETS_CONTAINER" || {
        docker logs --tail 30 "$SECRETS_CONTAINER" >&2 || true
        die "$SECRETS_CONTAINER does not keep running"
    }
    case $(secrets_state) in
        uninitialized) echo "OpenBao is not initialized; run: make secrets-init" ;;
        sealed) echo "OpenBao is sealed; run: make secrets-unseal" ;;
        unsealed) ;;
        *) die "$SECRETS_CONTAINER does not answer" ;;
    esac
}

# Prints the unseal keys and the root token once, to the terminal of the operator.
init_secrets() {
    local state

    state=$(secrets_state)
    [[ $state == uninitialized ]] || die "OpenBao is $state, not uninitialized"
    docker exec --interactive --tty "$SECRETS_CONTAINER" bao operator init \
        -key-shares="$SECRETS_KEY_SHARES" -key-threshold="$SECRETS_KEY_THRESHOLD"
}

# Asks for one key share on the terminal; deploy.sh repeats it until the seal opens.
unseal_secrets_share() {
    docker exec --interactive --tty "$SECRETS_CONTAINER" bao operator unseal
}

# volume_state <volume>: prints present or absent.
volume_state() {
    local problem

    if problem=$(docker volume inspect --format '{{.Name}}' "$1" 2>&1 >/dev/null); then
        echo present
    elif [[ $problem == *"no such volume"* ]]; then
        echo absent
    else
        die "cannot tell whether the volume $1 exists: $problem"
    fi
}

# Prints present or absent: a database that exists keeps the password it was created with.
# A server with another volume counts too: before an upgrade the pinned volume does not exist yet.
database_state() {
    local status=0

    container_exists tracker-db || status=$?
    case $status in
        0) echo present ;;
        1) volume_state "$POSTGRES_VOLUME" ;;
        *) die "cannot tell whether tracker-db exists" ;;
    esac
}

# The password is on stdin; Postgres reads it only while it creates the data directory.
init_database() {
    local password volume=$POSTGRES_VOLUME state

    state=$(database_state)
    [[ $state == absent ]] ||
        die "tracker-db or the volume $volume exists: its database keeps the password it was created with"
    IFS= read -r password || true
    [[ -n $password ]] || die "no database password on stdin"

    install_compose
    docker volume create "$volume" >/dev/null || die "the volume $volume is not created"
    # In a subshell: a failure must not leave the password in a container, nor a volume that blocks a rerun.
    # && and not a new line: set -e is off in a subshell on the left of ||.
    (
        POSTGRES_INIT_PASSWORD=$password compose up --detach --no-build --no-deps tracker-db &&
            wait_healthy tracker-db
    ) || {
        compose rm --stop --force tracker-db >/dev/null 2>&1 || true
        docker volume rm "$volume" >/dev/null 2>&1 || true
        die "the database was not created"
    }
    # The first container carries the password in its environment.
    compose up --detach --no-build --no-deps --force-recreate tracker-db
    wait_healthy tracker-db
}

# install_openbao <directory>: fills it from <directory>.new and drops what that one lacks.
# The container of OpenBao mounts the directory itself, so it is never replaced or emptied:
# every file is moved into place whole.
install_openbao() {
    local target=$1 source=$1.new path

    [[ -d $source ]] || die "deploy.sh did not upload $source"
    mkdir -p "$target"
    while IFS= read -r -d '' path; do
        path=${path#"$source"/}
        mkdir -p "$(dirname "$target/$path")"
        [[ ! -d $target/$path ]] || rm -rf "${target:?}/$path"
        cp -p "$source/$path" "$target/$path.new"
        mv "$target/$path.new" "$target/$path"
    done < <(find "$source" -type f -print0)
    while IFS= read -r -d '' path; do
        [[ -e $source/${path#"$target"/} ]] && continue
        if [[ -d $path ]]; then
            rmdir "$path"
        else
            rm -f "$path"
        fi
    done < <(find "$target" -mindepth 1 -depth -print0)
    rm -rf "$source"
}

configure_secrets() {
    local service_cidr

    require_unsealed_secrets
    read_secrets_token
    service_cidr=$(docker network inspect --format '{{range .IPAM.Config}}{{.Subnet}}{{end}}' "$SECRETS_NETWORK") &&
        [[ -n $service_cidr ]] || die "cannot read the subnet of the docker network $SECRETS_NETWORK"
    with_secrets_token env SERVICE_CIDR="$service_cidr" sh /openbao/setup/configure.sh
}

issue_deploy_token() {
    require_unsealed_secrets
    read_secrets_token
    bao token create -role="$SECRETS_DEPLOYER_ROLE" -field=token
}

# False for a tracker deployed before it took its secrets from OpenBao, and for none at all.
tracker_uses_secrets() {
    local status=0 mounts

    container_exists "$TRACKER_ROLE_SERVICE" || status=$?
    case $status in
        0) ;;
        1) return 1 ;;
        *) die "cannot tell whether $TRACKER_ROLE_SERVICE is deployed" ;;
    esac
    mounts=$(docker inspect --format '{{range .Mounts}}{{println .Source}}{{end}}' "$TRACKER_ROLE_SERVICE") ||
        die "cannot read the mounts of $TRACKER_ROLE_SERVICE"
    grep -qx "$SECRETS_CREDENTIALS_ROOT/$TRACKER_ROLE" <<<"$mounts"
}

# After an unseal: a reboot has dropped the credentials, and a tracker without them restarts in a loop.
restore_tracker() {
    local replaced=

    require_unsealed_secrets
    tracker_uses_secrets || {
        echo "no deployed tracker reads its secrets from OpenBao, nothing to restore"
        return 0
    }
    if ! has_credentials "$TRACKER_ROLE"; then
        read_secrets_token "the credentials of the tracker are gone and need the token of the deploy: set BAO_DEPLOY_TOKEN or run 'make secrets-deploy-token', then 'make secrets-unseal' again"
        replaced=$(secret_id_accessors "$TRACKER_ROLE")
        issue_credentials "$TRACKER_ROLE" "$TRACKER_ROLE_SERVICE"
    fi
    compose restart "${TRACKER_SERVICES[@]}"
    verify_and_revoke_tracker "$replaced"
}

upstream_status() {
    curl --silent --max-time "$PROBE_TIMEOUT_SECONDS" --output /dev/null --write-out '%{http_code}' \
        "http://$NGINX_UPSTREAM$1" || true
}

deploy_services() {
    install_compose
    compose pull --quiet "$@"
    compose up --detach --no-build --no-deps "$@"
    wait_all_healthy "$@"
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
        --output "$work/$archive.sha256" "$RELEASE_URL/$version/$archive.sha256" ||
        die "no checksum is published for $archive"
    (cd "$work" && sha256sum --check --quiet "$archive.sha256") ||
        die "checksum mismatch for $archive"

    mkdir "$work/release"
    tar -xzf "$work/$archive" -C "$work/release"
    [[ -f $work/release/index.html ]] || die "$archive has no index.html"
    [[ -d $work/release/assets ]] || die "$archive has no assets directory"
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

# Called in a condition, where set -e does not apply.
replace_nginx_files() {
    local path

    for path in "${NGINX_LEGACY_FILES[@]}"; do
        sudo rm -f "$NGINX_DIR/$path" || return 1
    done
    for path in "$@"; do
        sudo install -D -m 644 "$NGINX_SOURCE_DIR/$path" "$NGINX_DIR/$path" || return 1
    done
}

deploy_nginx() {
    local backup path
    local -a managed touched

    [[ -f $FRONTEND_ROOT/current/index.html ]] ||
        die "no frontend release is active, deploy frontend first"
    # This config has no basic auth: in front of a tracker without its own it would publish the API.
    [[ $(upstream_status "$GUARDED_API_PATH") == 401 ]] ||
        die "tracker-app does not answer 401 for $GUARDED_API_PATH, deploy a tracker with authentication first"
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

    if ! replace_nginx_files "${managed[@]}" || ! sudo nginx -t; then
        restore_nginx "$backup" "${touched[@]}"
        die "the new nginx config is not installed, the previous one is restored"
    fi
    sudo rm -rf "$backup"

    if systemctl is-active --quiet nginx; then
        sudo systemctl reload nginx
    else
        sudo systemctl start nginx
    fi
    sudo rm -f "$NGINX_LEGACY_AUTH_FILE"
    # fail2ban resolves the log path glob when it loads; a new site adds a log file.
    if systemctl is-active --quiet fail2ban; then
        sudo systemctl reload fail2ban
    fi
}

firewall_is_loaded() {
    sudo nft list table inet tracker_firewall >/dev/null 2>&1
}

# The distribution unit runs `flush ruleset`, which wipes the tables of Docker and fail2ban.
distribution_firewall_is_enabled() {
    systemctl is-enabled --quiet "$DISTRIBUTION_FIREWALL_UNIT" 2>/dev/null
}

# The knock arrives on stdin and is named in no message: whoever knows it reaches ssh.
read_knock_ports() {
    local line port seen=' '

    line=$(cat)
    [[ $line =~ ^[1-9][0-9]{4}(\ [1-9][0-9]{4}){3}$ ]] || return 1
    for port in $line; do
        ((port <= 65535)) && [[ $seen != *" $port "* ]] || return 1
        seen+="$port "
    done
    read -ra knock_ports <<<"$line"
}

# firewall.nft with the ports it leaves out, never written anywhere but to the files nft loads.
render_firewall() {
    local step

    for step in 1 2 3 4; do
        printf 'define KNOCK_%s = %s\n' "$step" "${knock_ports[step - 1]}"
    done
    cat "$FIREWALL_SOURCE_DIR/firewall.nft"
}

# nft quotes the line it does not accept, ports included.
nft_without_ports() {
    sudo nft "$@" 2>&1 | sed -E 's/[0-9]{5}/<port>/g' >&2
}

# Loads the rules and arms a timer that takes them back; confirm_firewall disarms it.
deploy_firewall() {
    local rules
    local -a knock_ports=()

    read_knock_ports ||
        die "the knock on stdin is not four different ports from 10000 to 65535 separated by single spaces"
    rules=$(render_firewall) || die "cannot read the firewall rules, nothing is changed"
    command -v nft >/dev/null || apt_get install nftables
    # Without --now: stopping the unit flushes the ruleset too.
    ! distribution_firewall_is_enabled ||
        die "$DISTRIBUTION_FIREWALL_UNIT is enabled and would flush every table; run: sudo systemctl disable $DISTRIBUTION_FIREWALL_UNIT"
    nft_without_ports --check --file - <<<"$rules" ||
        die "nft rejected the new firewall rules, nothing is changed"

    sudo install -D -m 755 "$FIREWALL_SOURCE_DIR/rollback.sh" "$FIREWALL_ROLLBACK_SCRIPT"
    sudo install -D -m 644 "$FIREWALL_SOURCE_DIR/$FIREWALL_UNIT" "/etc/systemd/system/$FIREWALL_UNIT"
    sudo systemctl daemon-reload

    sudo systemctl stop "$FIREWALL_ROLLBACK_UNIT.timer" 2>/dev/null || true
    sudo systemctl reset-failed "$FIREWALL_ROLLBACK_UNIT.service" 2>/dev/null || true
    sudo systemd-run --quiet --unit="$FIREWALL_ROLLBACK_UNIT" \
        --on-active="$FIREWALL_ROLLBACK_SECONDS" "$FIREWALL_ROLLBACK_SCRIPT"
    # The rollback returns to what is loaded now. An operator who lost the ports has deleted the
    # table, and its rules would lock ssh again.
    firewall_is_loaded || sudo rm -f "$FIREWALL_RULES"
    # install of uutils, in Ubuntu 26.04, does not write /dev/stdin over a file that exists.
    sudo rm -f "$FIREWALL_UNCONFIRMED_RULES"
    sudo install -m 600 /dev/stdin "$FIREWALL_UNCONFIRMED_RULES" <<<"$rules"
    nft_without_ports --file "$FIREWALL_UNCONFIRMED_RULES"
    echo "firewall rules are loaded; they roll back in ${FIREWALL_ROLLBACK_SECONDS}s unless confirmed"
}

check_container_network() {
    local target

    if [[ ${FIREWALL_SKIP_CONTAINER_CHECK:-} == 1 ]]; then
        echo "container traffic is not checked, FIREWALL_SKIP_CONTAINER_CHECK=1"
        return 0
    fi
    docker inspect "$FIREWALL_PROBE_CONTAINER" >/dev/null ||
        die "$FIREWALL_PROBE_CONTAINER is not deployed, container traffic cannot be checked; the rules roll back on their own"
    for target in "${FIREWALL_PROBE_TARGETS[@]}"; do
        docker exec "$FIREWALL_PROBE_CONTAINER" python3 -c \
            'import socket, sys; socket.create_connection((sys.argv[1], int(sys.argv[2])), 5)' \
            "${target%:*}" "${target#*:}" ||
            die "$FIREWALL_PROBE_CONTAINER cannot reach $target with the new firewall rules; they roll back on their own"
    done
    check_host_ssh_is_hidden
}

# The VM answers a container by its public address and by the gateway of each docker network.
check_host_ssh_is_hidden() {
    local networks gateways address answer

    networks=$(docker inspect --format '{{range $name, $_ := .NetworkSettings.Networks}}{{$name}} {{end}}' \
        "$FIREWALL_PROBE_CONTAINER") || die "cannot read the networks of $FIREWALL_PROBE_CONTAINER"
    # Of the networks: a container of an internal one is told no gateway, yet the VM has that address.
    # shellcheck disable=SC2086
    gateways=$(docker network inspect --format '{{range .IPAM.Config}}{{.Gateway}} {{end}}' $networks) ||
        die "cannot read the gateways of $FIREWALL_PROBE_CONTAINER"
    # Docker prints "invalid IP" for a missing gateway.
    gateways=$(grep -oE '[0-9]+(\.[0-9]+){3}|[0-9a-f]*:[0-9a-f:]+' <<<"$gateways") ||
        die "no gateway of the networks of $FIREWALL_PROBE_CONTAINER is known; the rules roll back on their own"
    for address in $gateways "$SITE_DOMAIN"; do
        # The answer is printed: a probe that did not run must not pass for a closed port.
        answer=$(docker exec "$FIREWALL_PROBE_CONTAINER" python3 -c \
            'import socket, sys
try:
    socket.create_connection((sys.argv[1], int(sys.argv[2])), 3)
    print("open")
except (TimeoutError, ConnectionRefusedError):
    print("closed")' "$address" "$SSH_PORT") || answer=
        case $answer in
            closed) ;;
            open) die "$FIREWALL_PROBE_CONTAINER reaches the ssh of the VM at $address; the rules roll back on their own" ;;
            *) die "cannot probe the ssh of the VM at $address from $FIREWALL_PROBE_CONTAINER; the rules roll back on their own" ;;
        esac
    done
}

confirm_firewall() {
    firewall_is_loaded || die "the firewall rules are not loaded, the rollback has already run"
    check_container_network
    sudo systemctl stop "$FIREWALL_ROLLBACK_UNIT.timer"
    # The check above takes a while; a rollback in the meantime has removed the file.
    sudo test -f "$FIREWALL_UNCONFIRMED_RULES" ||
        die "there are no unconfirmed firewall rules, the rollback has already run"
    sudo install -D -m 600 "$FIREWALL_UNCONFIRMED_RULES" "$FIREWALL_RULES"
    sudo rm -f "$FIREWALL_UNCONFIRMED_RULES"
    # reenable: the target the unit is wanted by may differ from the one it was enabled for.
    sudo systemctl reenable --quiet "$FIREWALL_UNIT"
    sudo systemctl start "$FIREWALL_UNIT"
    if systemctl is-active --quiet fail2ban; then
        sudo systemctl reload fail2ban
    fi
    echo "firewall rules are confirmed"
}

# A restarted OpenBao is sealed, and the tracker does not start until an operator opens it.
wait_for_stand() {
    local state
    local deadline=$((SECONDS + HEALTH_TIMEOUT_SECONDS))

    # After a reboot the docker daemon may not answer yet, and the container may still start.
    while state=$(secrets_state 2>/dev/null) && [[ $state == error ]] && ((SECONDS < deadline)); do
        sleep 2
    done
    case $state in
        # absent: a stand from before OpenBao, whose tracker starts without it.
        unsealed | absent) wait_all_healthy "${ALL_SERVICES[@]}" ;;
        error)
            secrets_state >/dev/null
            die "cannot read the state of OpenBao after ${HEALTH_TIMEOUT_SECONDS}s"
            ;;
        *)
            wait_all_healthy "${BACKING_SERVICES[@]}"
            echo "warning: OpenBao is $state and the tracker is down until it is opened; run: make secrets-unseal" >&2
            ;;
    esac
}

# Returns STAND_SEALED_STATUS for an OpenBao that serves no secrets.
report_sealed_stand() {
    local state

    state=$(secrets_state)
    # absent: a stand from before OpenBao.
    [[ $state != unsealed && $state != absent ]] || return 0
    echo "error: OpenBao is $state and the tracker is down until it is opened; run: make secrets-unseal" >&2
    return "$STAND_SEALED_STATUS"
}

deploy_system() {
    configure_system
    upgrade_system
    # An upgrade of docker may restart the containers, live-restore or not.
    wait_for_stand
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

# The tag of the image without its flavour: 19 for postgres:19-alpine.
database_running_version() {
    local version

    version=$(running_version tracker-db)
    echo "${version%-alpine}"
}

# With the minor version, which the tag does not name.
database_server_version() {
    server_version tracker-db 2>/dev/null || database_running_version
}

# With the patch version, which the tag does not name; a sealed OpenBao tells it too.
secrets_server_version() {
    local report

    report=$(docker exec "$SECRETS_CONTAINER" bao version 2>/dev/null) || report=
    if [[ $report =~ ^OpenBao\ v([^[:space:]]+) ]]; then
        echo "${BASH_REMATCH[1]}"
    else
        running_version "$SECRETS_CONTAINER"
    fi
}

# The state of tracker-db, and whether it refuses writes.
database_health() {
    local state

    state=$(container_state tracker-db 2>/dev/null) || {
        echo absent
        return
    }
    if server_read_only_is tracker-db on; then
        state+=", read-only"
    fi
    echo "$state"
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
        printf "$format" tracker-db "$POSTGRES_VERSION" "$(database_server_version)" "$(database_health)"
        if container_exists tracker-db-next; then
            printf "$format" tracker-db-next "$POSTGRES_VERSION" \
                "$(running_version tracker-db-next | sed 's/-alpine$//')" "$(replication_state)"
        fi
        printf "$format" tracker-app "$TRACKER_VERSION" \
            "$(running_version tracker-app)" "$(container_state tracker-app 2>/dev/null || echo absent)"
        printf "$format" tracker-backup "$BACKUP_VERSION" \
            "$(running_version tracker-backup)" "$(container_state tracker-backup 2>/dev/null || echo absent)"
        printf "$format" tracker-search "$SEARCH_VERSION" \
            "$(running_version tracker-search)" "$(container_state tracker-search 2>/dev/null || echo absent)"
        printf "$format" tracker-secrets "$OPENBAO_VERSION" \
            "$(secrets_server_version)" "$(secrets_state)"
        printf "$format" frontend "$FRONTEND_VERSION" "$(active_frontend_version)" -
        printf "$format" nginx ">=$NGINX_MIN_VERSION" \
            "$(installed_nginx_version)" "$(systemctl is-active nginx || true)"
        printf "$format" fail2ban - - "$(systemctl is-active fail2ban || true)"
        printf "$format" firewall - - "$(firewall_state)"
    }
}

firewall_state() {
    if firewall_is_loaded; then
        echo loaded
    else
        echo absent
    fi
}

# Only the chain input is read: the ports of the knock are in another one.
ssh_needs_a_knock() {
    local rules open_rules

    rules=$(sudo nft list chain inet tracker_firewall input 2>/dev/null) || return 1
    open_rules=$(grep -E 'tcp dport (22|\{[^}]*\b22\b[^}]*\}) .*accept' <<<"$rules" | grep -v '@ssh_allowed') || true
    [[ -z $open_rules ]] && grep -qE 'tcp dport 22 ip saddr @ssh_allowed .*accept' <<<"$rules"
}

# The status nginx on this VM answers with, whatever the DNS record of the domain says.
site_status() {
    curl --silent --max-time "$PROBE_TIMEOUT_SECONDS" --output /dev/null --write-out '%{http_code}' \
        --resolve "$SITE_DOMAIN:443:127.0.0.1" "https://$SITE_DOMAIN$1" || true
}

# hardening_problems <container>: one line for each protection the running container lacks.
# A changed compose file protects nothing until the container is recreated.
hardening_problems() {
    local container=$1 settings uid
    local privileged='' dropped='' added='' options='' memory='' pids=''

    settings=$(docker inspect --format '{{.HostConfig.Privileged}} {{json .HostConfig.CapDrop}} {{json .HostConfig.CapAdd}} {{json .HostConfig.SecurityOpt}} {{.HostConfig.Memory}} {{json .HostConfig.PidsLimit}}' \
        "$container" 2>/dev/null) || true
    read -r privileged dropped added options memory pids <<<"$settings" || true
    [[ $privileged == false ]] || echo "$container is privileged"
    [[ $dropped == *ALL* && $added =~ ^(null|\[\])$ ]] || echo "$container does not drop every capability"
    [[ $options == *no-new-privileges* && $options != *no-new-privileges:false* ]] ||
        echo "$container runs without no-new-privileges"
    [[ $memory =~ ^[1-9][0-9]*$ ]] || echo "$container has no memory limit"
    [[ $pids =~ ^[1-9][0-9]*$ ]] || echo "$container has no process limit"
    uid=$(docker exec "$container" id -u 2>/dev/null) || uid=
    [[ $uid =~ ^[1-9][0-9]*$ && $uid != "$ADMINISTRATOR_UID" ]] ||
        echo "$container runs as the user id '$uid', not as one without rights on the VM"
}

all_hardening_problems() {
    local container

    for container in "${ALL_SERVICES[@]}" "$SECRETS_CONTAINER"; do
        if container_exists "$container" 2>/dev/null; then
            hardening_problems "$container"
        fi
    done
}

# Exits non-zero unless every component runs its pinned version and is healthy.
verify_stand() {
    local service state problem slots=
    local -a problems=()

    for service in "${ALL_SERVICES[@]}"; do
        state=$(container_state "$service" 2>/dev/null || echo absent)
        [[ $state == healthy || $state == running ]] || problems+=("$service is $state")
    done
    for service in "${TRACKER_SERVICES[@]}"; do
        [[ $(running_version "$service") == "$TRACKER_VERSION" ]] || problems+=("$service does not run $TRACKER_VERSION")
    done
    [[ $(database_running_version) == "$POSTGRES_VERSION" ]] || problems+=("tracker-db does not run $POSTGRES_VERSION")
    [[ $(server_volume tracker-db 2>/dev/null) == "$POSTGRES_VOLUME" ]] ||
        problems+=("tracker-db does not keep its data in $POSTGRES_VOLUME")
    if server_read_only_is tracker-db on; then
        problems+=("tracker-db is read-only")
    fi
    if container_exists tracker-db-next; then
        problems+=("a database upgrade is in progress; run: make database-switch or make database-abort")
    fi
    # Such a slot keeps the WAL until the disk is full.
    slots=$(database_query tracker-db "SELECT slot_name FROM pg_replication_slots WHERE NOT active;") ||
        problems+=("cannot read the replication slots of tracker-db")
    [[ -z $slots ]] || problems+=("inactive replication slots hold the WAL of tracker-db: $(tr '\n' ' ' <<<"$slots")")
    [[ $(running_version tracker-backup) == "$BACKUP_VERSION" ]] || problems+=("tracker-backup does not run $BACKUP_VERSION")
    [[ $(running_version tracker-search) == "$SEARCH_VERSION" ]] || problems+=("tracker-search does not run $SEARCH_VERSION")
    [[ $(running_version "$SECRETS_CONTAINER") == "$OPENBAO_VERSION" ]] ||
        problems+=("$SECRETS_CONTAINER does not run $OPENBAO_VERSION")
    # Prints only what is published; the port the image exposes is not.
    [[ -z $(docker port "$SECRETS_CONTAINER" 2>/dev/null) ]] ||
        problems+=("$SECRETS_CONTAINER publishes a port: OpenBao must be reachable from its docker network alone")
    while IFS= read -r problem; do
        problems+=("$problem")
    done < <(all_hardening_problems)
    state=$(secrets_state)
    [[ $state == unsealed ]] ||
        problems+=("OpenBao is $state: the tracker cannot restart; run: make secrets-unseal")

    [[ $(active_frontend_version) == "$FRONTEND_VERSION" ]] || problems+=("frontend $FRONTEND_VERSION is not active")
    systemctl is-active --quiet nginx || problems+=("nginx is not active")
    [[ $(docker port tracker-app 8000/tcp 2>/dev/null) == "$NGINX_UPSTREAM" ]] ||
        problems+=("tracker-app is not published on $NGINX_UPSTREAM, where nginx proxies to; check API_PORT in .env")
    curl --silent --fail --max-time "$PROBE_TIMEOUT_SECONDS" --output /dev/null "http://$NGINX_UPSTREAM/readiness" ||
        problems+=("tracker-app is not ready on $NGINX_UPSTREAM")
    [[ $(site_status /robots.txt) == 200 ]] || problems+=("nginx does not serve https://$SITE_DOMAIN/robots.txt")
    [[ $(site_status /) == 200 ]] || problems+=("nginx does not serve the frontend at https://$SITE_DOMAIN/")
    [[ $(site_status "$GUARDED_API_PATH") == 401 ]] ||
        problems+=("https://$SITE_DOMAIN$GUARDED_API_PATH does not answer 401 without a session")
    if distribution_firewall_is_enabled; then
        problems+=("$DISTRIBUTION_FIREWALL_UNIT is enabled and would flush the tables of Docker")
    fi
    docker_keeps_containers ||
        problems+=("docker has no live-restore: a restart of its daemon would seal OpenBao; run: make deploy-system")
    if ! firewall_is_loaded; then
        problems+=("the VM has no firewall; run: make deploy-firewall")
    elif ! ssh_needs_a_knock; then
        problems+=("the ssh of the VM answers an address that did not knock; run: make deploy-firewall")
    fi

    if [[ ${#problems[@]} -gt 0 ]]; then
        printf 'not converged: %s\n' "${problems[@]}" >&2
        return 1
    fi
    echo "every component runs its pinned version"
}

main() {
    [[ $# -eq 1 ]] || die "usage: apply.sh <component>"

    # shellcheck source=/dev/null
    . "$DEPLOY_DIR/versions.env"

    case $1 in
        tracker)
            read_secrets_token
            deploy_tracker
            ;;
        secrets) deploy_secrets ;;
        secrets-init)
            init_secrets
            exit
            ;;
        secrets-state)
            secrets_state
            exit
            ;;
        secrets-unseal-share)
            unseal_secrets_share
            exit
            ;;
        secrets-configure)
            configure_secrets
            exit
            ;;
        secrets-deploy-token)
            issue_deploy_token
            exit
            ;;
        secrets-restore) restore_tracker ;;
        openbao-install)
            install_openbao "$DEPLOY_DIR/openbao"
            exit
            ;;
        database-state)
            database_state
            exit
            ;;
        database-init)
            init_database
            exit
            ;;
        backup)
            lock_database
            require_no_database_upgrade
            deploy_services tracker-backup
            ;;
        database) deploy_database ;;
        database-preflight)
            preflight_database
            exit
            ;;
        database-replicate) replicate_database ;;
        database-switch)
            switch_database
            show_status
            verify_stand
            exit
            ;;
        database-abort) abort_database_upgrade ;;
        database-rollback) rollback_database ;;
        search) deploy_services tracker-search ;;
        frontend) deploy_frontend ;;
        nginx) deploy_nginx ;;
        system)
            deploy_system
            show_status
            report_sealed_stand || exit $?
            exit
            ;;
        firewall)
            deploy_firewall
            exit 0
            ;;
        firewall-confirm) confirm_firewall ;;
        all)
            read_secrets_token
            require_unsealed_secrets
            lock_database
            require_no_database_upgrade
            require_same_database
            deploy_frontend
            deploy_services "${BACKING_SERVICES[@]}"
            deploy_tracker
            deploy_nginx
            ;;
        status) ;;
        verify)
            show_status
            verify_stand
            exit
            ;;
        # After a reboot the containers are still starting when ssh already answers.
        verify-wait)
            wait_for_stand
            show_status
            verify_stand
            exit
            ;;
        *) die "unknown component '$1'" ;;
    esac

    show_status
}

# Sourced by the tests of deploy/tests for the functions alone.
[[ ${BASH_SOURCE[0]} == "$0" ]] || return 0

main "$@"
