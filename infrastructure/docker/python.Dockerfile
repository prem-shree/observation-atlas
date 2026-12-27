# API and ingestion worker share one image; compose picks the command.
FROM python:3.13-slim AS build
# Optional: certificates of a TLS-inspecting proxy go in infrastructure/docker/certs/*.crt
COPY infrastructure/docker/certs/ /usr/local/share/ca-certificates/extra/
RUN update-ca-certificates
ENV SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt PIP_CERT=/etc/ssl/certs/ca-certificates.crt PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /src
RUN python -m venv /venv
COPY requirements.lock ./
RUN /venv/bin/pip install -q -r requirements.lock
COPY pyproject.toml ./
COPY packages/core packages/core
COPY workers/ingestion workers/ingestion
COPY apps/api apps/api
RUN /venv/bin/pip install -q --no-deps .

FROM python:3.13-slim
RUN useradd --system --uid 10001 atlas
COPY --from=build /venv /venv
COPY --from=build /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt
COPY database /app/database
ENV PATH=/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt \
    MIGRATIONS_DIR=/app/database/migrations SEEDS_DIR=/app/database/seeds
WORKDIR /app
USER atlas
CMD ["uvicorn", "atlas_api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-server-header"]
