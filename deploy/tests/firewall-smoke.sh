#!/usr/bin/env bash
# Loads the real firewall rules into a container and knocks on them from another one:
# only the right order may open port 22, and only for the address that knocked, for a while.
# apply.sh is sourced in a subshell on purpose; its variables of the same names are not these.
# shellcheck disable=SC2031
set -euo pipefail

# Not in ascending order, and close together: a scan of a few ports meets all of them.
readonly KNOCK=(40007 40003 40011 40005)
readonly FOREIGN_PORT=40009
readonly SCAN_FIRST_PORT=40000
readonly SCAN_LAST_PORT=40015
# Without the reset four passes make the four steps, whatever their order.
readonly SCAN_PASSES=4
# Longer than the 5s a step may wait for the next one.
readonly LATE_SECONDS=6
# ssh_allowed keeps an address for 30s; the rest is for a slow runner.
readonly ACCESS_MIN_SECONDS=20
readonly ACCESS_MAX_SECONDS=40
readonly READY_TIMEOUT_SECONDS=30

repo_root=$(cd "$(dirname "$0")/../.." && pwd)
work=$(mktemp -d)
name=tracker-firewall-smoke-$$
readonly image=$name
readonly server=$name-server
readonly client=$name-client
readonly neighbour=$name-neighbour
readonly internet=$name-internet
readonly bridge=$name-bridge
failures=0

cleanup() {
    docker rm --force "$server" "$client" "$neighbour" >/dev/null 2>&1 || true
    docker network rm "$internet" "$bridge" >/dev/null 2>&1 || true
    docker image rm "$image" >/dev/null 2>&1 || true
    rm -rf "$work"
}
trap cleanup EXIT

die() {
    echo "error: $*" >&2
    exit 1
}

prepare_files() {
    mkdir -p "$work/home/tracker/deploy" "$work/check"
    cp -R "$repo_root/deploy/firewall" "$work/home/tracker/deploy/firewall"
    cp "$repo_root/deploy/knock.sh" "$work/check/knock.sh"
    echo "${KNOCK[*]}" >"$work/check/knock"
    cat >"$work/check/net.py" <<'PYTHON'
import socket
import socketserver
import sys
import threading
import time

SSH_PORT = 22
# Open in the same rules and served by the same process: tells a closed port from a dead server.
CONTROL_PORT = 80
BANNER = b"smoke-ssh\n"
TIMEOUT_SECONDS = 2


class Echo(socketserver.StreamRequestHandler):
    def handle(self):
        self.wfile.write(BANNER)
        for line in self.rfile:
            if line == b"bye\n":
                return
            self.wfile.write(b"echo " + line)


class Server(socketserver.ThreadingTCPServer):
    address_family = socket.AF_INET6
    allow_reuse_address = True
    daemon_threads = True

    def server_bind(self):
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()


def serve():
    threading.Thread(target=Server(("::", CONTROL_PORT), Echo).serve_forever).start()
    Server(("::", SSH_PORT), Echo).serve_forever()


def send(address, pause, *ports):
    for port in ports:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.sendto(b".", (address, int(port)))
        time.sleep(float(pause))


def connect(address, port):
    connection = socket.create_connection((address, port), TIMEOUT_SECONDS)
    stream = connection.makefile("rwb")
    if stream.readline() != BANNER:
        raise RuntimeError(f"no banner on port {port}")
    return stream


def ssh_state(address):
    connect(address, CONTROL_PORT)
    try:
        connection = socket.create_connection((address, SSH_PORT), TIMEOUT_SECONDS)
    except TimeoutError:
        connect(address, CONTROL_PORT)
        return "closed"
    if connection.makefile("rb").readline() != BANNER:
        raise RuntimeError("no banner on the ssh port")
    return "open"


# Holds a session until new ones are refused, then prints how long that took and its echo.
def outlive(address, limit):
    session = connect(address, SSH_PORT)
    started = time.monotonic()
    while ssh_state(address) == "open":
        if time.monotonic() - started > float(limit):
            raise RuntimeError(f"ssh is still open after {limit}s")
        time.sleep(1)
    elapsed = int(time.monotonic() - started)
    session.write(b"alive\n")
    session.flush()
    print(elapsed, session.readline().decode().strip())


command, *arguments = sys.argv[1:]
try:
    if command == "serve":
        serve()
    elif command == "send":
        send(*arguments)
    elif command == "state":
        print(ssh_state(*arguments))
    elif command == "outlive":
        outlive(*arguments)
    else:
        raise RuntimeError(f"unknown command {command}")
except (OSError, RuntimeError) as error:
    sys.exit(f"{command} failed: {error!r}")
PYTHON
    chmod -R a+rX "$work"
}

