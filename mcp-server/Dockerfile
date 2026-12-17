FROM python:3.12-slim

WORKDIR /app

# zlib1g, libzstd1, the OpenSSL packages, libc-bin (which brings the matching C library) and the shadow packages are named
# so the patched releases replace the ones the base image ships.
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl zlib1g libzstd1 libssl3t64 openssl openssl-provider-legacy libc-bin passwd login.defs \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Runs as a non-root user: the service holds no credentials, writes nothing to disk and only relays requests.
RUN useradd --system --create-home --home-dir /home/mcp mcp && chown -R mcp:mcp /app
USER mcp

EXPOSE 8100

HEALTHCHECK --interval=10s --timeout=5s --start-period=60s --retries=10 \
    CMD curl -f http://127.0.0.1:8100/health || exit 1

CMD ["python", "server.py"]
