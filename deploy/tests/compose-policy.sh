#!/usr/bin/env bash
# Checks docker-compose.yml against .claude/rules/infrastructure-security.md, then breaks a copy
# of it in every way the rules forbid: a check that passes a broken copy is itself broken.
# Needs docker compose and jq, but no docker daemon.
set -euo pipefail

repo_root=$(cd "$(dirname "$0")/../.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
readonly config=$work/config.json
# What the VM leaves to these services: 5918 MB without the 256 MB of the abstinence container.
readonly MEMORY_MB=5632
# As compose prints it: without the symbolic links of the path.
project=$(cd "$work" && pwd -P)
failures=0

# The services without a user take it from their image: a rollback of the tracker runs under the
# user of the older one. The Dockerfile is checked below, the others by deploy-verify.
# shellcheck disable=SC2016
readonly POLICY='
def problems($name):
    (.cap_drop // [] | index("ALL") | not) as $keeps_capabilities
    | (.user // "" | tostring | split(":")[0] // "") as $user
    | if $keeps_capabilities then "does not drop every capability" else empty end,
      if (.cap_add // []) != [] then "adds a capability" else empty end,
      if (.security_opt // [] | any(. == "no-new-privileges:true" or . == "no-new-privileges")) then empty
          else "runs without no-new-privileges" end,
      if (.security_opt // [] | any(test("unconfined"))) then "runs unconfined" else empty end,
      if (.mem_limit // 0 | tonumber) > 0 then empty else "has no memory limit" end,
      if (.pids_limit // 0) > 0 then empty else "has no process limit" end,
      if ($user | test("^[1-9][0-9]*$") and . != "1000")
          or ($user == "" and ($name | IN("tracker-app", "tracker-backup", "tracker-secrets"))) then empty
          else "names no user id without rights on the VM" end,
      if .privileged then "is privileged" else empty end,
      if (.devices // []) != [] then "gets a device" else empty end,
      if [.network_mode, .pid, .ipc, .uts, .userns_mode, .cgroup] | any(. == "host")
          then "shares a namespace of the host" else empty end,
      (.ports // [] | .[] | select(.host_ip != "127.0.0.1") | "publishes \(.target) outside 127.0.0.1"),
      (.volumes // [] | .[] | select(.type == "bind")
          | (.source | ltrimstr($project)) as $source
          | select($source != "/data"
              and (($source | IN("/deploy/openbao", "/run/tracker-secrets/tracker")) and .read_only | not))
          | "mounts \($source) of the host");
(.services | to_entries[] | .key as $name | .value | (problems($name) | "\($name) \(.)"),
    (if $name == "tracker-secrets" and ((.ports // []) != [] or (.networks | keys) != ["tracker-secrets-net"])
        then "tracker-secrets leaves its internal network" else empty end)),
(([.services[].mem_limit // 0 | tonumber] | add / 1048576) as $total
    | if $total > $memory then "the memory limits add up to \($total) MB of \($memory)" else empty end)
'

# problems_of <config>
problems_of() {
    jq --raw-output --arg project "$project" --argjson memory "$MEMORY_MB" "$POLICY" "$1"
}

check() {
    local description=$1
    shift

    if "$@"; then
        echo "ok: $description"
    else
        echo "FAILED: $description" >&2
        failures=$((failures + 1))
    fi
}

# keeps_policy: no output, but only of a jq that ran.
keeps_policy() {
    local problems

    problems=$(problems_of "$config") || return 1
    [[ -z $problems ]] || {
        echo "$problems" >&2
        return 1
    }
}

# refuses <jq edit> <expected problem>
refuses() {
    local problems

    jq "$1" "$config" >"$work/broken.json"
    problems=$(problems_of "$work/broken.json") || return 1
    grep -qxF -- "$2" <<<"$problems"
}

# Both files are secret on the VM; compose only needs them to exist.
cp "$repo_root/docker-compose.yml" "$work/docker-compose.yml"
cp "$repo_root/env.template" "$work/.env"
cp "$repo_root/env.backup.template" "$work/.env.backup"
docker compose --project-directory "$project" --file "$project/docker-compose.yml" \
    --env-file "$work/.env" --env-file "$repo_root/deploy/versions.env" \
    --profile database-upgrade config --format json >"$config"

check "docker-compose.yml keeps the security rules" keeps_policy
check "the profile of the database upgrade is checked too" jq --exit-status '.services | has("tracker-db-next") or error("no such service")' "$config"

check "a kept capability is refused" refuses 'del(.services["tracker-db"].cap_drop)' \
    "tracker-db does not drop every capability"
check "an added capability is refused" refuses '.services["tracker-db"].cap_add = ["CHOWN"]' \
    "tracker-db adds a capability"
check "a missing no-new-privileges is refused" refuses 'del(.services["tracker-db"].security_opt)' \
    "tracker-db runs without no-new-privileges"
check "an unconfined profile is refused" refuses '.services["tracker-db"].security_opt += ["seccomp:unconfined"]' \
    "tracker-db runs unconfined"
check "a missing memory limit is refused" refuses 'del(.services["tracker-db"].mem_limit)' \
    "tracker-db has no memory limit"
check "a missing process limit is refused" refuses 'del(.services["tracker-db"].pids_limit)' \
    "tracker-db has no process limit"
for user in 0:0 root 1000:1000; do
    check "the user $user is refused" refuses ".services[\"tracker-db\"].user = \"$user\"" \
        "tracker-db names no user id without rights on the VM"
done
check "an image left to choose its user is refused" refuses 'del(.services["tracker-search"].user)' \
    "tracker-search names no user id without rights on the VM"
check "the image of the tracker has a user id without rights on the VM" \
    grep -q "useradd --uid 10001 " "$repo_root/Dockerfile"
check "limits above the memory of the VM are refused" refuses '.services["tracker-db"].mem_limit = "1610612736"' \
    "the memory limits add up to 5888 MB of 5632"
check "a privileged container is refused" refuses '.services["tracker-db"].privileged = true' \
    "tracker-db is privileged"
check "a device is refused" refuses '.services["tracker-db"].devices = [{"source": "/dev/kvm"}]' \
    "tracker-db gets a device"
check "the host network is refused" refuses '.services["tracker-db"].network_mode = "host"' \
    "tracker-db shares a namespace of the host"
check "a public port is refused" refuses '.services["tracker-db"].ports[0].host_ip = "0.0.0.0"' \
    "tracker-db publishes 5432 outside 127.0.0.1"
check "a port without an address is refused" refuses 'del(.services["tracker-db"].ports[0].host_ip)' \
    "tracker-db publishes 5432 outside 127.0.0.1"
for path in /var/run/docker.sock / /etc /home/ubuntu/.ssh /run/tracker-secrets /run/tracker-secrets/tracker; do
    check "a mount of $path is refused" \
        refuses ".services[\"tracker-db\"].volumes += [{\"type\": \"bind\", \"source\": \"$path\"}]" \
        "tracker-db mounts $path of the host"
done
check "a published port of OpenBao is refused" \
    refuses '.services["tracker-secrets"].ports = [{"target": 8200, "host_ip": "127.0.0.1"}]' \
    "tracker-secrets leaves its internal network"

if ((failures > 0)); then
    echo "error: $failures check(s) failed" >&2
    exit 1
fi
echo "every check passed"
