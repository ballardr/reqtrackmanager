---
sidebar_position: 6
---

# Deploying for remote clients (Copilot Studio, etc.)

A cloud service like Microsoft Copilot Studio needs a publicly reachable HTTPS address, not `localhost`. A reverse proxy terminates TLS and forwards to the server, the same pattern used for the REST API itself (see [Installation & Deployment → TLS, reverse proxy, and same-origin deployment](../../installation-deployment/tls-and-reverse-proxy.md)).

```mermaid
flowchart LR
    Client["AI client"] -->|"HTTPS, bearer token"| Proxy["Reverse proxy (TLS)"]
    Proxy -->|"HTTP + X-Forwarded-For / -Proto"| MCP["mcp-server :8100"]
    MCP -->|"same bearer token"| API["backend :8000"]
```

`/mcp` and `/mcp/` are the same endpoint and are answered directly. The server never redirects a request, so a client cannot be sent to a plain `http://` address with its token.

## A host name of its own (recommended)

The sign-in page (`/login`) and the endpoint are at the root of one origin, so they work together:

```nginx
server {
    listen 443 ssl;
    listen [::]:443 ssl;
    server_name mcp.example.com;
    # ssl_certificate / ssl_certificate_key as for the rest of the site

    location / {
        proxy_pass http://mcp-server:8100;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        # Streamable HTTP keeps a connection open for server-initiated messages.
        proxy_buffering off;
        proxy_read_timeout 3600s;
    }
}
```

The MCP address is `https://mcp.example.com/mcp`.

## The endpoint on a path of an existing host

Only the endpoint is exposed; people sign in on the host above, or create a token in the application. The `proxy_pass` has no path, so the request path reaches the server unchanged:

```nginx
location ~ ^/mcp/?$ {
    proxy_pass http://mcp-server:8100;
    # the same proxy_http_version, proxy_set_header, proxy_buffering and proxy_read_timeout lines as above
}
```

The MCP address is `https://my.website.com/mcp`.

## Settings

| Variable | Default | Meaning |
| --- | --- | --- |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | The proxy addresses (comma-separated addresses or networks) whose `X-Forwarded-For` and `X-Forwarded-Proto` the server believes. List the proxy's address on the Compose network; any other peer cannot set the scheme or the client address. The backend reads the same variable |
| `MCP_SERVER_PUBLIC_URL` | `http://localhost:8100` | The address a browser uses for this server, such as `https://mcp.example.com`. The sign-in page shows `<address>/mcp` as the endpoint to configure |
| `MCP_BIND_ADDRESS` | `127.0.0.1` | The host address port 8100 is published on. Set `0.0.0.0` (or `::`) only for a proxy on another host, and then limit the port to that proxy with a firewall |

**Always put this behind TLS in production.** The bearer token travels in a plain HTTP header, exactly like every other authenticated request this app makes, and is only as safe as the transport it rides over. Port 8100 speaks plain HTTP and must not be reachable from the internet directly.

## Where this fits

See [Setting up Microsoft Copilot Studio](./setting-up-microsoft-copilot-studio.md) for the client-side configuration once this is exposed, and [Installation & Deployment → TLS, reverse proxy, and same-origin deployment](../../installation-deployment/tls-and-reverse-proxy.md) for the rest of the reverse-proxy setup this reuses.
