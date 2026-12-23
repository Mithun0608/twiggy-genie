# Security deployment notes

## Request size

The API applies `MAX_REQUEST_BODY_BYTES` to declared and streamed HTTP request
bodies. The default is 1 MiB. Set a matching or lower body limit at the public
reverse proxy so oversized traffic is rejected before it consumes application
resources. The ASGI limit remains enabled as a backstop.

## Client IP and trusted proxies

The in-process limiter uses the peer address supplied by the ASGI server and
does not read `X-Forwarded-For`, `Forwarded`, or `X-Real-IP` itself. This avoids
letting clients spoof their rate-limit key. Direct deployments therefore use
the actual connecting client address.

Behind a reverse proxy, configure Uvicorn's `--proxy-headers` and set
`--forwarded-allow-ips` to the exact proxy address or tightly scoped proxy
subnet. For example, use `--forwarded-allow-ips=127.0.0.1` only when the proxy
connects over loopback. Do not set the value to `*` on an internet reachable
listener. Ensure the proxy overwrites incoming forwarding headers instead of
appending untrusted client values. The backend listener should only accept
traffic from that proxy. Once configured, the ASGI peer address used by the
limiter is the server-validated client address.

If these proxy controls are unavailable, rate limits will see the proxy as a
single client and may throttle unrelated users together. They will still avoid
header spoofing.

## Multiple workers and instances

`InProcessRateLimiter` is intended for one API process. Each worker or replica
has independent counters, so adding workers weakens aggregate limits. Keep one
worker per instance while relying on this limiter, or replace its storage with
a shared atomic store before scaling.

A Redis implementation should use a Lua script or another atomic operation to
prune expired events, check the bucket limit, and add the current event as one
transaction. Key by a stable bucket name and the server-validated client IP;
apply a TTL to every key and cap key cardinality. Use Redis authentication,
TLS where traffic crosses hosts, short network timeouts, and a documented
fail-open or fail-closed policy. A suitable key shape is
`rate:<bucket>:<client-ip>` with a sliding-window or token-bucket algorithm.
Do not switch to Redis until deployment runs multiple workers/replicas or
requires consistent limits across restarts.

## Future HttpOnly-cookie migration

The current browser client stores bearer access tokens in `localStorage` and
sends them in the `Authorization` header. This remains vulnerable to token
theft if an XSS flaw is introduced. Migrating to cookies changes the auth
contract and should be a separate compatibility-tested change.

Recommended migration sequence:

1. Add a dedicated session-cookie flow while retaining bearer authentication
   for MCP and existing non-browser clients. Use `HttpOnly`, `Secure` in
   production, `Path=/`, and a narrowly scoped cookie domain (prefer host-only).
2. Choose `SameSite=Lax` for a same-site frontend/API deployment. If the
   frontend and API are cross-site, use `SameSite=None; Secure`, exact CORS
   origins, and `Access-Control-Allow-Credentials: true`; never combine
   credentialed CORS with wildcard origins.
3. Add CSRF protection for state-changing cookie-authenticated requests. Use a
   synchronizer token or a signed double-submit token, require a custom CSRF
   header, and validate `Origin`/`Referer` against an exact allowlist. SameSite
   is defense in depth, not the only CSRF control.
4. Keep `Authorization: Bearer` precedence and behavior stable for MCP. Make
   browser auth select cookie mode only after frontend and backend are deployed
   compatibly. Test login, refresh/expiry, logout/revocation, CORS preflight,
   cross-origin rejection, and CSRF failures in Chromium before retiring
   localStorage bearer support.
5. Clear any old browser token only after a successful cookie session is
   established, and provide a rollback window that does not invalidate users'
   existing valid sessions unexpectedly.

No cookie migration is implemented in this stage.
