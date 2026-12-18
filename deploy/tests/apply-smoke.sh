#!/usr/bin/env bash
# Runs the functions of deploy/remote/apply.sh with docker, compose and OpenBao replaced by stubs:
# checks the order of the steps of a deploy and what a failed step leaves undone.
# apply.sh is sourced in subshells on purpose; its variables of the same names are not these.
# shellcheck disable=SC2031
set -euo pipefail

repo_root=$(cd "$(dirname "$0")/../.." && pwd)
work=$(mktemp -d)
readonly home=$work/home
readonly deploy_dir=$home/tracker/deploy
readonly credentials_root=$work/credentials
readonly calls=$work/calls
readonly stdout=$work/stdout
readonly stderr=$work/stderr
readonly NO_SUCH_VOLUME="Error response from daemon: get tracker_database-volume: no such volume"
failures=0
status=0

cleanup() {
    # The credential directories are created without the write permission.
    chmod -R u+w "$work" 2>/dev/null || true
    rm -rf "$work"
}
trap cleanup EXIT

readonly docker_package_config=$work/etc-docker/daemon.json
readonly docker_snap_config_dir=$work/snap-docker/config
readonly docker_config_source=$deploy_dir/system/etc/docker/daemon.json

mkdir -p "$deploy_dir/openbao" "$(dirname "$docker_config_source")"
cp "$repo_root/deploy/system/etc/docker/daemon.json" "$docker_config_source"
cp "$repo_root/deploy/versions.env" "$deploy_dir/versions.env"
cp "$repo_root/deploy/openbao/config.hcl" "$deploy_dir/openbao/config.hcl"

# run <scenario> [arguments...]: a function of this file, called with the functions of apply.sh
# in scope. Not in a condition: set -e must stop a deploy there as it does on the VM.
run() {
    : >"$calls"
    set +e
    (
        set -e
        export HOME=$home SECRETS_CREDENTIALS_ROOT=$credentials_root STABLE_SECONDS=0
        export DOCKER_PACKAGE_CONFIG=$docker_package_config DOCKER_SNAP_CONFIG_DIR=$docker_snap_config_dir
        export DOCKER_RELOAD_SECONDS=0
        # shellcheck source=deploy/remote/apply.sh
        . "$repo_root/deploy/remote/apply.sh"
        "$@"
    ) >"$stdout" 2>"$stderr"
    status=$?
    set -e
}

check() {
    local description=$1
    shift

    if "$@" >"$work/output" 2>&1; then
        echo "ok: $description"
    else
        echo "FAILED: $description" >&2
        sed 's/^/    /' "$work/output" "$calls" "$stderr" >&2
        failures=$((failures + 1))
    fi
}

# steps_are <names...>: the calls the stubs recorded, in their order.
steps_are() {
    [[ $(cut -d' ' -f1 "$calls" | xargs) == "$*" ]]
}

called() {
    grep -qxF -- "$1" "$calls"
}

never_called() {
    ! grep -q -- "^$1\( \|$\)" "$calls"
}

never_called_in_stderr() {
    ! grep -qF -- "$1" "$stderr"
}

called_times() {
    [[ $(grep -c -- "^$1" "$calls") -eq $2 ]]
}

succeeded() {
    [[ $status -eq 0 ]]
}

failed_with() {
    [[ $status -ne 0 ]] && grep -qF -- "$1" "$stderr"
}

mode_of() {
    stat -c %a "$1" 2>/dev/null || stat -f %Lp "$1"
}

# The functions below run inside apply.sh, see run. What a stub reads is a global named stub_*:
# a local would be hidden by a local of the function of apply.sh that calls the stub.
# shellcheck disable=SC2329
record() {
    echo "$*" >>"$calls"
}

# stub <functions...>: replaces each with one that only records its call.
# shellcheck disable=SC2329
stub() {
    local name

    for name in "$@"; do
        eval "$name() { record $name \"\$@\"; }"
    done
}

# A step that fails the way the real one does: with die.
# shellcheck disable=SC2329
failing() {
    eval "$1() { record $1 \"\$@\"; die \"$1 failed\"; }"
}

