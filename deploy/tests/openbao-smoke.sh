#!/usr/bin/env bash
# Starts deploy/openbao in a container and checks what each identity it configures may do.
# apply.sh is sourced in subshells on purpose; its variables of the same names are not these.
# shellcheck disable=SC2031
set -euo pipefail

readonly READY_TIMEOUT_SECONDS=30
readonly KEY_SHARES=3
readonly KEY_THRESHOLD=2
readonly OTHER_SERVICE=other-service
# The subnet of the throwaway network, which configure.sh binds the AppRoles to.
readonly SERVICE_CIDR=172.30.9.0/28
readonly UUID_PATTERN='^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'

repo_root=$(cd "$(dirname "$0")/../.." && pwd)
# shellcheck source=deploy/versions.env
. "$repo_root/deploy/versions.env"
readonly IMAGE=openbao/openbao:$OPENBAO_VERSION

container=tracker-openbao-smoke-$$
network=$container
work=$(mktemp -d)
failures=0

cleanup() {
    docker rm --force --volumes "$container" >/dev/null 2>&1 || true
    docker network rm "$network" >/dev/null 2>&1 || true
    rm -rf "$work"
}
trap cleanup EXIT

die() {
    echo "error: $*" >&2
    exit 1
}

# bao <token> <arguments of bao...>
bao() {
    local token=$1
    shift

    docker exec --env BAO_ADDR=http://127.0.0.1:8200 --env BAO_TOKEN="$token" "$container" bao "$@"
}

# apply_function <function of deploy/remote/apply.sh> [its arguments...]
# In a subshell: apply.sh has a bao and a die of its own.
apply_function() {
    (
        export SECRETS_CONTAINER=${secrets_container:-$container} STABLE_SECONDS=2
        # shellcheck source=deploy/remote/apply.sh
        . "$repo_root/deploy/remote/apply.sh"
        secrets_token=${deployer_token:-}
        "$@"
    )
}

secrets_state_is() {
    [[ $(apply_function secrets_state) == "$1" ]]
}

check() {
    local description=$1
    shift

    if "$@" >"$work/output" 2>&1; then
        echo "ok: $description"
    else
        echo "FAILED: $description" >&2
        sed 's/^/    /' "$work/output" >&2
        failures=$((failures + 1))
    fi
}

denied() {
    ! "$@" >"$work/denied" 2>&1 && grep -q "Code: 403" "$work/denied"
}

# json_field <name> [index]: a field of the JSON object on stdin, or an item of that list.
json_field() {
    python3 -c '
import json, sys
value = json.load(sys.stdin)[sys.argv[1]]
print(value[int(sys.argv[2])] if len(sys.argv) > 2 else value)' "$@"
}

wait_for_state() {
    local wanted=$1 status
    local deadline=$((SECONDS + READY_TIMEOUT_SECONDS))

    while ((SECONDS < deadline)); do
        status=0
        bao "" status >/dev/null 2>&1 || status=$?
        [[ $status == "$wanted" ]] && return 0
        sleep 1
    done
    docker logs --tail 30 "$container" >&2 || true
    die "OpenBao did not reach the state with exit status $wanted in ${READY_TIMEOUT_SECONDS}s"
}

start_openbao() {
    cp -R "$repo_root/deploy/openbao" "$work/setup"
    sed "s/tracker/$OTHER_SERVICE/g" "$work/setup/policies/tracker.hcl" \
        >"$work/setup/policies/$OTHER_SERVICE.hcl"
    chmod -R a+rX "$work"

    docker network create --subnet "$SERVICE_CIDR" "$network" >/dev/null
    # The same mount, command, healthcheck and restrictions as tracker-secrets in
    # docker-compose.yml; an anonymous volume stands in for its data volume.
    docker run --detach --name "$container" --network "$network" \
        --cap-drop ALL --security-opt no-new-privileges:true --read-only \
        --env BAO_ADDR=http://127.0.0.1:8200 \
        --health-cmd "bao status" --health-interval 2s --health-retries 1 \
        --volume /openbao/file \
        --volume "$work/setup:/openbao/setup:ro" \
        "$IMAGE" server -config=/openbao/setup/config.hcl >/dev/null
    # `bao status` exits with 2 for a sealed server and with 0 for an unsealed one.
    wait_for_state 2
}

