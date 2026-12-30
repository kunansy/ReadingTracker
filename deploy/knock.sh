#!/usr/bin/env bash
# Runs on the client as the ProxyCommand of ssh: knocks on the secret UDP ports, which open port 22
# of the VM to this address, then connects. Self-contained: copy it alone to another computer.
# Needs bash 3.2 or newer. stdout carries the ssh stream, so every message goes to stderr.
set -euo pipefail

readonly KNOCK_DIR="$HOME/.config/tracker"
readonly KNOCK_NEXT_FILE="$KNOCK_DIR/knock.next"
readonly KNOCK_FILE=${TRACKER_KNOCK_FILE:-$KNOCK_DIR/knock}
readonly KNOCK_LENGTH=4
readonly KNOCK_PORT_MIN=10000
readonly PORT_MAX=65535
readonly KNOCK_PAUSE_SECONDS=0.2

usage() {
    cat >&2 <<'EOF'
usage: knock.sh <ipv4> <port>   knock and connect; in ~/.ssh/config:
                                ProxyCommand /path/to/knock.sh %h %p
       knock.sh init            generate a new sequence in ~/.config/tracker/knock.next
       knock.sh check           check the sequence file without connecting

environment:
  TRACKER_KNOCK_FILE   the sequence to knock, ~/.config/tracker/knock by default
EOF
    exit 2
}

die() {
    echo "error: $*" >&2
    exit 1
}

is_ipv4() {
    local octet='(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])'

    [[ $1 =~ ^$octet\.$octet\.$octet\.$octet$ ]]
}

is_port() {
    [[ $1 =~ ^[1-9][0-9]{0,4}$ ]] && (($1 <= PORT_MAX))
}

is_sequence() {
    local port seen=" "

    [[ $1 =~ ^[0-9]{5}(\ [0-9]{5}){$((KNOCK_LENGTH - 1))}$ ]] || return 1
    for port in $1; do
        is_port "$port" && ((port >= KNOCK_PORT_MIN)) || return 1
        [[ $seen != *" $port "* ]] || return 1
        seen+="$port "
    done
}

# No message may quote the file: a broken one still holds most of the secret.
read_sequence() {
    local sequence

    sequence=$(cat "$KNOCK_FILE") || die "cannot read $KNOCK_FILE"
    is_sequence "$sequence" ||
        die "$KNOCK_FILE must hold one line of $KNOCK_LENGTH different ports from $KNOCK_PORT_MIN to $PORT_MAX, separated by single spaces"
    echo "$sequence"
}

random_port() {
    local value

    while true; do
        value=$(od -An -N2 -tu2 /dev/urandom | tr -d '[:space:]') || return 1
        [[ -n $value ]] || return 1
        # Rejected instead of wrapped into the range: a modulo would prefer some ports.
        if ((value >= KNOCK_PORT_MIN)); then
            echo "$value"
            return
        fi
    done
}

is_ascending() {
    local port previous=0

    for port in $1; do
        ((port > previous)) || return 1
        previous=$port
    done
}

random_sequence() {
    local sequence port i

    while true; do
        sequence=
        for ((i = 0; i < KNOCK_LENGTH; i++)); do
            port=$(random_port) || return 1
            sequence+="${sequence:+ }$port"
        done
        # A port scan walks upwards.
        if is_sequence "$sequence" && ! is_ascending "$sequence"; then
            echo "$sequence"
            return
        fi
    done
}

init() {
    local sequence

    [[ ! -e $KNOCK_NEXT_FILE && ! -L $KNOCK_NEXT_FILE ]] ||
        die "$KNOCK_NEXT_FILE exists and may already be on the VM; deploy it, or remove it if it never was"
    sequence=$(random_sequence) || die "cannot read /dev/urandom"
    umask 077
    mkdir -p "$KNOCK_DIR" || die "cannot create $KNOCK_DIR"
    # noclobber: a file created since the check above is not overwritten.
    set -o noclobber
    echo "$sequence" >"$KNOCK_NEXT_FILE" || die "cannot write $KNOCK_NEXT_FILE"
    echo "a new knock sequence is in $KNOCK_NEXT_FILE; it works after 'make deploy-firewall'" >&2
}

knock() {
    local address=$1 sequence=$2 port

    for port in $sequence; do
        # bash names the port in its own error, and on macOS a refused datagram may kill it by SIGPIPE.
        (printf . >"/dev/udp/$address/$port") 2>/dev/null || die "cannot send a knock to $address"
        # Datagrams sent at once may arrive in another order.
        sleep "$KNOCK_PAUSE_SECONDS"
    done
}

connect() {
    local address=$1 port=$2 sequence

    is_ipv4 "$address" || die "'$address' is not an IPv4 address: set HostName to one, only IPv4 can knock"
    is_port "$port" || die "'$port' is not a port"
    command -v nc >/dev/null || die "nc is not installed"
    if [[ -e $KNOCK_FILE || -L $KNOCK_FILE ]]; then
        sequence=$(read_sequence) || exit 1
        knock "$address" "$sequence"
    else
        echo "warning: no $KNOCK_FILE, connecting to $address without a knock" >&2
    fi
    # Without -w: it would cut an idle session.
    exec nc "$address" "$port"
}

case $#:${1:-} in
    1:init) init ;;
    1:check) read_sequence >/dev/null ;;
    2:*) connect "$1" "$2" ;;
    *) usage ;;
esac
