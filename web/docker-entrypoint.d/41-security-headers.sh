#!/usr/bin/env sh
# Writes the security headers nginx sends (included by nginx.conf in the server and in every
# location that sets its own add_header, since those do not inherit the server's).
#
# The Content-Security-Policy needs the API's origin, which is only known at container start
# (API_BASE_URL, the same value 40-env-config.sh hands the app). Optional:
#   CSP_REPORT_ONLY=true        send Content-Security-Policy-Report-Only instead (try a policy first)
#   CSP_FRAME_ANCESTORS="..."   who may embed the app in a frame (unset = no rule)
#   CSP_EXTRA_CONNECT="..."     more origins the browser may call directly (space separated)
set -eu

out="${SECURITY_HEADERS_FILE:-/etc/nginx/snippets/security-headers.conf}"
mkdir -p "$(dirname "$out")"

api_base="$(printf '%s' "${API_BASE_URL:-}" | sed 's:/*$::')"
api_origin=""
api_ws_origin=""
case "$api_base" in
  http://*|https://*)
    # scheme://host[:port], the path dropped; the WebSocket origin is the same host on ws(s)
    api_origin="$(printf '%s' "$api_base" | sed -E 's#^(https?://[^/]+).*#\1#')"
    api_ws_origin="$(printf '%s' "$api_origin" | sed -E 's#^http#ws#')"
    ;;
esac
# Only plain origin characters reach the header, so a stray quote or semicolon cannot add a rule.
clean() { printf '%s' "$1" | tr -cd "A-Za-z0-9:/.*_' -"; }
api_origin="$(clean "$api_origin")"
api_ws_origin="$(clean "$api_ws_origin")"
extra_connect="$(clean "${CSP_EXTRA_CONNECT:-}")"
frame_ancestors="$(clean "${CSP_FRAME_ANCESTORS:-}")"

# Scripts only from this origin (no inline script, no eval). Styles allow inline: Quasar and the
# canvas views set style attributes at runtime. blob:/data: cover exported files, PDF previews in
# <object>, 3D textures and glTF buffers. WebSockets to this origin are covered by 'self'.
csp="default-src 'self'"
csp="$csp; script-src 'self'"
csp="$csp; style-src 'self' 'unsafe-inline'"
csp="$csp; img-src 'self' data: blob: $api_origin"
csp="$csp; font-src 'self' data:"
csp="$csp; connect-src 'self' data: blob: $api_origin $api_ws_origin $extra_connect"
csp="$csp; media-src 'self' blob:"
csp="$csp; worker-src 'self'"
csp="$csp; manifest-src 'self'"
csp="$csp; object-src blob:"
csp="$csp; frame-src 'self' blob:"
csp="$csp; base-uri 'self'"
csp="$csp; form-action 'self'"
if [ -n "$frame_ancestors" ]; then
  csp="$csp; frame-ancestors $frame_ancestors"
fi
csp="$(printf '%s' "$csp" | tr -s ' ' | sed 's/ ;/;/g')"

header="Content-Security-Policy"
if [ "${CSP_REPORT_ONLY:-false}" = "true" ]; then
  header="Content-Security-Policy-Report-Only"
fi

cat > "$out" <<CONF
add_header $header "$csp" always;
add_header X-Content-Type-Options "nosniff" always;
add_header Referrer-Policy "strict-origin-when-cross-origin" always;
# usb stays allowed: the Brother label printer is driven over WebUSB (StageboxLabelsDialog.vue);
# camera too, for scanning (ScanCapture.vue)
add_header Permissions-Policy "geolocation=(), microphone=(), payment=()" always;
CONF
