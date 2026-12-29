# Node SSR image: builds the JS bundles at image-build time and
# ships them, so a fresh host needs no manual bundle pre-build.
#
# Build context is the repo root (see deploy/docker-compose.otzar.yml).
# The runtime stage carries the production node_modules (the server
# bundle treats them as webpack externals), the built bundles, and
# the webpack stats files Django's webpack-loader reads. On start,
# deploy/node/entrypoint.sh syncs bundles into the shared
# js-bundles volume (web mounts it read-only for collectstatic) and
# stats into the checkout's node/ directory, then execs the SSR
# server from the synced bundle.

FROM node:20-bookworm AS builder
WORKDIR /app

# Dependencies first for layer caching. Scripts are skipped:
# husky's prepare hook needs a git checkout the image does not
# have, and patch-package (postinstall) currently has no patches
# to apply. If a patches/ directory is ever added, copy it here
# and run `npx patch-package` after npm ci.
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts

COPY . .
RUN npm run build-prod && npm prune --omit=dev --ignore-scripts

FROM node:20-bookworm
WORKDIR /app

COPY --from=builder /app/node_modules /opt/opensefer/node_modules
COPY --from=builder /app/static/bundles /opt/opensefer-dist/bundles
COPY --from=builder /app/node/webpack-stats.client.json \
    /app/node/webpack-stats.sefaria.json \
    /app/node/webpack-stats.linker.v3.json \
    /opt/opensefer-dist/stats/
COPY deploy/node/entrypoint.sh /usr/local/bin/opensefer-node-entrypoint
RUN chmod +x /usr/local/bin/opensefer-node-entrypoint

# The server bundle resolves its externals from the shipped
# production node_modules, wherever the bundle itself is synced.
ENV NODE_PATH=/opt/opensefer/node_modules
ENV NODEJS_PORT=4040

ENTRYPOINT ["/usr/local/bin/opensefer-node-entrypoint"]