# from_another_container <token> <arguments of bao...>
from_another_container() {
    local token=$1
    shift

    docker run --rm --network "$network" --env BAO_ADDR="http://$container:8200" --env BAO_TOKEN="$token" \
        "$IMAGE" "$@"
}

# From a container of the network: the AppRoles accept no other address.
login() {
    local role_id=$1 secret_id=$2

    from_another_container "" write -field=token auth/approle/login role_id="$role_id" secret_id="$secret_id"
}

start_openbao

absent_container_is_told_apart() {
    local secrets_container=$container-absent status=0

    apply_function container_exists "$secrets_container" 2>/dev/null || status=$?
    [[ $status == 1 ]] && secrets_state_is absent
}
# docker-compose.yml gives the container a healthcheck that fails while OpenBao is sealed.
sealed_container_is_unhealthy() {
    local state deadline=$((SECONDS + READY_TIMEOUT_SECONDS))

    while state=$(apply_function container_state "$container") && [[ $state == starting ]]; do
        ((SECONDS < deadline)) || return 1
        sleep 1
    done
    [[ $state == unhealthy ]]
}
check "a missing container is absent, not an error" absent_container_is_told_apart
check "an empty OpenBao is uninitialized" secrets_state_is uninitialized
server_names_its_patch_version() {
    local version

    version=$(apply_function secrets_server_version)
    echo "the version is $version"
    [[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && ($version == "$OPENBAO_VERSION" || $version == "$OPENBAO_VERSION".*) ]]
}
check "a sealed OpenBao names its patch version" server_names_its_patch_version
check "a sealed OpenBao is unhealthy" sealed_container_is_unhealthy
check "a sealed OpenBao keeps running for a deploy of it" apply_function running_stably "$container"

install_openbao_refills_the_directory() {
    local directory=$work/installed

    mkdir -p "$directory/stale-directory" "$directory.new/policies"
    echo stale >"$directory/stale-directory/stale.hcl"
    echo stale >"$directory/stale.hcl"
    echo old >"$directory/config.hcl"
    echo new >"$directory.new/config.hcl"
    echo policy >"$directory.new/policies/tracker.hcl"

    apply_function install_openbao "$directory" || return 1
    [[ $(cat "$directory/config.hcl") == new && $(cat "$directory/policies/tracker.hcl") == policy ]] &&
        [[ $(find "$directory" -type f | wc -l) -eq 2 && ! -e $directory/stale-directory && ! -e $directory.new ]]
}
check "an upload replaces the files of OpenBao and drops the stale ones" install_openbao_refills_the_directory

bao "" operator init -key-shares="$KEY_SHARES" -key-threshold="$KEY_THRESHOLD" -format=json >"$work/init.json"
root_token=$(json_field root_token <"$work/init.json")
for share in $(seq 0 $((KEY_THRESHOLD - 1))); do
    bao "" operator unseal "$(json_field unseal_keys_b64 "$share" <"$work/init.json")" >/dev/null
done
wait_for_state 0
check "an opened OpenBao is unsealed" secrets_state_is unsealed

configure() {
    docker exec --env BAO_TOKEN="$root_token" --env SERVICE_CIDR="$SERVICE_CIDR" "$container" \
        sh /openbao/setup/configure.sh
}
check "configure.sh configures an empty OpenBao" configure
check "configure.sh can be rerun" configure
audit_is_enabled() {
    grep -q "^stdout/" < <(bao "$root_token" audit list) && grep -q '"type":"response"' < <(docker logs "$container" 2>&1)
}
check "the audit device of config.hcl is enabled" audit_is_enabled

