#!/usr/bin/env bash
# Starts deploy/nginx in a container next to a stub backend and checks how requests are routed.
set -euo pipefail

readonly NGINX_IMAGE=nginx:1.31
readonly UPSTREAM_IMAGE=python:3.13-alpine
readonly CURL_IMAGE=curlimages/curl:8.11.1
readonly LOGIN_URL=https://kunansy.ru/api/v1/auth/login
readonly AUTH_LOG=/var/log/nginx/kunansy.auth.log
# More than the burst of the login zone lets through at once.
readonly LOGIN_FLOOD_REQUESTS=12
readonly READY_TIMEOUT_SECONDS=30
readonly FAIL2BAN_FILTER_DIR=deploy/system/etc/fail2ban/filter.d
# Source addresses of the IPv6 login checks: the first two share a /64.
readonly IPV6_FLOODER=2001:db8:0:1::1
readonly IPV6_SAME_PREFIX=2001:db8:0:1::2
readonly IPV6_OTHER_PREFIX=2001:db8:0:2::1

repo_root=$(cd "$(dirname "$0")/../.." && pwd)
work=$(mktemp -d)
nginx_container=tracker-nginx-smoke-$$
upstream_container=$nginx_container-upstream
curl_container=$nginx_container-curl
failures=0

cleanup() {
    docker rm --force "$curl_container" "$upstream_container" "$nginx_container" >/dev/null 2>&1 || true
    rm -rf "$work"
}
trap cleanup EXIT

die() {
    echo "error: $*" >&2
    exit 1
}

prepare_files() {
    mkdir -p "$work/cert" "$work/frontend/assets"
    openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=kunansy.ru \
        -keyout "$work/cert/privkey.pem" -out "$work/cert/fullchain.pem" 2>/dev/null

    echo '<html>smoke index</html>' >"$work/frontend/index.html"
    echo '{"name": "smoke manifest"}' >"$work/frontend/manifest.webmanifest"
    echo 'console.log("smoke");' >"$work/frontend/assets/app.js"
    gzip -9 --keep "$work/frontend/assets/app.js"
    # Only the name matters: nginx serves the .br as it is.
    cp "$work/frontend/assets/app.js.gz" "$work/frontend/assets/app.js.br"
    chmod -R a+rX "$work"
}

start_containers() {
    docker run --detach --name "$nginx_container" \
        --volume "$repo_root/deploy/nginx/nginx.conf:/etc/nginx/nginx.conf:ro" \
        --volume "$repo_root/deploy/nginx/conf.d:/etc/nginx/conf.d:ro" \
        --volume "$repo_root/deploy/nginx/include:/etc/nginx/include:ro" \
        --volume "$work/cert:/etc/letsencrypt/live/kunansy.ru:ro" \
        --volume "$work/frontend:/srv/tracker/frontend/current:ro" \
        "$NGINX_IMAGE" >/dev/null

    # NET_ADMIN: the IPv6 login checks add their source addresses to the shared loopback.
    docker run --detach --name "$upstream_container" --network "container:$nginx_container" \
        --cap-add NET_ADMIN "$UPSTREAM_IMAGE" python3 -c '
from http.server import BaseHTTPRequestHandler, HTTPServer

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = f"upstream {self.path}".encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        body = f"upstream POST {self.path}".encode()
        self.send_response(401)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

HTTPServer(("127.0.0.1", 8001), Handler).serve_forever()
' >/dev/null

    docker run --detach --name "$curl_container" --network "container:$nginx_container" \
        --entrypoint sleep "$CURL_IMAGE" infinity >/dev/null
}

site_curl() {
    docker exec "$curl_container" curl --silent --insecure --max-time 5 \
        --resolve kunansy.ru:443:127.0.0.1 --resolve kunansy.ru:80:127.0.0.1 "$@"
}

plain_curl() {
    docker exec "$curl_container" curl --silent --insecure --max-time 5 "$@"
}

wait_ready() {
    local deadline=$((SECONDS + READY_TIMEOUT_SECONDS))

    until site_curl --output /dev/null https://kunansy.ru/robots.txt &&
        docker exec "$curl_container" curl --silent --output /dev/null http://127.0.0.1:8001/; do
        ((SECONDS < deadline)) || {
            docker logs "$nginx_container" >&2 || true
            die "nginx or the stub backend did not start in ${READY_TIMEOUT_SECONDS}s"
        }
        sleep 1
    done
}

check() {
    local name=$1 expected=$2 actual=$3

    if [[ $actual == *"$expected"* ]]; then
        echo "ok   $name"
    else
        echo "FAIL $name: expected '$expected' in '$actual'" >&2
        failures=$((failures + 1))
    fi
}

check_absent() {
    local name=$1 unexpected=$2 actual=$3

    if [[ $actual == *"$unexpected"* ]]; then
        echo "FAIL $name: unexpected '$unexpected' in '$actual'" >&2
        failures=$((failures + 1))
    else
        echo "ok   $name"
    fi
}

