# Copyright 2026 Eures Beta
# SPDX-License-Identifier: AGPL-3.0-only OR GPL-3.0-only

FROM python:3.13-slim-bookworm AS build
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev libpq-dev \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN python -m venv /opt/synapse && /opt/synapse/bin/pip install --no-cache-dir --require-hashes -r requirements.txt \
    && /opt/synapse/bin/pip check

FROM python:3.13-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates nginx-light libpq5 \
    && rm -rf /var/lib/apt/lists/* && useradd --system --uid 10001 --no-create-home tchap
WORKDIR /app
COPY --from=build /opt/synapse /opt/synapse
COPY server.py bootstrap.py nginx.conf ./
USER 10001
RUN /usr/sbin/nginx -t -c /app/nginx.conf && /opt/synapse/bin/python -B -c "import synapse.app.homeserver, psycopg2, s3_storage_provider"
EXPOSE 8080
CMD ["/opt/synapse/bin/python", "-B", "server.py"]
