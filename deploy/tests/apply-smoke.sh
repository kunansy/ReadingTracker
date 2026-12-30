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

readonly docker_config=$work/etc-docker/daemon.json
readonly docker_config_source=$deploy_dir/system/etc/docker/daemon.json

mkdir -p "$deploy_dir/openbao" "$(dirname "$docker_config_source")"
cp "$repo_root/deploy/system/etc/docker/daemon.json" "$docker_config_source"
# The scenarios upgrade 17.2 to this version, whatever the stand runs.
sed -E 's/^POSTGRES_VERSION=.*/POSTGRES_VERSION=18.7/; s/^POSTGRES_VOLUME=.*/POSTGRES_VOLUME=tracker_database-volume/' \
    "$repo_root/deploy/versions.env" >"$deploy_dir/versions.env"
cp "$repo_root/deploy/openbao/config.hcl" "$deploy_dir/openbao/config.hcl"

# run <scenario> [arguments...]: a function of this file, called with the functions of apply.sh
# in scope. Not in a condition: set -e must stop a deploy there as it does on the VM.
run() {
    : >"$calls"
    set +e
    (
        set -e
        export HOME=$home SECRETS_CREDENTIALS_ROOT=$credentials_root STABLE_SECONDS=0
        export DOCKER_CONFIG=$docker_config DOCKER_RELOAD_SECONDS=0
        export DATABASE_POLL_SECONDS=0 DATABASE_FENCE_TIMEOUT_SECONDS=0 DATABASE_DRAIN_SECONDS=0
        export DATABASE_START_TIMEOUT_SECONDS=0 DATABASE_RELOAD_SECONDS=0 DATABASE_CATCH_UP_SECONDS=0
        # shellcheck source=deploy/remote/apply.sh
        . "$repo_root/deploy/remote/apply.sh"
        # shellcheck source=deploy/versions.env
        . "$DEPLOY_DIR/versions.env"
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

# On stdout too: the output of a switch and of a rollback goes to a log, which is printed whole.
failed_with() {
    [[ $status -ne 0 ]] && grep -qF -- "$1" "$stdout" "$stderr"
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
    stub lock_database require_no_database_upgrade require_unsealed_secrets install_compose compose require_server_settings issue_credentials wait_all_healthy revoke_secret_ids docker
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

readonly DEPLOY_STEPS=(lock_database require_no_database_upgrade require_unsealed_secrets install_compose compose require_server_settings secret_id_accessors issue_credentials
    compose wait_all_healthy docker revoke_secret_ids)

run tracker_deploy
check "a deploy lists the secret ids before it issues one and revokes them last" steps_are "${DEPLOY_STEPS[@]}"
check "a deploy revokes the secret ids it listed" called "revoke_secret_ids tracker earlier-accessor"
check "a deploy recreates the containers of the tracker" \
    called "compose up --detach --no-build --no-deps --force-recreate tracker-app"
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

run tracker_deploy require_server_settings
check "an image without the server settings gets no credentials" never_called issue_credentials
check "an image without the server settings restarts nothing" called_times "compose up" 0

# server_settings <exit status of the look into the image>
# shellcheck disable=SC2329
server_settings() {
    stub_image_status=$1
    compose() {
        echo kunansy/reading_tracker:312
    }
    # shellcheck disable=SC2032
    docker() {
        record docker "$@"
        return "$stub_image_status"
    }
    require_server_settings
}

run server_settings 0
check "an image with the server settings is deployed" succeeded
check "the server settings are looked up in the image to deploy" \
    called "docker run --rm --entrypoint grep kunansy/reading_tracker:312 -q ^worker_class /app/gunicorn.conf.py"

run server_settings 1
check "an image without the server settings is refused" failed_with "deploy it from its own tag"

run tracker_restore no yes
check "a stand without a tracker of OpenBao has nothing to restore" succeeded
check "a stand without a tracker of OpenBao restarts nothing" never_called compose

run tracker_restore yes yes </dev/null
check "credentials that are left need no token" succeeded
check "credentials that are left are not issued again" \
    steps_are require_unsealed_secrets compose wait_all_healthy docker revoke_secret_ids
check "credentials that are left revoke nothing" called "revoke_secret_ids tracker "

run tracker_restore yes no <<<token-of-the-deploy
check "lost credentials are issued again before the restart" \
    steps_are require_unsealed_secrets secret_id_accessors issue_credentials compose wait_all_healthy \
    docker revoke_secret_ids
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

# docker_configure <live-restore after the reload: true|false> [the config docker already has]
# shellcheck disable=SC2329
docker_configure() {
    stub_live_restore=$1

    rm -rf "$(dirname "$docker_config")"
    if [[ -n ${2:-} ]]; then
        mkdir -p "$(dirname "$docker_config")"
        echo "$2" >"$docker_config"
    fi
    stub systemctl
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

run docker_configure true '{"log-level": "error"}'
check "docker gets its config in /etc/docker" same_file "$docker_config_source" "$docker_config"
check "docker is told to read its config by a signal to docker.service" \
    called "systemctl kill --signal=HUP --kill-whom=main docker.service"
check "a configured docker leaves no copy of its earlier config" test ! -e "$docker_config.previous"

run docker_configure false '{"log-level": "error"}'
check "a docker without live-restore fails the deploy" failed_with "docker did not turn live-restore on"
check "a docker without live-restore gets its earlier config back" \
    grep -qxF '{"log-level": "error"}' "$docker_config"
check "a docker that got its config back reads it again" called_times "systemctl kill" 2

run docker_configure false
check "a docker that had no config is left without one" test ! -e "$docker_config"

# verify_docker <live-restore: true|false> [what tracker-secrets publishes] [inactive replication slot]
# shellcheck disable=SC2329
verify_docker() {
    stub_live_restore=$1 stub_published=${2:-} stub_slot=${3:-}
    stub_firewall=${4:-loaded} stub_chain=${5:-}

    stub systemctl curl readlink
    sudo() {
        case "$*" in
            "nft list table inet tracker_firewall") [[ $stub_firewall == loaded ]] ;;
            "nft list chain inet tracker_firewall input") printf '%s\n' "$stub_chain" ;;
        esac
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
    database_query() {
        echo "$stub_slot"
    }
    verify_stand
}

run verify_docker false
check "a docker without live-restore fails the verification" grep -q "docker has no live-restore" "$stderr"
check "an OpenBao that publishes no port passes the verification" never_called_in_stderr "publishes a port"
run verify_docker true
check "a docker with live-restore passes that check" never_called_in_stderr "docker has no live-restore"
run verify_docker true "8200/tcp -> 127.0.0.1:8200"
check "an OpenBao that publishes a port fails the verification" \
    grep -q "tracker-secrets publishes a port" "$stderr"
check "a database without inactive slots passes that check" never_called_in_stderr "inactive replication slots"
run verify_docker true "" debezium
check "an inactive replication slot fails the verification" \
    grep -q "inactive replication slots hold the WAL of tracker-db: debezium" "$stderr"

readonly SSH_IS_OPEN="answers an address that did not knock"
readonly KNOCKED_SSH="        tcp dport 22 ip saddr @ssh_allowed accept"
run verify_docker true "" "" loaded "$KNOCKED_SSH"
check "a firewall that opens ssh after a knock passes the verification" never_called_in_stderr "$SSH_IS_OPEN"
run verify_docker true "" "" loaded "        tcp dport { 80, 443 } accept"
check "a firewall without the rule of the knock fails the verification" grep -q "$SSH_IS_OPEN" "$stderr"
for rule in "tcp dport 22 accept" "tcp dport { 22, 80, 443 } accept" "tcp dport 22 counter packets 3 bytes 180 accept"; do
    run verify_docker true "" "" loaded "$KNOCKED_SSH"$'\n'"        $rule"
    check "a firewall with '$rule' fails the verification" grep -q "$SSH_IS_OPEN" "$stderr"
done
check "a stand with a firewall is not told to load one" never_called_in_stderr "the VM has no firewall"
run verify_docker true "" "" absent
check "a stand without the firewall fails the verification" grep -q "the VM has no firewall" "$stderr"
check "a stand without the firewall has no rule of the knock to check" never_called_in_stderr "$SSH_IS_OPEN"

# verify_hardening <user id in tracker-db> <what docker inspect prints of its hardening>
# shellcheck disable=SC2329
verify_hardening() {
    stub_uid=$1 stub_hardening=$2

    container_exists() {
        return 0
    }
    docker() {
        case "$1 $*" in
            "exec exec tracker-db id -u") echo "$stub_uid" ;;
            exec*) echo 10001 ;;
            inspect*tracker-db) echo "$stub_hardening" ;;
            inspect*) echo "false [\"ALL\"] null [\"no-new-privileges:true\"] 1073741824 256" ;;
        esac
    }
    all_hardening_problems
}
readonly HARDENED="false [\"ALL\"] null [\"no-new-privileges:true\"] 1073741824 256"