asset_headers() {
    site_curl "$@" --dump-header - --output /dev/null https://kunansy.ru/assets/app.js | tr '[:upper:]' '[:lower:]'
}

headers_of() {
    local url=$1
    shift
    site_curl "$@" --dump-header - --output /dev/null "$url" | tr '[:upper:]' '[:lower:]'
}

# The server-level headers reach a location only through add_header_inherit merge.
check_security_headers() {
    local where=$1 headers

    headers=$(headers_of "$2")
    check "$where has HSTS" "strict-transport-security: max-age=63072000; includesubdomains" "$headers"
    check "$where isolates its window" "cross-origin-opener-policy: same-origin" "$headers"
    check "$where refuses foreign embedding" "cross-origin-resource-policy: same-origin" "$headers"
    check "$where forbids type sniffing" "x-content-type-options: nosniff" "$headers"
    check "$where forbids foreign framing" "x-frame-options: sameorigin" "$headers"
    check "$where has a referrer policy" "referrer-policy: strict-origin-when-cross-origin" "$headers"
    check "$where has a permissions policy" "permissions-policy: camera=(), microphone=(), geolocation=()" "$headers"
}

status_of() {
    site_curl --output /dev/null --write-out '%{http_code}' "$@"
}

login_statuses() {
    local attempt

    for ((attempt = 0; attempt < LOGIN_FLOOD_REQUESTS; attempt++)); do
        status_of --request POST "$LOGIN_URL"
        echo
    done
}

auth_log() {
    docker exec "$nginx_container" cat "$AUTH_LOG"
}

add_ipv6_sources() {
    local address

    for address in "$IPV6_FLOODER" "$IPV6_SAME_PREFIX" "$IPV6_OTHER_PREFIX"; do
        docker exec "$upstream_container" ip -6 addr add "$address/128" dev lo
    done
}

ipv6_login_status() {
    plain_curl --interface "$1" --resolve 'kunansy.ru:443:[::1]' \
        --output /dev/null --write-out '%{http_code}' --request POST "$LOGIN_URL"
}

ipv6_login_flood() {
    local attempt

    for ((attempt = 0; attempt < LOGIN_FLOOD_REQUESTS; attempt++)); do
        ipv6_login_status "$IPV6_FLOODER"
        echo
    done
}

# Runs the real fail2ban filter over the auth log the checks above wrote.
fail2ban_summary() {
    auth_log >"$work/auth.log"
    docker run --rm \
        --volume "$work/auth.log:/check/auth.log:ro" \
        --volume "$repo_root/$FAIL2BAN_FILTER_DIR:/check/filter.d:ro" \
        "$UPSTREAM_IMAGE" sh -c \
        'apk add --no-cache --quiet fail2ban && fail2ban-regex /check/auth.log /check/filter.d/tracker-login.conf' |
        grep '^Lines:'
}

check_fail2ban_filter() {
    local refused limited summary

    refused=$(auth_log | grep -c ' 401$' || true)
    limited=$(auth_log | grep -c ' 429$' || true)
    ((refused > 0 && limited > 0)) || die "the auth log has no 401 or no 429 line to check fail2ban with"
    summary=$(fail2ban_summary) || die "fail2ban-regex printed no summary"
    check "fail2ban matches every refused login" " $refused matched" "$summary"
    check "fail2ban skips rate limited logins" " $limited missed" "$summary"
}