# stub_tracker_steps [failing step]: what deploy_tracker and restore_tracker are made of.
# `docker exec` is the login check of a container.
# shellcheck disable=SC2329
stub_tracker_steps() {
    stub require_unsealed_secrets install_compose compose issue_credentials wait_all_healthy revoke_secret_ids docker
    secret_id_accessors() {
        record secret_id_accessors "$@"
        echo earlier-accessor
    }
    case ${1:-} in
        "") ;;
        docker)
            # shellcheck disable=SC2032
            docker() {
                record docker "$@"
                return 1
            }
            ;;
        *) failing "$1" ;;
    esac
}

# shellcheck disable=SC2329
tracker_deploy() {
    stub_tracker_steps "${1:-}"
    deploy_tracker
}

# tracker_restore <tracker reads OpenBao: yes|no> <credentials are left: yes|no> [failing step]
# shellcheck disable=SC2329
tracker_restore() {
    stub_uses_secrets=$1 stub_credentials=$2

    stub_tracker_steps "${3:-}"
    tracker_uses_secrets() {
        [[ $stub_uses_secrets == yes ]]
    }
    has_credentials() {
        [[ $stub_credentials == yes ]]
    }
    restore_tracker
}

readonly DEPLOY_STEPS=(require_unsealed_secrets install_compose compose secret_id_accessors issue_credentials
    compose wait_all_healthy docker docker revoke_secret_ids)

run tracker_deploy
check "a deploy lists the secret ids before it issues one and revokes them last" steps_are "${DEPLOY_STEPS[@]}"
check "a deploy revokes the secret ids it listed" called "revoke_secret_ids tracker earlier-accessor"
check "a deploy recreates the containers of the tracker" \
    called "compose up --detach --no-build --no-deps --force-recreate tracker-app tracker-matview-refresher"
check "a deploy succeeds" succeeded
check "the login check fails for an image from before OpenBao" \
    called "docker exec tracker-app python3 -c import tracker.secret_store; from tracker.common import settings"

run tracker_deploy docker
check "a container that cannot log in fails the deploy" failed_with "cannot read its secrets from OpenBao"
check "a container that cannot log in keeps the earlier secret ids" never_called revoke_secret_ids

run tracker_deploy wait_all_healthy
check "an unhealthy tracker fails the deploy" failed_with "wait_all_healthy failed"
check "an unhealthy tracker keeps the earlier secret ids" never_called revoke_secret_ids

run tracker_deploy issue_credentials
check "a deploy without new credentials restarts nothing" called_times "compose up" 0

run tracker_restore no yes
check "a stand without a tracker of OpenBao has nothing to restore" succeeded
check "a stand without a tracker of OpenBao restarts nothing" never_called compose

run tracker_restore yes yes </dev/null
check "credentials that are left need no token" succeeded
check "credentials that are left are not issued again" \
    steps_are require_unsealed_secrets compose wait_all_healthy docker docker revoke_secret_ids
check "credentials that are left revoke nothing" called "revoke_secret_ids tracker "

run tracker_restore yes no <<<token-of-the-deploy
check "lost credentials are issued again before the restart" \
    steps_are require_unsealed_secrets secret_id_accessors issue_credentials compose wait_all_healthy \
    docker docker revoke_secret_ids
check "new credentials revoke the earlier secret ids" called "revoke_secret_ids tracker earlier-accessor"

run tracker_restore yes no </dev/null
check "lost credentials need the token of the deploy" failed_with "need the token of the deploy"
check "a restore without the token restarts nothing" never_called compose

run tracker_restore yes no docker <<<token-of-the-deploy
check "a restored tracker that cannot log in keeps the earlier secret ids" never_called revoke_secret_ids

# stub_bao [failing arguments]: OpenBao as issue_credentials talks to it.
# shellcheck disable=SC2329
stub_bao() {
    stub_refused=${1:-}

    bao() {
        record bao "$@"
        [[ -z $stub_refused || "$*" != "$stub_refused"* ]] || return 2
        case "$*" in
            "token lookup"*) command date +%s ;;
            "read -field=role_id"*) echo role-id-of-the-tracker ;;
            "write -force -field=secret_id"*) echo secret-id-of-the-tracker ;;
        esac
    }
}

