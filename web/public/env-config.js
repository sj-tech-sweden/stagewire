// Runtime settings for the web app. In the Docker image this file is replaced when the container
// starts (docker-entrypoint.d/40-env-config.sh writes API_BASE_URL into it). This default only
// exists so dev and local builds serve the script that index.html loads instead of a 404; with no
// value set, the app falls back to the build-time API_BASE_URL (src/utils/runtime-config.js).
window.__APP_CONFIG__ = window.__APP_CONFIG__ || {}