# From stdin, like README.md stores them: an argument would show the value to every process.
store_from_stdin() {
    docker exec --interactive --env BAO_ADDR=http://127.0.0.1:8200 --env BAO_TOKEN="$root_token" \
        "$container" bao kv "$1" secret/tracker - >/dev/null
}
store_from_stdin put <<<'{"DB_PASSWORD": "to-be-changed", "AUTH_SECRET_KEY": "kept"}'
store_from_stdin patch <<<'{"DB_PASSWORD": "of-the-tracker"}'
patch_keeps_the_other_values() {
    [[ $(bao "$root_token" kv get -field=AUTH_SECRET_KEY secret/tracker) == kept ]]
}
check "a patch from stdin keeps the other values" patch_keeps_the_other_values
bao "$root_token" kv put "secret/$OTHER_SERVICE" DB_PASSWORD=of-the-other-service >/dev/null

deployer_token=$(bao "$root_token" token create -role=deployer -field=token 2>"$work/token-warnings")
check "the deployer token gets its whole period" test ! -s "$work/token-warnings"
role_id=$(bao "$deployer_token" read -field=role_id auth/approle/role/tracker/role-id)
first_secret_id=$(bao "$deployer_token" write -force -field=secret_id auth/approle/role/tracker/secret-id)
tracker_token=$(login "$role_id" "$first_secret_id")

read_own_secret() {
    [[ $(from_another_container "$tracker_token" kv get -field=DB_PASSWORD secret/tracker) == of-the-tracker ]]
}
check "the tracker reads its own secrets" read_own_secret
check "the tracker cannot read the secrets of another service" \
    denied from_another_container "$tracker_token" kv get "secret/$OTHER_SERVICE"
check "the tracker cannot change its own secrets" \
    denied from_another_container "$tracker_token" kv put secret/tracker DB_PASSWORD=changed
check "the tracker cannot issue a secret id" \
    denied from_another_container "$tracker_token" write -force auth/approle/role/tracker/secret-id
# docker exec reaches OpenBao from 127.0.0.1, which is outside the network of the services.
refused_outside_the_network() {
    ! "$@" >"$work/refused" 2>&1 && grep -qi "cidr" "$work/refused"
}
check "a secret id logs in from the network of the services alone" \
    refused_outside_the_network bao "" write auth/approle/login role_id="$role_id" secret_id="$first_secret_id"
check "a service token works from the network of the services alone" \
    denied bao "$tracker_token" kv get secret/tracker
check "the deployer cannot read a secret" \
    denied bao "$deployer_token" read secret/data/tracker
check "the deployer cannot change a policy" \
    denied bao "$deployer_token" policy write tracker /openbao/setup/policies/deployer.hcl
check "the deployer cannot create a token" \
    denied bao "$deployer_token" token create -policy=tracker
check "the deployer renews its own token" \
    bao "$deployer_token" token renew
check "the deployer cannot issue a secret id of another service" \
    denied bao "$deployer_token" write -force "auth/approle/role/$OTHER_SERVICE/secret-id"

check "OpenBao answers another container of its network" \
    from_another_container "$root_token" token lookup
check "the deployer token is refused from another container" \
    denied from_another_container "$deployer_token" token lookup