# shellcheck disable=SC2329
credentials_issue() {
    stub_bao "${1:-}"
    service_owner() {
        echo "$(id -u):$(id -g)"
    }
    # Without root: runs the command as it is and leaves the directory writable for the next one.
    sudo() {
        record sudo "$@"
        "$@"
        [[ "$1 $2" != "install -d" ]] || chmod u+w "${!#}"
    }
    issue_credentials tracker tracker-app
}

credentials_are_installed() {
    local directory=$credentials_root/tracker

    called "sudo install -d -m 0500 -o $(id -u) -g $(id -g) $directory" &&
        [[ $(mode_of "$directory/role_id") == 400 && $(mode_of "$directory/secret_id") == 400 ]] &&
        [[ $(cat "$directory/role_id") == role-id-of-the-tracker ]] &&
        [[ $(cat "$directory/secret_id") == secret-id-of-the-tracker ]] &&
        [[ $(find "$directory" -type f | wc -l) -eq 2 ]]
}

no_credentials_are_installed() {
    [[ ! -e $credentials_root/tracker ]]
}

run credentials_issue "token renew"
check "a token OpenBao does not renew issues no credentials" failed_with "cannot renew the OpenBao token"
check "a refused renewal installs nothing" no_credentials_are_installed

run credentials_issue "read -field=role_id"
check "a role id OpenBao does not give fails the deploy" failed_with "cannot read the role id"

run credentials_issue "write -force -field=secret_id"
check "a secret id OpenBao does not issue fails the deploy" failed_with "cannot issue a secret id"
check "a refused secret id installs nothing" no_credentials_are_installed

run credentials_issue
check "a deploy issues the credentials" succeeded
check "the credentials are readable by their owner alone and no .new file is left" credentials_are_installed

# docker_configure <docker of the VM: snap|package> <live-restore after the reload: true|false>
# shellcheck disable=SC2329
docker_configure() {
    stub_live_restore=$2

    rm -rf "$docker_snap_config_dir" "$(dirname "$docker_package_config")"
    if [[ $1 == snap ]]; then
        mkdir -p "$docker_snap_config_dir"
        echo '{"log-level": "error"}' >"$docker_snap_config_dir/daemon.json"
    fi
    stub systemctl snap
    # install -D is of GNU alone, and this test also runs on macOS.
    sudo() {
        if [[ "$1 $2" == "install -D" ]]; then
            mkdir -p "$(dirname "${!#}")"
            cp "${@: -2}"
        else
            "$@"
        fi
    }
    docker() {
        echo "$stub_live_restore"
    }
    configure_docker
}

same_file() {
    cmp -s "$1" "$2"
}

run docker_configure snap true
check "docker of the snap gets its config where the snap reads it" \
    same_file "$docker_config_source" "$docker_snap_config_dir/daemon.json"
check "docker of the snap is told to read its config by a signal to its own unit" \
    called "systemctl kill --signal=HUP --kill-whom=main snap.docker.dockerd.service"
check "docker of the snap is held" called "snap refresh --hold docker"
check "docker of the snap leaves /etc/docker alone" test ! -e "$docker_package_config"
check "a configured docker leaves no copy of its earlier config" test ! -e "$docker_snap_config_dir/daemon.json.previous"

run docker_configure package true
check "docker of the package gets its config in /etc/docker" same_file "$docker_config_source" "$docker_package_config"
check "docker of the package is told to read its config by a signal to docker.service" \
    called "systemctl kill --signal=HUP --kill-whom=main docker.service"
check "docker of the package is not held" never_called snap

run docker_configure snap false
check "a docker without live-restore fails the deploy" failed_with "docker did not turn live-restore on"
check "a docker without live-restore gets its earlier config back" \
    grep -qxF '{"log-level": "error"}' "$docker_snap_config_dir/daemon.json"
check "a docker that got its config back reads it again" called_times "systemctl kill" 2
check "a docker without live-restore is not held" never_called snap

run docker_configure package false
check "a docker that had no config is left without one" test ! -e "$docker_package_config"

# docker_snap_refresh <revision before> <revision after>
# shellcheck disable=SC2329
docker_snap_refresh() {
    stub_revision=$1 stub_next_revision=$2

    sudo() {
        "$@"
    }
    # sudo is the function above.
    # shellcheck disable=SC2032
    snap() {
        record snap "$@"
        case "$*" in
            "list docker") printf 'Name Version Rev Tracking Publisher Notes\ndocker 29.10.0 %s latest/stable canonical held\n' "$stub_revision" ;;
            "refresh docker") stub_revision=$stub_next_revision ;;
        esac
    }
    refresh_docker_snap
}

