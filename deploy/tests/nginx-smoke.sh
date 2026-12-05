#!/usr/bin/env bash
# Starts deploy/nginx in a container next to a stub backend and checks how requests are routed.
set -euo pipefail

readonly NGINX_IMAGE=nginx:1.31
readonly UPSTREAM_IMAGE=python:3.13-alpine
readonly CURL_IMAGE=curlimages/curl:8.11.1
readonly AUTH_USER=smoke
readonly AUTH_PASSWORD=smoke-password
readonly READY_TIMEOUT_SECONDS=30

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
    printf '%s:%s\n' "$AUTH_USER" "$(openssl passwd -apr1 "$AUTH_PASSWORD")" >"$work/htpasswd"

    echo '<html>smoke index</html>' >"$work/frontend/index.html"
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
        --volume "$work/htpasswd:/etc/nginx/.htpasswd:ro" \
        --volume "$work/cert:/etc/letsencrypt/live/kunansy.ru:ro" \
        --volume "$work/frontend:/srv/tracker/frontend/current:ro" \
        "$NGINX_IMAGE" >/dev/null

    docker run --detach --name "$upstream_container" --network "container:$nginx_container" \
        "$UPSTREAM_IMAGE" python3 -c '
from http.server import BaseHTTPRequestHandler, HTTPServer

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = f"upstream {self.path}".encode()
        self.send_response(200)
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
    authed "$@" --dump-header - --output /dev/null https://kunansy.ru/assets/app.js | tr '[:upper:]' '[:lower:]'
}

authed() {
    site_curl --user "$AUTH_USER:$AUTH_PASSWORD" "$@"
}

status_of() {
    authed --output /dev/null --write-out '%{http_code}' "$@"
}

run_checks() {
    local csp

    check "no credentials is 401" 401 \
        "$(site_curl --output /dev/null --write-out '%{http_code}' https://kunansy.ru/)"
    check "robots.txt needs no credentials" "Disallow: /" "$(site_curl https://kunansy.ru/robots.txt)"
    check "root serves the index" "smoke index" "$(authed https://kunansy.ru/)"
    check "client route serves the index" "smoke index" "$(authed https://kunansy.ru/notes/1)"
    check "api is proxied" "upstream /api/v1/x" "$(authed https://kunansy.ru/api/v1/x)"
    check "docs are proxied" "upstream /docs" "$(authed https://kunansy.ru/docs)"
    check "links graph is proxied" "upstream /api/v1/notes/links-network" \
        "$(authed 'https://kunansy.ru/api/v1/notes/links-network?note_id=1')"
    check "missing asset is 404" 404 "$(status_of https://kunansy.ru/assets/missing.js)"
    check "brotli asset is served as br" "content-encoding: br" "$(asset_headers --header 'Accept-Encoding: br')"
    check "gzip asset is served as gzip" "content-encoding: gzip" "$(asset_headers --header 'Accept-Encoding: gzip')"
    check_absent "asset is served as it is without Accept-Encoding" "content-encoding" "$(asset_headers)"
    check "asset keeps its type" "content-type: application/javascript" "$(asset_headers --header 'Accept-Encoding: br')"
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
    check "site answers over IPv6" "Disallow: /" \
        "$(plain_curl --resolve 'kunansy.ru:443:[::1]' https://kunansy.ru/robots.txt)"

    csp=$(authed --dump-header - --output /dev/null https://kunansy.ru/ | grep -i '^content-security-policy:' || true)
    check "index has a CSP" "default-src 'self';" "$csp"
    check "links graph has its own CSP" "default-src 'none'" \
        "$(authed --dump-header - --output /dev/null 'https://kunansy.ru/api/v1/notes/links-network?note_id=1')"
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