run verify_hardening 70 "$HARDENED"
check "hardened containers pass the verification" test ! -s "$stdout"
check "the verification of hardened containers succeeds" succeeded
for uid in 0 1000 ""; do
    run verify_hardening "$uid" "$HARDENED"
    check "a container with the user id '$uid' is reported" grep -q "^tracker-db runs as the user id" "$stdout"
done
run verify_hardening 70 "true [\"ALL\"] null [\"no-new-privileges:true\"] 1073741824 256"
check "a privileged container is reported" grep -qx "tracker-db is privileged" "$stdout"
run verify_hardening 70 "false [] [] [\"no-new-privileges:true\"] 1073741824 256"
check "a container that keeps capabilities is reported" grep -qx "tracker-db does not drop every capability" "$stdout"
run verify_hardening 70 "false [\"ALL\"] [\"SYS_ADMIN\"] [\"no-new-privileges:true\"] 1073741824 256"
check "a container that adds a capability is reported" grep -qx "tracker-db does not drop every capability" "$stdout"
run verify_hardening 70 "false [\"ALL\"] null [] 1073741824 256"
check "a container without no-new-privileges is reported" grep -qx "tracker-db runs without no-new-privileges" "$stdout"
run verify_hardening 70 "false [\"ALL\"] null [\"no-new-privileges:true\"] 0 256"
check "a container without a memory limit is reported" grep -qx "tracker-db has no memory limit" "$stdout"
for pids in 0 -1 null; do
    run verify_hardening 70 "false [\"ALL\"] null [\"no-new-privileges:true\"] 1073741824 $pids"
    check "a container with the process limit '$pids' is reported" grep -qx "tracker-db has no process limit" "$stdout"