run docker_snap_refresh 3681 3700
check "a held docker snap is refreshed by its name" called "snap refresh docker"
check "a refreshed docker snap warns that the containers were restarted" \
    grep -q "went from revision 3681 to 3700, which restarted every container" "$stderr"
run docker_snap_refresh 3681 3681
check "a docker snap without a new revision warns about nothing" test ! -s "$stderr"

# verify_docker <docker of the VM: snap|package> <snap is held: yes|no> <live-restore: true|false>
#     [what tracker-secrets publishes]
# shellcheck disable=SC2329
verify_docker() {
    stub_held=$2 stub_live_restore=$3 stub_published=${4:-}

    rm -rf "$docker_snap_config_dir"
    [[ $1 != snap ]] || mkdir -p "$docker_snap_config_dir"
    stub systemctl curl readlink sudo
    # shellcheck source=deploy/versions.env
    . "$DEPLOY_DIR/versions.env"
    docker_snap_is_held() {
        [[ $stub_held == yes ]]
    }
    docker_keeps_containers() {
        [[ $stub_live_restore == true ]]
    }
    container_state() {
        echo healthy
    }
    secrets_state() {
        echo unsealed
    }
    docker() {
        [[ "$*" != "port tracker-secrets" ]] || echo "$stub_published"
    }
    verify_stand
}

run verify_docker snap no true
check "a docker snap that is not held fails the verification" grep -q "the docker snap is not held" "$stderr"
check "live-restore proves nothing for the docker snap" never_called_in_stderr "docker has no live-restore"
run verify_docker snap yes false
check "a held docker snap is not asked for live-restore" never_called_in_stderr "docker has no live-restore"
run verify_docker package no false
check "a docker package without live-restore fails the verification" grep -q "docker has no live-restore" "$stderr"
check "a docker package is not asked for a hold" never_called_in_stderr "the docker snap is not held"
check "an OpenBao that publishes no port passes the verification" never_called_in_stderr "publishes a port"
run verify_docker package no true "8200/tcp -> 127.0.0.1:8200"
check "an OpenBao that publishes a port fails the verification" \
    grep -q "tracker-secrets publishes a port" "$stderr"

# compose_privileges <docker of the VM: snap|package>: what compose hands to docker-compose.yml.
# shellcheck disable=SC2329
compose_privileges() {
    rm -rf "$docker_snap_config_dir"
    [[ $1 != snap ]] || mkdir -p "$docker_snap_config_dir"
    docker() {
        record "no-new-privileges:${SECRETS_NO_NEW_PRIVILEGES:-unset}"
    }
    compose config
}

run compose_privileges snap
check "tracker-secrets of the docker snap runs without no-new-privileges" called "no-new-privileges:false"
run compose_privileges package
check "tracker-secrets of the docker package runs with no-new-privileges" called "no-new-privileges:true"

# accessors_of <exit status of bao> <its stdout> [its stderr]
# shellcheck disable=SC2329
accessors_of() {
    stub_status=$1 stub_listing=$2 stub_errors=${3:-}

    with_secrets_token() {
        echo "$stub_listing"
        [[ -z $stub_errors ]] || echo "$stub_errors" >&2
        return "$stub_status"
    }
    secret_id_accessors tracker
}

