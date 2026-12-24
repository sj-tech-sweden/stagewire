# The build stages run on the builder's own platform ($BUILDPLATFORM): their output is static files,
# so a multi-arch image (amd64 + arm64) only needs the final nginx stage per platform, not an
# emulated npm build.
FROM --platform=$BUILDPLATFORM node:26-slim AS base
WORKDIR /app
ENV NODE_ENV=development

FROM base AS deps
# `npm ci` installs exactly package-lock.json, so an image runs the versions CI tested (`npm install`
# without the lock resolved whatever was newest on the day of the build).
# .npmrc too (legacy-peer-deps): without it `npm ci` here checks peers more strictly than CI and
# Renovate, which write the lockfile with it, and refuses a lockfile they made
COPY package.json package-lock.json .npmrc ./
# the label printer library is patched (patch-package on postinstall): the patches must be here
COPY patches ./patches
RUN npm ci
# PWA mode (service worker build tools) has its own package.json; installed here so the build
# step does not install it on every source change
COPY src-pwa/package.json src-pwa/package-lock.json ./src-pwa/
RUN cd src-pwa && npm ci

FROM deps AS dev
COPY . .
EXPOSE 9010
CMD ["npx", "quasar", "dev", "-p", "9010", "-H", "0.0.0.0"]

FROM deps AS build
COPY . .
RUN npm run build

FROM nginx:alpine AS production
COPY --from=build /app/dist/pwa /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY docker-entrypoint.d/40-env-config.sh /docker-entrypoint.d/40-env-config.sh
COPY docker-entrypoint.d/41-security-headers.sh /docker-entrypoint.d/41-security-headers.sh
RUN chmod +x /docker-entrypoint.d/40-env-config.sh /docker-entrypoint.d/41-security-headers.sh
EXPOSE 80
