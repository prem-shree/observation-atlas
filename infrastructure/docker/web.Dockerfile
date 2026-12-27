FROM node:22-slim AS build
COPY infrastructure/docker/certs/ /certs/
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY apps/web/package.json apps/web/package-lock.json ./
# Optional extra certificates, as in python.Dockerfile
RUN cat /certs/*.crt > /certs/all.pem 2>/dev/null || true; \
    if [ -s /certs/all.pem ]; then export NODE_EXTRA_CA_CERTS=/certs/all.pem; fi; npm ci --no-audit --no-fund --loglevel=error
COPY apps/web/ ./
ARG API_URL=http://api:8000
ENV API_URL=$API_URL
RUN npm run build

FROM node:22-slim
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
COPY --from=build /app/public ./public
USER node
CMD ["node", "server.js"]
