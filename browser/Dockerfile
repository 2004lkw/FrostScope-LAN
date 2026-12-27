FROM node:24-bookworm-slim
LABEL org.opencontainers.image.source="https://github.com/2004lkw/FrostScope-LAN"
RUN apt-get update && apt-get install -y --no-install-recommends chromium fonts-liberation fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /run/frostscope && touch /run/frostscope/.volume \
    && chown -R 10001:10001 /run/frostscope
WORKDIR /opt/renderer
COPY package*.json ./
RUN npm ci --omit=dev --ignore-scripts --no-audit --no-fund && npm cache clean --force
COPY render.js release.js capture.mjs ./
ENV HOME=/tmp
USER 10001:10001
CMD ["node", "render.js"]