listing_is() {
    [[ $status -eq 0 && $(cat "$stdout") == "$1" ]]
}

run accessors_of 0 '["first","second"]'
check "a listing on one line gives one accessor a line" listing_is $'first\nsecond'
run accessors_of 0 $'[\n  "first",\n  "second"\n]'
check "a listing on several lines gives one accessor a line" listing_is $'first\nsecond'
run accessors_of 2 '{}'
check "an empty listing gives nothing" listing_is ""
run accessors_of 2 '' 'Code: 403. Errors: permission denied'
check "a refused listing fails with what OpenBao answered" failed_with "permission denied"
run accessors_of 1 ''
check "a listing that did not run fails" failed_with "cannot list the secret ids"

# database_init <volume: absent|present|unknown> [failing step]
# shellcheck disable=SC2329
database_init() {
    stub_fails=${2:-}

    stub install_compose wait_healthy
    stub_docker_volume "$1"
    compose() {
        record compose "password=${POSTGRES_INIT_PASSWORD:-}" "$@"
        [[ $stub_fails != compose ]]
    }
    [[ $stub_fails != wait_healthy ]] || failing wait_healthy
    init_database
}

# stub_docker_volume <absent|present|unknown>: what docker tells about the volume of the database.
# shellcheck disable=SC2329
stub_docker_volume() {
    stub_volume=$1

    docker() {
        record docker "$@"
        [[ "$1 $2" == "volume inspect" ]] || return 0
        case $stub_volume in
            present) echo tracker_database-volume ;;
            absent)
                echo "$NO_SUCH_VOLUME" >&2
                return 1
                ;;
            *)
                echo "Cannot connect to the Docker daemon" >&2
                return 1
                ;;
        esac
    }
}

run database_init present <<<password
check "a database that exists is not created again" failed_with "its database keeps the password"
check "a database that exists keeps its volume" never_called "docker volume rm"
check "a database that exists starts no container" never_called compose

run database_init unknown <<<password
check "a docker that does not answer is not an absent database" failed_with "cannot tell whether the volume"
check "a docker that does not answer removes no volume" never_called "docker volume rm"

run database_init absent </dev/null
check "a new database needs its password" failed_with "no database password on stdin"

run database_init absent compose <<<password
check "a container that does not start fails the creation" failed_with "the database was not created"
check "a container that does not start is not waited for" never_called wait_healthy
check "a container that does not start leaves no volume" called_times "docker volume rm tracker_database-volume" 1

run database_init absent wait_healthy <<<password
check "a database that does not come up fails the creation" failed_with "the database was not created"
check "a database that does not come up leaves no volume" called_times "docker volume rm tracker_database-volume" 1

run database_init absent <<<password
check "a new database is created" succeeded
check "the password reaches the first container alone" \
    called "compose password=password up --detach --no-build --no-deps tracker-db"
check "the container is recreated without the password" \
    called "compose password= up --detach --no-build --no-deps --force-recreate tracker-db"
check "a created database keeps its volume" never_called "docker volume rm"

# shellcheck disable=SC2329
database_state_of() {
    stub_docker_volume "$1"
    database_state
}
run database_state_of absent
check "a missing volume is an absent database" listing_is absent
run database_state_of present
check "a volume is a present database" listing_is present

# secrets_deploy: records the config hash compose is started with.
# shellcheck disable=SC2329
secrets_deploy() {
    stub install_compose
    compose() {
        record compose "hash=${OPENBAO_CONFIG_HASH:-}" "$@"
    }
    running_stably() {
        return 0
    }
    secrets_state() {
        echo sealed
    }
    deploy_secrets
}

config_hash() {
    local hash

    hash=$(sha256sum "$deploy_dir/openbao/config.hcl")
    echo "${hash%% *}"
}

run secrets_deploy
check "a deploy of OpenBao labels the container with its config" \
    called "compose hash=$(config_hash) up --detach --no-build --no-deps tracker-secrets"