build_image() {
    docker build --quiet --tag "$image" - >/dev/null <<'EOF_DOCKERFILE'
FROM ubuntu:24.04
RUN apt-get -o Acquire::Retries=3 update -qq \
    && apt-get install -yqq --no-install-recommends iproute2 netcat-openbsd nftables python3 >/dev/null 2>&1 \
    && rm -rf /var/lib/apt/lists/*
EOF_DOCKERFILE
}

start_containers() {
    local container

    docker network create --ipv6 "$internet" >/dev/null
    docker network create "$bridge" >/dev/null
    # NET_ADMIN is over the network namespace of the container alone.
    docker run --detach --name "$server" --network "$internet" --cap-add NET_ADMIN \
        --volume "$work/check:/check:ro" "$image" python3 /check/net.py serve >/dev/null
    for container in "$client" "$neighbour"; do
        docker run --detach --name "$container" --network "$internet" \
            --volume "$work/check:/check:ro" "$image" sleep infinity >/dev/null
    done
    docker network connect "$bridge" "$server"
    docker network connect "$bridge" "$client"
}

# address_of <network> [field]
address_of() {
    docker inspect --format "{{(index .NetworkSettings.Networks \"$1\").${2:-IPAddress}}}" "$server"
}

# The rules know the bridges of Docker by name, and in the container the interface is ethN.
name_bridge_interface() {
    local interface

    interface=$(docker exec "$server" ip -oneline -4 addr show | awk -v address="$bridge_address" \
        'index($4, address "/") == 1 { print $2 }')
    [[ -n $interface ]] || die "the server has no interface with the address $bridge_address"
    docker exec "$server" ip link set "$interface" down
    docker exec "$server" ip link set "$interface" name br-smoke
    docker exec "$server" ip link set br-smoke up
}

wait_ready() {
    local address deadline=$((SECONDS + READY_TIMEOUT_SECONDS))

    # Without the rules port 22 is open everywhere: later only they can close it.
    for address in "$server_address" "$server_address6" "$bridge_address"; do
        until [[ $(ssh_state "$client" "$address") == open ]]; do
            ((SECONDS < deadline)) || {
                docker logs "$server" >&2 || true
                die "no ssh on $address before the rules are loaded: $(ssh_state "$client" "$address")"
            }
            sleep 1
        done
    done
}

# apply_function <function of deploy/remote/apply.sh>
# In a subshell: apply.sh has a die of its own.
apply_function() {
    (
        docker_home=$HOME
        export HOME=$work/home
        # shellcheck source=deploy/remote/apply.sh
        . "$repo_root/deploy/remote/apply.sh"
        # docker finds its context there.
        HOME=$docker_home
        # shellcheck disable=SC2329
        sudo() {
            docker exec "$server" "$@"
        }
        # shellcheck disable=SC2034
        knock_ports=("${KNOCK[@]}")
        "$1"
    )
}

# Replaces the table with its sets, so no scenario inherits the knocks of another.
load_rules() {
    docker exec --interactive "$server" nft --file - <"$work/rules.nft" ||
        die "nft did not load the rules"
}

# ssh_state <container> [address]: open, closed or why there is no answer to that.
ssh_state() {
    docker exec "$1" python3 /check/net.py state "${2:-$server_address}" 2>&1 || true
}

send() {
    docker exec "$client" python3 /check/net.py send "$server_address" 0.05 "$@"
}

# knock_and_talk <address>: what the server answers through the ProxyCommand of ssh.
knock_and_talk() {
    printf 'hello\nbye\n' | docker exec --interactive --env TRACKER_KNOCK_FILE=/check/knock "$client" \
        timeout 15 bash /check/knock.sh "$1" 22 2>&1 | xargs
}

is_allowed_on_bridge() {
    local address

    address=$(docker inspect --format \
        "{{(index .NetworkSettings.Networks \"$bridge\").IPAddress}}" "$client")
    docker exec "$server" nft get element inet tracker_firewall ssh_allowed "{ $address }" >/dev/null
}

check() {
    local description=$1 expected=$2 actual=$3

    if [[ $actual == "$expected" ]]; then
        echo "ok: $description"
    else
        echo "FAILED: $description: expected '$expected', got '$actual'" >&2
        failures=$((failures + 1))
    fi
}

# check_knock <open|closed> <description> <ports...>
check_knock() {
    local expected=$1 description=$2
    shift 2

    load_rules
    send "$@"
    check "$description: ssh is $expected" "$expected" "$(ssh_state "$client")"
}

check_orders() {
    local first=${KNOCK[0]} second=${KNOCK[1]} third=${KNOCK[2]} fourth=${KNOCK[3]}
    local pass port
    local -a scan=()

    check_knock open "the right order" "${KNOCK[@]}"
    check_knock closed "the reverse order" "$fourth" "$third" "$second" "$first"
    check_knock closed "two steps swapped" "$first" "$third" "$second" "$fourth"
    check_knock closed "the first step missing" "$second" "$third" "$fourth"
    check_knock closed "the second step missing" "$first" "$third" "$fourth"
    check_knock closed "the third step missing" "$first" "$second" "$fourth"
    check_knock closed "the last step missing" "$first" "$second" "$third"
    check_knock closed "a foreign port after the first step" "$first" "$FOREIGN_PORT" "$second" "$third" "$fourth"
    check_knock closed "a foreign port after the second step" "$first" "$second" "$FOREIGN_PORT" "$third" "$fourth"
    check_knock closed "a foreign port after the third step" "$first" "$second" "$third" "$FOREIGN_PORT" "$fourth"
    check_knock closed "the first port again after the second step" "$first" "$second" "$first" "$third" "$fourth"
    check_knock closed "the first port again after the third step" "$first" "$second" "$third" "$first" "$fourth"
    check_knock open "a knock started over" "$first" "$second" "${KNOCK[@]}"
    check_knock open "HTTP/3 between the steps" "$first" 443 "$second" 443 "$third" 443 "$fourth"

    for ((pass = 0; pass < SCAN_PASSES; pass++)); do
        for ((port = SCAN_FIRST_PORT; port <= SCAN_LAST_PORT; port++)); do
            scan+=("$port")
        done
    done
    check_knock closed "$SCAN_PASSES ascending scans" "${scan[@]}"
}

check_late_step() {
    load_rules
    send "${KNOCK[0]}" "${KNOCK[1]}"
    sleep "$LATE_SECONDS"
    send "${KNOCK[2]}" "${KNOCK[3]}"
    check "a step ${LATE_SECONDS}s late: ssh is closed" closed "$(ssh_state "$client")"
}

check_client_script() {
    local result elapsed answer

    load_rules
    check "without a knock ssh is closed" closed "$(ssh_state "$client")"
    check "without a knock ssh is closed over IPv6" closed "$(ssh_state "$client" "$server_address6")"
    check "knock.sh carries the session" "smoke-ssh echo hello" "$(knock_and_talk "$server_address")"

    # Starts the access anew, so its length is measured from here.
    send "${KNOCK[@]}"
    check "another address stays closed after the knock" closed "$(ssh_state "$neighbour")"
    check "IPv6 stays closed after the knock" closed "$(ssh_state "$client" "$server_address6")"
    result=$(docker exec "$client" python3 /check/net.py outlive "$server_address" "$ACCESS_MAX_SECONDS" 2>&1) || true
    read -r elapsed answer <<<"$result"
    check "an open session outlives the access" "echo alive" "$answer"
    [[ $elapsed =~ ^[0-9]+$ ]] || return 0
    check "the access lasts at least ${ACCESS_MIN_SECONDS}s, it took ${elapsed}s" 1 \
        "$((elapsed >= ACCESS_MIN_SECONDS))"
}

check_bridge() {
    local allowed=no

    load_rules
    docker exec "$client" python3 /check/net.py send "$bridge_address" 0.05 "${KNOCK[@]}"
    ! is_allowed_on_bridge || allowed=yes
    check "a knock through a Docker bridge is counted" yes "$allowed"
    check "a knock through a Docker bridge opens nothing" closed "$(ssh_state "$client" "$bridge_address")"
}

# What verify_stand asks, answered from the listing of the real nft.
check_verification() {
    local verdict=no

    load_rules
    ! apply_function ssh_needs_a_knock || verdict=yes
    check "verify_stand sees that ssh needs a knock" yes "$verdict"

    docker exec "$server" nft insert rule inet tracker_firewall input tcp dport 22 accept
    check "a rule for everyone opens ssh" open "$(ssh_state "$client")"
    verdict=no
    ! apply_function ssh_needs_a_knock || verdict=yes
    check "verify_stand sees that ssh needs no knock" no "$verdict"
}

# The confirmed rules know the knock of the client, the loaded ones another.
check_rollback() {
    docker exec "$server" mkdir -p /etc/tracker
    docker exec --interactive "$server" sh -c 'cat >/etc/tracker/firewall.nft' <"$work/rules.nft"
    sed -E "s/^(define KNOCK_1 = ).*/\\1$FOREIGN_PORT/" "$work/rules.nft" |
        docker exec --interactive "$server" nft --file - || die "nft did not load the rotated rules"
    send "${KNOCK[@]}"
    check "after a rotation the old knock: ssh is closed" closed "$(ssh_state "$client")"
    docker exec --interactive "$server" sh -s <"$repo_root/deploy/firewall/rollback.sh" ||
        die "the rollback failed"
    check "after a rollback without a knock: ssh is closed" closed "$(ssh_state "$client")"
    send "${KNOCK[@]}"
    check "after a rollback the old knock: ssh is open" open "$(ssh_state "$client")"
}

command -v docker >/dev/null || die "docker is required"

prepare_files
apply_function render_firewall >"$work/rules.nft" || die "apply.sh did not render the rules"
build_image
start_containers
server_address=$(address_of "$internet")
server_address6=$(address_of "$internet" GlobalIPv6Address)
bridge_address=$(address_of "$bridge")
[[ -n $server_address && -n $server_address6 && -n $bridge_address ]] || die "the server lacks an address"
name_bridge_interface
wait_ready
check_client_script
check_orders
check_late_step
check_bridge
check_verification
check_rollback

if ((failures > 0)); then
    die "$failures firewall check(s) failed"
fi
echo "every firewall check passed"