# The role ends the token, and apply.sh warns about that day from a constant of its own.
# shellcheck disable=SC2154
print_token_lifetime() {
    echo "$DEPLOY_TOKEN_LIFETIME_SECONDS"
}
apply_knows_the_lifetime_of_the_token() {
    local of_the_role

    of_the_role=$(bao "$root_token" read -field=token_explicit_max_ttl auth/token/roles/deployer)
    [[ $(apply_function print_token_lifetime) == "$of_the_role" ]]
}
new_deploy_token_raises_no_warning() {
    [[ -z $(apply_function warn_about_deploy_token_end 2>&1) ]]
}
# warn_with_days_left <days>: date is the clock of apply.sh, moved to that long before the end.
# shellcheck disable=SC2154,SC2329
warn_with_days_left() {
    local days=$1

    date() {
        echo $(($(command date +%s) + DEPLOY_TOKEN_LIFETIME_SECONDS - days * 86400))
    }
    warn_about_deploy_token_end
}
# deploy_token_warning_is <days left> <glob of the warning>
# The token is some seconds old, so the days left are rounded down to one less.
# shellcheck disable=SC2053
deploy_token_warning_is() {
    [[ $(apply_function warn_with_days_left "$1" 2>&1) == $2 ]]
}
check "apply.sh knows when the deployer token ends" apply_knows_the_lifetime_of_the_token
check "a deploy does not warn about a new token" new_deploy_token_raises_no_warning
check "a deploy warns about a token that is about to end" deploy_token_warning_is 1 "*ends in 0 days*"
check "a deploy warns from 30 days before the end" deploy_token_warning_is 30 "*ends in 29 days*"
check "a deploy does not warn 31 days before the end" deploy_token_warning_is 31 ""

batch_token() {
    [[ $(from_another_container "$tracker_token" token lookup -field=type) == batch ]]
}
check "a service token is a batch token" batch_token

# The user the credential files of a service must belong to.
# shellcheck disable=SC2329
owner_of_the_image() {
    compose() {
        echo "$IMAGE"
    }
    service_owner any-service
}
service_owner_is_the_user_of_the_image() {
    local owner

    owner=$(apply_function owner_of_the_image) || return 1
    [[ $owner =~ ^[0-9]+:[0-9]+$ && ${owner%:*} == "$(docker run --rm --entrypoint id "$IMAGE" -u)" ]]
}
check "the owner of the credentials is the user of the image" service_owner_is_the_user_of_the_image

# What a deploy does, with the functions it does it with:
# list the secret ids, issue a new one, then destroy the listed ones.
spare_secret_id=$(bao "$deployer_token" write -force -field=secret_id auth/approle/role/tracker/secret-id)
replaced=$(apply_function secret_id_accessors tracker)
second_secret_id=$(bao "$deployer_token" write -force -field=secret_id auth/approle/role/tracker/secret-id)

every_secret_id_is_listed() {
    local accessor count=0

    while IFS= read -r accessor; do
        [[ $accessor =~ $UUID_PATTERN ]] || return 1
        count=$((count + 1))
    done <<<"$replaced"
    ((count == 2))
}
role_without_secret_ids_lists_nothing() {
    local deployer_token=$root_token listing

    listing=$(apply_function secret_id_accessors "$OTHER_SERVICE") && [[ -z $listing ]]
}
refused_listing_is_an_error() {
    ! apply_function secret_id_accessors "$OTHER_SERVICE" >"$work/listing" 2>&1 &&
        grep -q "cannot list the secret ids" "$work/listing" && grep -q "Code: 403" "$work/listing"
}
check "a deploy lists every secret id of the role, one a line" every_secret_id_is_listed
check "a role without secret ids lists nothing" role_without_secret_ids_lists_nothing
check "a listing OpenBao refuses is not an empty one" refused_listing_is_an_error

check "a deploy destroys the listed secret ids" apply_function revoke_secret_ids tracker "$replaced"
secret_id_is_refused() {
    ! login "$role_id" "$1" >"$work/login" 2>&1 && grep -q "invalid role or secret ID" "$work/login"
}
check "a destroyed secret id no longer logs in" secret_id_is_refused "$first_secret_id"
check "every listed secret id is destroyed" secret_id_is_refused "$spare_secret_id"
check "the new secret id logs in" login "$role_id" "$second_secret_id"
only_the_new_secret_id_is_left() {
    [[ $(apply_function secret_id_accessors tracker | wc -l) -eq 1 ]]
}
check "the role keeps the new secret id alone" only_the_new_secret_id_is_left

if ((failures > 0)); then
    die "$failures check(s) failed"
fi
echo "every check passed"
