# PDF Renderer · Christian Web Developer
#
# Uses Puppeteer's official Chrome-bundled image so we don't have to
# manually wrangle Chrome's many system library dependencies.

FROM ghcr.io/puppeteer/puppeteer:23.0.0

# Puppeteer's image runs as user `pptruser` by default. Switch to root
# briefly to install dependencies, then back.
USER root
WORKDIR /app

# Install dependencies first (better Docker layer caching)
COPY package.json ./
RUN npm install --omit=dev && chown -R pptruser:pptruser /app

# Copy app code
COPY --chown=pptruser:pptruser server.js ./
COPY --chown=pptruser:pptruser templates/ ./templates/
COPY --chown=pptruser:pptruser partials/ ./partials/

# Output directory for rendered PDFs
RUN mkdir -p /data/audits && chown -R pptruser:pptruser /data

USER pptruser

ENV PORT=4000
ENV OUTPUT_DIR=/data/audits
ENV NODE_ENV=production

EXPOSE 4000

CMD ["node", "server.js"]