check "a deploy of OpenBao tells that it is sealed" grep -q "run: make secrets-unseal" "$stdout"
first_hash=$(config_hash)
echo "# changed" >>"$deploy_dir/openbao/config.hcl"
run secrets_deploy
changed_config_changes_the_label() {
    [[ $(config_hash) != "$first_hash" ]] &&
        called "compose hash=$(config_hash) up --detach --no-build --no-deps tracker-secrets"
}
check "a changed config changes the label, so compose recreates the container" changed_config_changes_the_label
rm "$deploy_dir/openbao/config.hcl"
run secrets_deploy
check "a deploy of OpenBao without its config fails" failed_with "cannot read the config of OpenBao"
check "a deploy of OpenBao without its config starts nothing" called_times "compose hash= up" 0
cp "$repo_root/deploy/openbao/config.hcl" "$deploy_dir/openbao/config.hcl"

# shellcheck disable=SC2329
secrets_configure() {
    stub_subnet=$1

    stub require_unsealed_secrets with_secrets_token
    docker() {
        echo "$stub_subnet"
    }
    configure_secrets
}

run secrets_configure 172.30.8.0/28 <<<root-token
check "the AppRoles are bound to the subnet of the network of OpenBao" \
    called "with_secrets_token env SERVICE_CIDR=172.30.8.0/28 sh /openbao/setup/configure.sh"
run secrets_configure "" <<<root-token
check "a network without a subnet configures nothing" failed_with "cannot read the subnet"

# stand_wait <state of OpenBao>
# shellcheck disable=SC2329
stand_wait() {
    stub_state=$1

    stub wait_all_healthy
    secrets_state() {
        echo "$stub_state"
    }
    wait_for_stand
}

run stand_wait sealed
check "a sealed stand is reported on stderr" grep -q "OpenBao is sealed" "$stderr"
check "a sealed stand waits for the backing services alone" \
    called "wait_all_healthy tracker-db tracker-search tracker-backup"

# dispatch <state of OpenBao> <arguments of apply.sh...>
# shellcheck disable=SC2329
dispatch() {
    stub_state=$1
    shift

    stub deploy_secrets init_secrets restore_tracker init_database deploy_services deploy_frontend \
        deploy_nginx deploy_system deploy_firewall confirm_firewall show_status verify_stand \
        require_unsealed_secrets
    deploy_tracker() {
        record deploy_tracker "token=$secrets_token"
    }
    secrets_state() {
        echo "$stub_state"
    }
    main "$@"
}

run dispatch unsealed tracker <<<token-of-the-deploy
check "the tracker is deployed with the token from stdin" called "deploy_tracker token=token-of-the-deploy"
check "a deploy ends with the status" steps_are deploy_tracker show_status

run dispatch unsealed tracker </dev/null
check "the tracker is not deployed without a token" failed_with "no OpenBao token on stdin"
check "a deploy without a token does nothing" steps_are

run dispatch unsealed all <<<token-of-the-deploy
check "a deploy of everything checks the seal first and ends with nginx" \
    steps_are require_unsealed_secrets deploy_frontend deploy_services deploy_tracker deploy_nginx show_status

run dispatch unsealed all </dev/null
check "a deploy of everything without a token does nothing" steps_are

run dispatch sealed system
check "a system deploy that leaves OpenBao sealed does its work first" steps_are deploy_system show_status
sealed_status() {
    [[ $status -eq 3 ]] && grep -q "run: make secrets-unseal" "$stderr"
}
check "a system deploy that leaves OpenBao sealed exits with 3" sealed_status

run dispatch unsealed system
check "a system deploy of an open stand succeeds" succeeded
run dispatch absent system
check "a system deploy of a stand without OpenBao succeeds" succeeded

run dispatch unsealed no-such-component
check "an unknown component is refused" failed_with "unknown component 'no-such-component'"
run dispatch unsealed
check "apply.sh takes one component" failed_with "usage: apply.sh <component>"
run dispatch unsealed tracker extra
check "apply.sh takes no second argument" failed_with "usage: apply.sh <component>"

if ((failures > 0)); then
    echo "error: $failures check(s) failed" >&2
    exit 1
fi
echo "every check passed"