done
run verify_hardening 70 ""
check "a container docker does not describe is reported" grep -q "^tracker-db" "$stdout"

# probe_host_ssh <what the probe prints> [exit status] [the gateways docker prints]
# shellcheck disable=SC2329
probe_host_ssh() {
    stub_probe=$1 stub_status=${2:-0} stub_gateways=${3-172.19.0.1 172.30.8.1 }

    docker() {
        case $1 in
            inspect) echo "tracker-net tracker-secrets-net " ;;
            network)
                [[ "$*" == *" tracker-net tracker-secrets-net" ]] || return 1
                echo "$stub_gateways"
                ;;
            exec)
                [[ "$*" == *" 22" ]] || return 0
                record probe "${@: -2}"
                echo "$stub_probe"
                return "$stub_status"
                ;;
        esac
    }
    check_container_network
}

run probe_host_ssh closed
check "a firewall that hides ssh from the containers is accepted" succeeded
check "ssh is probed by the gateway" called "probe 172.19.0.1 22"
check "ssh is probed by the gateway of the internal network" called "probe 172.30.8.1 22"
check "ssh is probed by the public address" called "probe kunansy.ru 22"
run probe_host_ssh closed 0 "172.19.0.1 invalid IP "
check "a network without a gateway is not probed" called_times "probe invalid" 0
check "a network without a gateway fails no firewall deploy" succeeded
run probe_host_ssh closed 0 "invalid IP "
check "a container without any gateway to probe is refused" failed_with "no gateway of the networks"
run probe_host_ssh open
check "a firewall that lets a container reach ssh is refused" failed_with "reaches the ssh of the VM"
run probe_host_ssh "" 1
check "a probe of ssh that did not run is refused" failed_with "cannot probe the ssh of the VM"

readonly KNOCK_PORTS=(41234 23456 51987 34567)
readonly KNOCK_LINE="${KNOCK_PORTS[*]}"
readonly vm=$work/vm
readonly vm_rules=$vm/etc/tracker/firewall.nft
readonly vm_unconfirmed_rules=$vm/run/tracker-firewall.unconfirmed.nft
readonly firewall_source=$deploy_dir/firewall
cp -R "$repo_root/deploy/firewall" "$firewall_source"
mkdir -p "$vm/run" "$work/tmp"

