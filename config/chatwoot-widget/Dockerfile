# Rebuild only the native widget from the pinned Chatwoot source. Rails, the
# dashboard and all persisted conversations remain upstream components.
FROM chatwoot/chatwoot:v4.19.1 AS upstream

FROM node:24-alpine AS widget
WORKDIR /widget
RUN apk add --no-cache patch && npm install --global pnpm@10.2.0
COPY --from=upstream /app/package.json /app/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile --ignore-scripts
COPY --from=upstream /app/app/javascript ./app/javascript
COPY --from=upstream /app/app/controllers/api/v1/widget/conversations_controller.rb ./app/controllers/api/v1/widget/conversations_controller.rb
COPY --from=upstream /app/theme ./theme
COPY --from=upstream /app/vite.shared.ts /app/vite.lib.config.ts /app/postcss.config.js /app/tailwind.config.js ./
COPY conversation-only.patch lifecycle-controls.patch vite.config.mts ./
RUN patch --batch --fuzz=0 -p1 < conversation-only.patch \
    && patch --batch --fuzz=0 -p1 < lifecycle-controls.patch \
    && rm app/javascript/widget/views/Home.vue \
    && pnpm exec vite build \
    && pnpm exec vite build --config vite.lib.config.ts

FROM upstream
COPY --from=widget /widget/app/javascript/widget /app/app/javascript/widget
COPY --from=widget /widget/app/javascript/sdk /app/app/javascript/sdk
COPY --from=widget /widget/app/javascript/shared/components/FluentIcon/icons.json /app/app/javascript/shared/components/FluentIcon/icons.json
COPY --from=widget /widget/app/controllers/api/v1/widget/conversations_controller.rb /app/app/controllers/api/v1/widget/conversations_controller.rb
COPY --from=widget /widget/public/packs/js /app/public/packs/js
COPY --from=widget /widget/dist/assets /app/public/vite/assets
COPY --from=widget /widget/dist/.vite/manifest.json /tmp/widget-manifest.json
COPY install-manifest.rb /tmp/install-widget-manifest.rb
RUN ruby /tmp/install-widget-manifest.rb \
    && rm /app/app/javascript/widget/views/Home.vue \
    && rm /tmp/widget-manifest.json /tmp/install-widget-manifest.rb
