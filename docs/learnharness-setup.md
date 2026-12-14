# LearnHarness next to Drift

Drift uses [LearnHarness](https://github.com/amosblomqvist/learnharness) (AGPL-3.0) for planning and
teaching: "Plan with LearnHarness" on a subject page, "Learn with LearnHarness" / "Practise" in a
topic panel. LearnHarness runs unmodified as its own service; Drift talks to it over HTTP and
never contains its code. The image is built from `deploy/learnharness/`.

LearnHarness has **no login of its own**. On the internet it must only be reachable through the
access gate described below.

## How the pieces fit

```
browser ──► lh.example.com ──► Traefik ──forward-auth──► Drift  GET /api/lh/gate
                                  │                         (Drift session? → 204, else redirect)
                                  └──► LearnHarness container (:3000, /data volume)
Drift server ──► lh.example.com (header X-Drift-Service) ──► same gate ──► LearnHarness API
```

- First visit: the gate sends the browser to `study…/api/lh/handoff`. Drift (where the browser is
  logged in, or logs in now) redirects back to `lh…/__drift_gate?t=<one-time token>`. The gate
  answers that request with a redirect plus an HttpOnly cookie for the LearnHarness host.
- The cookie is an encrypted reference to the Drift session: logging out of Drift locks
  LearnHarness again. One-time tokens expire after two minutes and work once.
- Drift's own server calls (create session, read the plan map) carry a service header derived
  from `SECRET_KEY`.

## 1. LearnHarness app in Coolify

New resource → Application → the Drift repository (same deploy key) →

| Setting | Value |
|---|---|
| Build pack | Dockerfile |
| Base directory | `/deploy/learnharness` |
| Port | `3000` |
| Domain | `https://lh.example.com` |
| Persistent storage | volume → `/data` (sessions, settings, knowledge graph) |
| Course PDFs | *Persistent storage → Directory mount*: source `/var/lib/docker/volumes/<drift-app-uuid>-learning-data/_data/uploads`, destination `/drift-docs` (Drift's uploads only; not the rest of Drift's `/data`) |
| Health check | leave Coolify's off; the image has its own `HEALTHCHECK` |

Environment variables (runtime):

| Variable | Value |
|---|---|
| `CLAUDE_CODE_OAUTH_TOKEN` | output of `claude setup-token` (one line). Mark as secret. |
| `LH_ALLOWED_HOSTS` | `lh.example.com` (LearnHarness refuses other host names) |

## 2. The access gate (Traefik labels)

Traefik must reach Drift's gate over the **internal** Docker network: through the public URL the
entrypoint strips the `X-Forwarded-Uri`/`-Host` headers the gate needs (they come from an untrusted
client there). So give the Drift app a fixed network alias (*Drift app → Configuration → Network
aliases*: `drift-app`) and set `PUBLIC_URL` on Drift (below).

In the LearnHarness app → *Configuration → Container labels*, add the middleware and append it to
the router Coolify generated for the domain (no `gzip` here: it buffers LearnHarness's live streams):

```
traefik.http.middlewares.drift-gate.forwardauth.address=http://drift-app:8000/api/lh/gate
traefik.http.middlewares.drift-gate.forwardauth.trustForwardHeader=true
traefik.http.routers.<https-router-name>.middlewares=drift-gate
```

Redeploy, then check: opening `https://lh.example.com` in a private window must land on Drift's
login, and `curl -i https://lh.example.com/api/chats` must answer `401`.

## 3. Drift

Set on the Drift app and redeploy:

| Variable | Value |
|---|---|
| `LEARNHARNESS_URL` | `https://lh.example.com` |
| `PUBLIC_URL` | `https://study.example.com` (Drift's own address, for the gate's redirect to the login) |
| `LEARNHARNESS_API_URL` | optional; another address for Drift's server calls |
| `LEARNHARNESS_DOCS_DIR` | `/drift-docs` once the uploads are mounted there: sessions then name the subject's PDFs by path so LearnHarness can read them (otherwise only their titles) |

Without `LEARNHARNESS_URL` the LearnHarness buttons do not appear.

**File access.** LearnHarness's read tools are read-only by construction, and the mounted files
belong to Drift's user, so LearnHarness (user 1001) cannot change them. The seeded settings limit
LearnHarness's file access to `/drift-docs` (*Settings → Agent → Tools → File access*); a data
volume created before that setting existed keeps its old settings until changed there.

## Local development

Run the image (or LearnHarness itself) on `http://127.0.0.1:3100` and start Drift with
`LEARNHARNESS_URL=http://127.0.0.1:3100`. IP addresses are allowed by LearnHarness without
`LH_ALLOWED_HOSTS`, and locally there is no gate.

```bash
docker build -t drift-learnharness:local deploy/learnharness
docker run -d --name lh -p 127.0.0.1:3100:3000 -e CLAUDE_CODE_OAUTH_TOKEN=... -v lh-data:/data drift-learnharness:local
```

## Updating LearnHarness

LearnHarness moves fast. The release is pinned (`LH_VERSION` in the Dockerfile, also
`CLAUDE_CODE_VERSION`); bump it deliberately, rebuild, and check that a plan session still ends with
a map that Drift can import (`/api/chats/:id` → `tree`).