# stub_vm <the table is loaded: yes|no> [option of nft or command that fails]: root of the VM is
# the directory $vm.
# shellcheck disable=SC2329
stub_vm() {
    stub_loaded=$1 stub_refused=${2:-}
    export TMPDIR=$work/tmp

    stub apt_get
    # shellcheck disable=SC2032
    systemd-run() {
        record systemd-run "$@"
        [[ $stub_refused != systemd-run ]]
    }
    # shellcheck disable=SC2032
    systemctl() {
        record systemctl "$@"
        [[ $1 != is-enabled ]]
    }
    # Like the real one, quotes the line it does not accept.
    # shellcheck disable=SC2032
    nft() {
        record nft "$@"
        if [[ $1 == list ]]; then
            [[ $stub_loaded == yes ]] || return 1
            echo "udp dport ${KNOCK_PORTS[0]} drop"
        elif [[ $1 == "$stub_refused" ]]; then
            if [[ ${!#} == - ]]; then cat; else cat "${!#}"; fi | grep '^define' >&2
            return 1
        elif [[ ${!#} == - ]]; then
            cat >/dev/null
        fi
    }
    sudo() {
        local argument
        local -a mapped=()

        for argument in "$@"; do
            case $argument in
                /etc/* | /run/* | /usr/local/*) argument=$vm$argument ;;
            esac
            mapped+=("$argument")
        done
        record sudo "$@"
        # install -D is of GNU alone, and this test also runs on macOS.
        if [[ "$1 $2" == "install -D" ]]; then
            mkdir -p "$(dirname "${mapped[${#mapped[@]} - 1]}")"
            mapped=(install "${mapped[@]:2}")
        fi
        "${mapped[@]}"
    }
}

# shellcheck disable=SC2329
firewall_deploy() {
    stub_vm "$@"
    deploy_firewall
}

# shellcheck disable=SC2329
firewall_confirm() {
    stub_vm yes
    stub check_container_network
    confirm_firewall
}

# The timer fires while the containers are checked, and the table of the earlier rules is loaded.
# shellcheck disable=SC2329
firewall_confirm_too_late() {
    stub_vm yes
    check_container_network() { rm "$vm_unconfirmed_rules"; }
    confirm_firewall
}

rules_have_the_ports() {
    local step

    for step in 1 2 3 4; do
        [[ $(sed -n "${step}p" "$1") == "define KNOCK_$step = ${KNOCK_PORTS[step - 1]}" ]] || return 1
    done
    tail -n +5 "$1" | cmp - "$firewall_source/firewall.nft"
}

# The files of the test directory hold the output, the arguments of every command and what is
# left in TMPDIR.
ports_are_only_in() {
    [[ $(grep -rlE "$(tr ' ' '|' <<<"$KNOCK_LINE")" "$work" | sort) == "$(printf '%s\n' "$@")" ]]
}

mode_is() {
    [[ $(mode_of "$2") == "$1" ]]
}

while IFS= read -r ports; do
    run firewall_deploy no <<<"$ports"
    check "the knock '$ports' is refused" failed_with "the knock on stdin is not four different ports"
    check "the refusal of '$ports' changes nothing" steps_are
    check "the refusal of '$ports' names no port" never_called_in_stderr 41234
done <<'EOF'

41234 23456 51987
41234 23456 51987 34567 45678
41234 23456 51987 41234
41234 23456 51987 9999
41234 23456 51987 65536
41234 23456 51987 034567
41234 23456 51987 ssh
41234  23456 51987 34567
41234,23456,51987,34567
41234 23456 51987 34567;
EOF
run firewall_deploy no </dev/null
check "a firewall without a knock is refused" failed_with "the knock on stdin is not four different ports"
run firewall_deploy no <<<"$KNOCK_LINE"$'\n'"$KNOCK_LINE"
check "a knock of two lines is refused" failed_with "the knock on stdin is not four different ports"

run firewall_deploy no --check <<<"$KNOCK_LINE"
check "rules nft does not accept are refused" failed_with "nft rejected the new firewall rules"
check "rules nft does not accept are not installed" test ! -e "$vm/etc"
check "rules nft does not accept leave no port behind" ports_are_only_in ""
check "the reason nft gives is shown without the port" grep -qxF "define KNOCK_1 = <port>" "$stderr"

run firewall_deploy no <<<"$KNOCK_LINE"
check "a firewall is deployed" succeeded
check "the rules get the ports of the knock" rules_have_the_ports "$vm_unconfirmed_rules"
check "the unconfirmed rules are readable by root alone" mode_is 600 "$vm_unconfirmed_rules"
check "the ports are in the unconfirmed rules alone" ports_are_only_in "$vm_unconfirmed_rules"
check "the rules are checked before they are loaded" called "nft --check --file -"

run firewall_deploy no --file <<<"$KNOCK_LINE"
check "rules nft does not load fail the deploy" test "$status" -ne 0
check "rules nft does not load leave the ports in the unconfirmed rules alone" \
    ports_are_only_in "$vm_unconfirmed_rules"

# roll_back: the script itself, with the VM in $vm and an nft that prints what it loads.
roll_back() {
    mkdir -p "$work/bin"
    # shellcheck disable=SC2016
    printf '#!/bin/sh\n[ "$1" != -f ] || cat "$2"\n' >"$work/bin/nft"
    chmod +x "$work/bin/nft"
    sed -e "s,=/etc/,=$vm/etc/," -e "s,=/run/,=$vm/run/," "$firewall_source/rollback.sh" >"$work/rollback.sh"
    PATH=$work/bin:$PATH sh "$work/rollback.sh"
}

rolls_back_to() {
    [[ $(roll_back) == "$1" && ! -e $vm_unconfirmed_rules ]]
}
check "the first firewall rolls back to no rules" rolls_back_to ""
check "a rollback without rules leaves none for the next boot" test ! -e "$vm_rules"

readonly CONFIRMED_RULES="# rules without a knock"
mkdir -p "$(dirname "$vm_rules")"
confirmed_rules_stay() {
    [[ $(cat "$vm_rules") == "$CONFIRMED_RULES" ]]
}
echo "$CONFIRMED_RULES" >"$vm_rules"
chmod 644 "$vm_rules"

run firewall_deploy yes systemd-run <<<"$KNOCK_LINE"
check "a deploy that cannot arm the rollback fails" test "$status" -ne 0
check "a deploy that cannot arm the rollback loads nothing" never_called "nft --file"
check "a deploy that cannot arm the rollback leaves the rules of the next boot" confirmed_rules_stay

run firewall_deploy yes <<<"$KNOCK_LINE"
check "a firewall is deployed over another one" succeeded
check "unconfirmed rules are not the ones of the next boot" confirmed_rules_stay
run firewall_deploy yes <<<"$KNOCK_LINE"
check "a firewall is deployed over an unconfirmed one" succeeded
check "a rollback after two unconfirmed deploys loads the confirmed rules" rolls_back_to "$CONFIRMED_RULES"
check "a rollback keeps the confirmed rules" confirmed_rules_stay

run firewall_confirm
check "a confirmation after the rollback is refused" failed_with "the rollback has already run"
run firewall_deploy yes <<<"$KNOCK_LINE"
run firewall_confirm_too_late
check "a confirmation the rollback overtakes is refused" failed_with "the rollback has already run"
check "a confirmation the rollback overtakes keeps the confirmed rules" confirmed_rules_stay

run firewall_deploy yes <<<"$KNOCK_LINE"
run firewall_confirm
check "a firewall is confirmed" succeeded
check "the confirmed rules have the ports of the knock" rules_have_the_ports "$vm_rules"
check "the confirmed rules are readable by root alone" mode_is 600 "$vm_rules"
check "a confirmation prints no port and leaves them in the rules alone" ports_are_only_in "$vm_rules"

# An operator who lost the ports has deleted the table: its rules must not come back.
run firewall_deploy no <<<"$KNOCK_LINE"
check "rules that were not loaded are not rolled back to" rolls_back_to ""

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
        if [[ "$1 $2" == "container inspect" ]]; then
            [[ $stub_volume != "other server" ]] || return 0
            echo "Error response from daemon: No such container: ${!#}" >&2
            return 1
        fi
        [[ "$1 $2" == "volume inspect" ]] || return 0
        case $stub_volume in
            present) echo tracker_database-volume ;;
            absent | "other server")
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
check "the volume of a new database is created first" called "docker volume create tracker_database-volume"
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
run database_state_of "other server"
check "a server is a present database before the volume of the next version exists" listing_is present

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

# secrets_version_of <output of bao version>: nothing for a container that does not answer.
# shellcheck disable=SC2329
secrets_version_of() {
    stub_report=$1
    docker() {
        case $1 in
            exec) [[ -n $stub_report ]] && echo "$stub_report" ;;
            inspect) echo openbao/openbao:2.7 ;;
        esac
    }
    secrets_server_version
}

secrets_version_is() {
    [[ $status -eq 0 && $(<"$stdout") == "$1" ]]
}

run secrets_version_of "OpenBao v2.7.4 (0123abcd), committed 2026-12-17T00:00:00Z"
check "the version of OpenBao names the patch" secrets_version_is 2.7.4
run secrets_version_of ""
check "an OpenBao that does not answer has the version of its tag" secrets_version_is 2.7
run secrets_version_of "unexpected"
check "an unknown report of OpenBao gives the version of its tag" secrets_version_is 2.7

# shellcheck disable=SC2329
status_of_secrets() {
    docker() { return 1; }
    container_exists() { return 1; }
    database_server_version() { echo 18.7; }
    database_health() { echo healthy; }
    installed_nginx_version() { echo 1.31.0; }
    firewall_state() { echo loaded; }
    secrets_state() { echo sealed; }
    secrets_server_version() { echo 2.7.4; }
    show_status
}
run status_of_secrets
check "the status names the patch version of OpenBao" grep -qE '^tracker-secrets +[^ ]+ +2\.7\.4 +sealed$' "$stdout"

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
        require_unsealed_secrets lock_database require_no_database_upgrade require_same_database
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
    steps_are require_unsealed_secrets lock_database require_no_database_upgrade require_same_database deploy_frontend \
    deploy_services deploy_tracker deploy_nginx show_status

run dispatch unsealed backup
check "a deploy of the backup takes the lock of the database first" \
    steps_are lock_database require_no_database_upgrade deploy_services show_status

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

# during_an_upgrade <component>: tracker-db-next exists.
# shellcheck disable=SC2329
during_an_upgrade() {
    stub install_compose compose require_unsealed_secrets deploy_frontend show_status
    container_exists() {
        return 0
    }
    main "$1"
}
for component in tracker backup database all database-preflight database-rollback; do
    run during_an_upgrade "$component" <<<token-of-the-deploy
    check "$component is refused during a database upgrade" failed_with "a database upgrade is in progress"
    check "a refused $component starts nothing" never_called compose
done

# major_deploy <the image tag that runs> <the volume it has>
# shellcheck disable=SC2329
major_deploy() {
    stub_version=$1 stub_volume=$2

    stub lock_database deploy_services require_no_database_upgrade reload_tracker
    container_exists() { return 0; }
    running_version() { echo "$stub_version-alpine"; }
    server_volume() { echo "$stub_volume"; }
    deploy_database
}
run major_deploy 17.2 tracker_database-volume
check "a deploy of another major version is refused" failed_with "make database-replicate"
check "a deploy of another major version starts nothing" never_called deploy_services
run major_deploy 18.1 tracker_database-other
check "a deploy with another volume is refused" failed_with "keeps its data in tracker_database-other"
run major_deploy 18.1 tracker_database-volume
check "a deploy of a minor version goes on" \
    steps_are lock_database require_no_database_upgrade deploy_services

# lock_twice: flock refuses a file that another descriptor of the same process has locked.
# shellcheck disable=SC2329
lock_twice() {
    flock() {
        record flock "$@"
        [[ $(wc -l <"$calls") -eq 1 ]]
    }
    lock_database
    lock_database
}
run lock_twice
check "a command takes the lock of the database once" succeeded

# preflight [name=value...]: a source that can be upgraded, but for what the arguments change.
# shellcheck disable=SC2329
preflight() {
    stub_version=17.2 stub_tag=17.2 stub_source_volume=tracker_database-17 stub_target=absent
    stub_wal_level=logical stub_strings=on stub_free=99999999 stub_client=18 stub_rows=
    stub_containers=tracker-db stub_tracker=0 stub_ready=0 stub_read_only=off
    [[ $# -eq 0 ]] || eval "$1"

    require_no_database_upgrade() { :; }
    server_runs() { :; }
    server_version() { echo "$stub_version"; }
    running_version() { echo "$stub_tag-alpine"; }
    server_volume() { echo "$stub_source_volume"; }
    volume_state() { echo "$stub_target"; }
    tracker_is_ready() { return "$stub_ready"; }
    server_read_only() { echo "$stub_read_only"; }
    database_query() {
        case $2 in
            *"SHOW wal_level"*) echo "$stub_wal_level" ;;
            *server_version_num*) echo 170002 ;;
            *standard_conforming_strings*) echo "$stub_strings" ;;
            *pg_database_size*) echo 1000 ;;
            *pg_replication_slots*) echo "$stub_rows" ;;
            *datacl*) echo "=T/docker, reader=c/docker" ;;
        esac
    }
    docker() {
        case "$*" in
            *" df "*) printf 'header\nvolume 1 1 %s 1%% /\n' "$stub_free" ;;
            "network inspect"*) echo "$stub_containers" ;;
            *"pg_dump --version") echo "pg_dump (PostgreSQL) $stub_client.1 (Debian)" ;;
            *ReadOnlyException*) return "$stub_tracker" ;;
        esac
    }
    preflight_database
}

run preflight
check "a source that can be upgraded passes the preflight" succeeded
run preflight "stub_tag=17"
check "an image tag without the minor version passes the preflight" succeeded
check "the preflight names the privileges that stay behind" grep -qF "reader=c/docker" "$stdout"
while IFS='|' read -r change expected; do
    run preflight "$change"
    check "the preflight refuses with $change" failed_with "$expected"
done <<'CASES'
stub_version=18.1 stub_tag=18.1|one major version
stub_tag=16|not 17.2: pin
stub_source_volume=tracker_database-volume|give the new version its own
stub_target=present|the volume tracker_database-volume exists
stub_wal_level=replica|wal_level is replica
stub_strings=off|standard_conforming_strings is off
stub_rows=debezium|replication slots: debezium
stub_free=1000|MB are needed
stub_containers=repeat-reminder|repeat-reminder is in tracker-net
stub_client=17|has the client of PostgreSQL 17
stub_client=none|cannot read the version of pg_dump
stub_tracker=1|older than the answer 503
stub_ready=1|tracker-app is not ready
stub_read_only=on|tracker-db is read-only
CASES

# switch_with_a_failure <step> [arguments the step must begin with]: the steps of the switch
# with one that fails the way the real one does, by its status.
# shellcheck disable=SC2329
switch_with_a_failure() {
    stub_failing="$1 ${2:-}"

    step() {
        record "$@"
        [[ "$* " != "$stub_failing"* ]]
    }
    for name in close_writes wait_for_next copy_sequences database_query drop_replication set_read_only \
        docker replace_server reload_tracker every_worker_is_ready back_up_database; do
        eval "$name() { step $name \"\$@\"; }"
    done
    database_digest() {
        step database_digest "$@" || return 1
        echo "table|1|same"
    }
    eval "real_$(declare -f remember_previous)"
    remember_previous() { step remember_previous "$@" && real_remember_previous "$@"; }
    server_read_only_is() { :; }
    server_runs() { :; }
    # After replace_server the container has another volume.
    server_volume() {
        if grep -q "^replace_server 18.7 tracker_database-volume" "$calls"; then
            echo tracker_database-volume
        else
            echo tracker_database-17
        fi
    }
    perform_switch 17.2 tracker_database-17
}
readonly written=$home/tracker/database-written-volumes
readonly previous=$home/tracker/database-previous.env
readonly earlier=$home/tracker/database-earlier.env

# record_switch <old version> <old volume> <new version> <new volume> <data>
record_switch() {
    printf '%s\n' "PREVIOUS_VERSION=$1" "PREVIOUS_VOLUME=$2" "UPGRADED_VERSION=$3" "UPGRADED_VOLUME=$4" \
        "SWITCHED_DIGEST=$(sha256sum <<<"$5" | cut -d' ' -f1)"
}

forget_everything() {
    rm -f "$written" "$previous" "$earlier"
}

# called_last <call>
called_last() {
    [[ $(tail -n 1 "$calls") == "$1" ]]
}

forget_everything
run switch_with_a_failure none
check "a switch succeeds" succeeded
check "a switch closes the writes, copies, compares, replaces and only then opens them" \
    steps_are close_writes wait_for_next copy_sequences database_digest database_digest database_query \
    drop_replication set_read_only database_query database_query remember_previous docker docker replace_server \
    reload_tracker every_worker_is_ready set_read_only back_up_database
check "a switch remembers that the new volume took writes" grep -qxF tracker_database-volume "$written"
check "a switch records the server before and the data in one file" \
    diff "$previous" <(record_switch 17.2 tracker_database-17 18.7 tracker_database-volume "table|1|same")

while IFS='|' read -r step arguments; do
    forget_everything
    record_switch 16.1 tracker_database-16 17.2 tracker_database-17 earlier >"$previous"
    run switch_with_a_failure "$step" "$arguments"
    check "a failed $step $arguments keeps the record of the switch before" \
        diff "$previous" <(record_switch 16.1 tracker_database-16 17.2 tracker_database-17 earlier)
    check "a failed $step $arguments fails the switch" failed_with "serves reads and writes as before"
    check "a failed $step $arguments opens the old server at last" called_last "set_read_only tracker-db off"
    check "a failed $step $arguments never opens the new server" test ! -e "$written"
done <<'STEPS'
close_writes|
wait_for_next|
copy_sequences|
database_digest|tracker-db
database_digest|tracker-db-next
database_query|tracker-db-next DROP SUBSCRIPTION
drop_replication|
set_read_only|tracker-db-next on
database_query|tracker-db-next CHECKPOINT
remember_previous|
docker|stop
docker|rm
replace_server|18.7
reload_tracker|
every_worker_is_ready|
STEPS
check "a failure after the replacement starts the old server on its volume" \
    called "replace_server 17.2 tracker_database-17"

run switch_with_a_failure set_read_only "tracker-db off"
check "a new server that does not open is not replaced by the old one" failed_with "make database-rollback"
check "a new server that may have taken a write is remembered" grep -qxF tracker_database-volume "$written"
check "a new server that may have taken a write stays" never_called "replace_server 17.2"
check "a new server that may have taken a write keeps its way back" \
    diff "$previous" <(record_switch 17.2 tracker_database-17 18.7 tracker_database-volume "table|1|same")
forget_everything

# upgrade_abort [name=value...]: tracker-db runs 17.2 on its own volume, tracker-db-next is gone.
# shellcheck disable=SC2329
upgrade_abort() {
    stub_label=18.7 stub_mounted_by='' stub_volume=tracker_database-17 stub_db=running stub_next=absent
    stub_read_only=off stub_role=0
    [[ $# -eq 0 ]] || eval "$1"

    stub drop_replication set_read_only reload_tracker replace_server
    server_runs() { [[ $stub_db == running ]]; }
    container_exists() {
        if [[ $1 == tracker-db ]]; then
            [[ $stub_db != absent ]]
        else
            [[ $stub_next != absent ]]
        fi
    }
    server_volume() {
        if [[ $1 == tracker-db ]]; then
            echo "$stub_volume"
        else
            echo tracker_database-volume
        fi
    }
    server_read_only() { echo "$stub_read_only"; }
    running_version() { echo 17.2-alpine; }
    database_query() { echo "$stub_role"; }
    volume_state() { echo present; }
    volume_containers() { echo "$stub_mounted_by"; }
    docker() {
        record docker "$@"
        [[ "$1 $2" != "volume inspect" ]] || echo "$stub_label"
    }
    abort_database_upgrade
}
run upgrade_abort
check "an abort removes the volume it created" called "docker volume rm tracker_database-volume"
run upgrade_abort "stub_label="
check "an abort keeps a volume it did not create" never_called "docker volume rm"
run upgrade_abort "stub_mounted_by=tracker-db"
check "an abort keeps a volume that is mounted" never_called "docker volume rm"
run upgrade_abort "stub_volume=tracker_database-volume"
check "an abort without an upgrade is refused" failed_with "there is no upgrade to abort"
check "a refused abort does nothing" steps_are
echo tracker_database-volume >"$written"
run upgrade_abort
check "an abort keeps a volume that took writes" never_called "docker volume rm"
forget_everything

run upgrade_abort "stub_db=exited stub_next=running"
check "an abort starts a server that is down after the second one is gone" \
    steps_are docker replace_server reload_tracker set_read_only drop_replication docker docker docker
check "an abort starts it on its own version and volume" called "replace_server 17.2 tracker_database-17"
run upgrade_abort "stub_db=absent stub_next=running"
check "an abort without tracker-db names the way out" failed_with "make deploy-database"
check "an abort without tracker-db does nothing" steps_are

for pinned in 18.7:tracker_database-volume 17.2:tracker_database-17; do
    change="POSTGRES_VERSION=${pinned%%:*} POSTGRES_VOLUME=${pinned#*:}"
    record_switch 17.2 tracker_database-17 18.7 tracker_database-volume data >"$previous"

    run upgrade_abort "$change stub_volume=tracker_database-volume stub_read_only=on"
    check "an abort never opens a server the switch did not open, ${pinned%%:*} is pinned" \
        failed_with "make database-rollback"
    check "an abort leaves that server alone, ${pinned%%:*} is pinned" steps_are
    run upgrade_abort "$change stub_db=absent"
    check "an abort after a switch that lost tracker-db points to the rollback, ${pinned%%:*} is pinned" \
        failed_with "make database-rollback"

    run upgrade_abort "$change stub_read_only=on"
    check "an abort finishes an interrupted return, ${pinned%%:*} is pinned" succeeded
    check "a finished return opens the old server, ${pinned%%:*} is pinned" called "set_read_only tracker-db off"
    check "a finished return removes the new volume, ${pinned%%:*} is pinned" \
        called "docker volume rm tracker_database-volume"
    check "a finished return forgets the switch, ${pinned%%:*} is pinned" test ! -e "$previous"
done
# The way back with the name of the first volume, which was removed by hand.
record_switch 18.7 tracker_database-volume 17.2 tracker_database-17 data >"$previous"
echo tracker_database-17 >"$written"
run upgrade_abort
check "an abort removes a new volume with the name of the one before the last switch" \
    called "docker volume rm tracker_database-volume"
run upgrade_abort "stub_label="
check "an abort never takes the volume before the last switch for a new one" \
    failed_with "there is no upgrade to abort"
echo tracker_database-volume >"$written"
record_switch 17.2 tracker_database-17 18.7 tracker_database-volume data >"$previous"
run upgrade_abort "stub_volume=tracker_database-volume stub_read_only=on"
check "an abort opens a server that had been open before" called "set_read_only tracker-db off"
check "an abort of nothing keeps the way back" test -e "$previous"
forget_everything

# rollback_with <data of the new server> <FORCE> [status of the backup] [read-only: on|off]
# shellcheck disable=SC2329
rollback_with() {
    stub_digest=$1 FORCE=$2 stub_backup=${3:-0} stub_read_only=${4:-off}

    record_switch 17.2 tracker_database-17 18.7 tracker_database-volume data >"$previous"
    stub close_writes set_read_only replace_server reload_tracker install_compose every_worker_is_ready
    require_no_database_upgrade() { :; }
    container_exists() { return 0; }
    server_runs() { :; }
    server_version() { echo 18.7; }
    server_volume() { echo tracker_database-volume; }
    server_read_only() { echo "$stub_read_only"; }
    volume_state() { echo present; }
    database_digest() {
        [[ $stub_digest != unreadable ]] || return 1
        echo "$stub_digest"
    }
    back_up_database() {
        record back_up_database
        return "$stub_backup"
    }
    rollback_database
}
echo tracker_database-volume >"$written"
record_switch 16.1 tracker_database-16 17.2 tracker_database-17 earlier >"$earlier"
run rollback_with data ""
check "a rollback without new writes succeeds" succeeded
check "a rollback compares closed data and opens the old server last" \
    steps_are install_compose close_writes replace_server reload_tracker set_read_only every_worker_is_ready
check "a rollback restores the record of the switch before" \
    diff "$previous" <(record_switch 16.1 tracker_database-16 17.2 tracker_database-17 earlier)
run rollback_with changed ""
check "a rollback with new writes needs FORCE" failed_with "FORCE=1 makes a backup"
check "a refused rollback opens the new server again" called_last "set_read_only tracker-db off"
check "a refused rollback replaces nothing" never_called replace_server
run rollback_with changed 1
check "a forced rollback makes the backup after the writes are closed" \
    steps_are install_compose close_writes back_up_database replace_server reload_tracker set_read_only \
    every_worker_is_ready
run rollback_with changed 1 1
check "a forced rollback without a backup changes nothing" never_called replace_server
check "a forced rollback without a backup opens the new server again" called_last "set_read_only tracker-db off"

forget_everything
run rollback_with data "" 0 on
check "a rollback of a server nobody opened succeeds" succeeded
check "the volume of a server nobody opened may be removed" test ! -e "$written"
run rollback_with unreadable "" 0 on
check "a rollback that cannot read the data is refused" failed_with "cannot read the data of tracker-db"
check "data that are not read do not open the server" never_called set_read_only
for read_only in off on; do
    forget_everything
    run rollback_with changed "" 0 "$read_only"
    check "a rollback compares the data without the mark of the switch, read-only is $read_only" \
        failed_with "FORCE=1 makes a backup"
    check "changed data protect their volume, read-only is $read_only" grep -qxF tracker_database-volume "$written"
done
forget_everything

# failed_rollback <does the old server answer: 0|1>: it is not opened.
# shellcheck disable=SC2329
failed_rollback() {
    stub_answers=$1
    PREVIOUS_VERSION=17.2 PREVIOUS_VOLUME=tracker_database-17
    UPGRADED_VERSION=18.7 UPGRADED_VOLUME=tracker_database-volume

    stub close_upgraded_server replace_server reload_tracker
    bring_server_back() { return 1; }
    server_answers() { return "$stub_answers"; }
    perform_rollback
}
run failed_rollback 0
check "an old server that may have taken a write is not replaced" never_called replace_server
check "an old server that may have taken a write is opened by an abort" failed_with "make database-abort"
run failed_rollback 1
check "an old server that does not start gives way to the new one" called "replace_server 18.7 tracker_database-volume"

# leftovers <function...>: what compose leaves when it is killed, beside containers it must not touch.
# shellcheck disable=SC2329
leftovers() {
    docker() {
        record docker "$@"
        [[ $1 != ps ]] || printf '%s\n' 0123456789ab_tracker-db tracker-db-next other
    }
    remove_unfinished_containers
}
run leftovers
check "only an unfinished tracker-db is removed" called "docker rm 0123456789ab_tracker-db"
check "nothing else is removed" called_times "docker rm" 1

# mount_shared: two servers on one volume.
# shellcheck disable=SC2329
mount_shared() {
    stub compose
    remove_unfinished_containers() { :; }
    volume_containers() { printf '%s\n' tracker-db tracker-db-next; }
    replace_server 18.7 tracker_database-volume
}
run mount_shared
check "tracker-db never starts on a volume another container mounts" failed_with "is mounted by tracker-db-next"
check "a refused start runs no compose" never_called compose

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