run_checks() {
    local csp statuses

    check "nginx asks for no credentials" 200 "$(status_of https://kunansy.ru/)"
    check "robots.txt is served" "Disallow: /" "$(site_curl https://kunansy.ru/robots.txt)"
    check "root serves the index" "smoke index" "$(site_curl https://kunansy.ru/)"
    check "client route serves the index" "smoke index" "$(site_curl https://kunansy.ru/notes/1)"
    check "api is proxied" "upstream /api/v1/x" "$(site_curl https://kunansy.ru/api/v1/x)"
    check "docs are proxied" "upstream /docs" "$(site_curl https://kunansy.ru/docs)"
    check "links graph is proxied" "upstream /api/v1/notes/links-network" \
        "$(site_curl 'https://kunansy.ru/api/v1/notes/links-network?note_id=1')"
    check "login is proxied" "upstream POST /api/v1/auth/login" "$(site_curl --request POST "$LOGIN_URL")"
    check "refused login is in the auth log" "] 401" "$(auth_log)"
    check_absent "auth log has no field of the request" "auth/login" "$(auth_log)"
    statuses=$(login_statuses)
    check "login flood is rate limited" 429 "$statuses"
    check "rate limited login is in the auth log" "] 429" "$(auth_log)"
    check_absent "other api requests stay out of the auth log" "] 200" "$(auth_log)"
    add_ipv6_sources
    check "IPv6 login flood is rate limited" 429 "$(ipv6_login_flood)"
    check "IPv6 login limit covers the whole /64" 429 "$(ipv6_login_status "$IPV6_SAME_PREFIX")"
    check "IPv6 login limit spares another /64" 401 "$(ipv6_login_status "$IPV6_OTHER_PREFIX")"
    check_fail2ban_filter
    check "missing asset is 404" 404 "$(status_of https://kunansy.ru/assets/missing.js)"
    check "brotli asset is served as br" "content-encoding: br" "$(asset_headers --header 'Accept-Encoding: br')"
    check "gzip asset is served as gzip" "content-encoding: gzip" "$(asset_headers --header 'Accept-Encoding: gzip')"
    check_absent "asset is served as it is without Accept-Encoding" "content-encoding" "$(asset_headers)"
    check "asset keeps its type" "content-type: application/javascript" "$(asset_headers --header 'Accept-Encoding: br')"
    check "web manifest has its type" "content-type: application/manifest+json" \
        "$(site_curl --dump-header - --output /dev/null https://kunansy.ru/manifest.webmanifest | tr '[:upper:]' '[:lower:]')"
    check "asset is cached for a year" "cache-control: public, max-age=31536000, immutable" "$(asset_headers)"
    check "index is revalidated" "cache-control: no-cache" "$(headers_of https://kunansy.ru/)"
    check_security_headers "index" https://kunansy.ru/
    check_security_headers "asset" https://kunansy.ru/assets/app.js
    check_security_headers "api" https://kunansy.ru/api/v1/x
    check_security_headers "links graph" 'https://kunansy.ru/api/v1/notes/links-network?note_id=1'
    # The frontend is same-origin, so no other origin is invited to read the API.
    check_absent "api sends no CORS headers" "access-control-" \
        "$(headers_of https://kunansy.ru/api/v1/x --header 'Origin: https://other.example')"
    check_absent "login sends no CORS headers" "access-control-" \
        "$(site_curl --request POST --header 'Origin: https://other.example' --dump-header - --output /dev/null "$LOGIN_URL" | tr '[:upper:]' '[:lower:]')"
    check "preflight reaches the backend instead of being answered by nginx" 501 \
        "$(status_of --request OPTIONS --header 'Origin: https://other.example' https://kunansy.ru/api/v1/x)"
    check "dot files are 404" 404 "$(status_of https://kunansy.ru/.git/config)"

    check "http redirects to https" "location: https://kunansy.ru/notes/1" \
        "$(site_curl --dump-header - --output /dev/null http://kunansy.ru/notes/1 | tr '[:upper:]' '[:lower:]')"
    # 444 closes the connection without a response, which curl reports as status 000.
    check "foreign Host gets no response" 000 \
        "$(plain_curl --output /dev/null --write-out '%{http_code}' http://127.0.0.1/ || true)"
    check "foreign Host gets no response over IPv6" 000 \
        "$(plain_curl --output /dev/null --write-out '%{http_code}' 'http://[::1]/' || true)"
    check "foreign Host gets no TLS handshake" 000 \
        "$(plain_curl --output /dev/null --write-out '%{http_code}' https://127.0.0.1/ || true)"
    check "TLS 1.2 gets no handshake" 000 \
        "$(site_curl --tls-max 1.2 --output /dev/null --write-out '%{http_code}' https://kunansy.ru/robots.txt || true)"
    check "the handshake takes the post-quantum hybrid group" "X25519MLKEM768" \
        "$(docker exec "$nginx_container" openssl s_client -connect 127.0.0.1:443 -servername kunansy.ru \
            -brief </dev/null 2>&1 | grep -i 'group' || true)"
    check "a client without the hybrid group still connects" "Disallow: /" \
        "$(site_curl --curves X25519 https://kunansy.ru/robots.txt)"
    check "site answers over IPv6" "Disallow: /" \
        "$(plain_curl --resolve 'kunansy.ru:443:[::1]' https://kunansy.ru/robots.txt)"

    csp=$(site_curl --dump-header - --output /dev/null https://kunansy.ru/ | grep -i '^content-security-policy:' || true)
    check "index has a CSP" "default-src 'self';" "$csp"
    check "index lets frontend 312 load its styles" \
        "style-src 'self' 'unsafe-inline' https://stackpath.bootstrapcdn.com https://fonts.googleapis.com " "$csp"
    check "index lets frontend 312 load its fonts" "font-src 'self' https://fonts.gstatic.com " "$csp"
    check "links graph has its own CSP" "default-src 'none'" \
        "$(site_curl --dump-header - --output /dev/null 'https://kunansy.ru/api/v1/notes/links-network?note_id=1')"
    check "index lets the notes graph of frontend 312 run its scripts" \
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com;" "$csp"
    check "index lets the notes graph of frontend 312 load its styles" \
        "https://fonts.googleapis.com https://cdn.jsdelivr.net https://cdnjs.cloudflare.com; font-src" "$csp"
}

command -v docker >/dev/null || die "docker is required"
command -v openssl >/dev/null || die "openssl is required"

prepare_files
start_containers
docker exec "$nginx_container" nginx -t
wait_ready
run_checks

if ((failures > 0)); then
    die "$failures nginx check(s) failed"
fi
echo "every nginx check passed"
