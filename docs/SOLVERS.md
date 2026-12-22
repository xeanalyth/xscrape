# Solvers: FlareSolverr and Byparr

Some sites in the collection answer automated requests with a Cloudflare
challenge. xscrape can drive either FlareSolverr or
[Byparr](https://github.com/ThePhaseless/Byparr) as the solver backend. Select
it with `USE_SOLVER=flaresolverr` (default; `flaresolver` is accepted as an
alias) or `USE_SOLVER=byparr`; all other solver settings and package variables
keep their existing names. xscrape
handles challenges as follows:

- ordinary scrapers return a usable result when the direct request succeeds;
- several packages retry a blocked or challenge page through a solver API
  (FlareSolverr or Byparr) that drives a browser to clear the challenge and
  returns the solved HTML and cookies;
- the shared cookie store can replay the solved clearance with the solver's
  User-Agent for the same proxy route (see
  [`COOKIES.md`](COOKIES.md)).

FlareSolverr is optional. Without it, packages that need a solver return an
empty result or a documented block instead of failing the whole Stash job.

## Packages that use a solver

| Package | Use |
| --- | --- |
| BoyFriendTV | Age gate/Cloudflare solve; reuses a named session. |
| Classic Retro Sex | Last-resort solve after browser-impersonated requests. |
| CrazyPorn, Love4Porn | Shared KVS runtime; these sites go through the solver because they challenge every request. |
| HQPorner | Challenge fallback for Stash and yt-dlp. |
| Indexxx | Cloudflare challenge solve on model and search pages; replays the stored clearance. |
| Rule34Video | Challenge fallback for Stash. |
| WorldPHQ | Last-resort solve after browser-impersonated requests. |
| xRedWap | Challenge/blocked-response fallback for Stash and yt-dlp. |
| YouSexMe | Search endpoint is Cloudflare-protected; solves the AJAX request. |

Other KVS-family sites can also fall back to the solver when a challenge page is
returned. The disabled SpankBang package has an optional solver fallback too.

With `USE_SOLVER=flaresolverr` (the default), every solver-backed package reuses
a named FlareSolverr session, so a challenge solved on the first request stays
warm for later requests from the same client. The Stash scraper and the yt-dlp
plugin use separate session names by default so a concurrent scrape and
download cannot drive the same browser tab. A session that FlareSolverr
reports as crashed or disconnected is recreated once and the request retried.
Byparr is stateless, so in `byparr` mode sessions are skipped and each solve
opens a fresh browser.

## Docker Compose example

The example below runs Stash and FlareSolverr on one Compose network. Stash
reaches the solver by its service name, `flaresolverr`; a downloader or CLI on
the host can use the loopback port `127.0.0.1:8191` if it needs the solver too.

```yaml
services:
  stash:
    image: stashapp/stash:latest
    container_name: stash
    restart: unless-stopped
    ports:
      - "9999:9999"
    volumes:
      # Stash config, including scrapers/xscrape and the cookie store.
      - ./stash-config:/root/.stash
      # Your media library.
      - /path/to/media:/data
    environment:
      # Default used by xscrape when no package-specific variable is set.
      - FLARESOLVERR_URL=http://flaresolverr:8191/v1
      # Keep the local solver and other LAN services off the external proxy.
      - NO_PROXY=localhost,127.0.0.1,::1,flaresolverr,byparr,jellyfin
      - no_proxy=localhost,127.0.0.1,::1,flaresolverr,byparr,jellyfin
      # Optional external proxy. xscrape forwards the configured proxy to
      # FlareSolverr in each request payload.
      # - HTTPS_PROXY=http://proxy.example:3128
      # - HTTP_PROXY=http://proxy.example:3128
      # - ALL_PROXY=http://proxy.example:3128
    depends_on:
      - flaresolverr

  flaresolverr:
    # Pin the release; check https://github.com/FlareSolverr/FlareSolverr/releases
    # and GET / on the solver for the running version.
    image: ghcr.io/flaresolverr/flaresolverr:v3.5.2
    container_name: flaresolverr
    restart: unless-stopped
    environment:
      # INFO logs the full request body, including any proxy username and
      # password. Use warning in normal operation; debug only while testing.
      - LOG_LEVEL=warning
      - CAPTCHA_SOLVER=none
      - TZ=UTC
      # Optional: skip images, CSS and fonts to reduce memory and solve time.
      # - DISABLE_MEDIA=true
      # Increase on slow hosts or slow challenge pages (default 1 second).
      # - BROWSER_WAIT_TIMEOUT=2
    # Chrome needs more than Docker's default 64 MiB /dev/shm. A small share
    # causes "tab crashed", renderer disconnects and "invalid session id".
    shm_size: 2gb
    # Each named Chrome session keeps its profile under /tmp (~100-130 MiB).
    # A small /tmp tmpfs fills up when two sessions run concurrently and Chrome
    # then reports "tab crashed"; give it room or mount a larger temp volume.
    tmpfs:
      - /tmp:size=1g
    # Only publish on loopback for host-side downloaders. Do not expose this
    # service to the internet: the API has no authentication.
    ports:
      - "127.0.0.1:8191:8191"
    healthcheck:
      test: ["CMD", "curl", "-fsS", "http://127.0.0.1:8191/health"]
      interval: 30s
      timeout: 5s
      retries: 3
      start_period: 20s
```

### Byparr Compose example

To use Byparr instead of FlareSolverr, replace the FlareSolverr service with
Byparr, point the solver endpoint at the Byparr service
(`FLARESOLVERR_URL=http://byparr:8191/v1`), and set `USE_SOLVER=byparr` in both
the Stash and downloader environments:

```yaml
services:
  stash:
    image: stashapp/stash:latest
    container_name: stash
    restart: unless-stopped
    ports:
      - "9999:9999"
    volumes:
      - ./stash-config:/root/.stash
      - /path/to/media:/data
    environment:
      - USE_SOLVER=byparr
      - FLARESOLVERR_URL=http://byparr:8191/v1
      # Keep the local solver and other LAN services off the external proxy.
      - NO_PROXY=localhost,127.0.0.1,::1,flaresolverr,byparr,jellyfin
      - no_proxy=localhost,127.0.0.1,::1,flaresolverr,byparr,jellyfin
      # Optional external proxy. xscrape sends it to Byparr as per-request
      # X-Proxy-Server/X-Proxy-Username/X-Proxy-Password request headers.
      # - HTTPS_PROXY=http://proxy.example:3128
      # - HTTP_PROXY=http://proxy.example:3128
      # - ALL_PROXY=http://proxy.example:3128
    depends_on:
      - byparr

  byparr:
    # Pin the release and get the current tag from
    # https://github.com/ThePhaseless/Byparr/releases.
    image: ghcr.io/thephaseless/byparr:latest
    container_name: byparr
    restart: unless-stopped
    environment:
      # Pin locale and timezone. Without these, proxied requests make an extra
      # lookup through the proxy to derive them from the public IP.
      - BROWSER_LOCALE=en-US
      - BROWSER_TIMEZONE=UTC
    # Chrome needs more than Docker's default 64 MiB /dev/shm.
    shm_size: 2gb
    # Only publish on loopback for host-side downloaders. Proxy credentials
    # travel in plaintext HTTP headers, so never expose this API to the
    # internet; the service has no authentication.
    ports:
      - "127.0.0.1:8191:8191"
    healthcheck:
      test: ["CMD", "curl", "-fsS", "http://127.0.0.1:8191/health"]
      interval: 30s
      timeout: 5s
      retries: 3
      start_period: 20s
```

Start it with:

```sh
docker compose up -d
```

Check that both the solver and Stash are healthy:

```sh
curl -fsS http://127.0.0.1:8191/health
curl -fsS http://127.0.0.1:8191/
docker compose ps
```

`GET /` returns the solver version and the browser User-Agent it will use.
`GET /health` returns `{"status": "ok"}`.

### Installing xscrape into the Stash volume

With the bind mount above, Stash reads its config from `./stash-config`. Install
or update the scrapers and yt-dlp extractors from the repository:

```sh
./install.sh --stash-local ./stash-config \
  --ytdlp-dir ./stash-config/plugins
```

Alternatively, use the package source in Stash's UI
(`https://xeanalyth.github.io/xscrape/main/index.yml`, local path `xscrape`).
In either case the shared package and family packages are installed alongside
the site scrapers.

Restart the Stash container if you added the `FLARESOLVERR_URL` or proxy
environment variables to its service definition, so the new environment is
visible to script scrapers. Reloading the scraper index alone does not update
container environment variables.

For a host-side downloader or yt-dlp CLI, install the extractors with
`tools/install_ytdlp_plugins.py`, set `FLARESOLVERR_URL` to
`http://127.0.0.1:8191/v1`, and keep the loopback port mapping above. If the
downloader runs in another container on the same Compose network, point it at
`http://flaresolverr:8191/v1` instead.

## Configuration

### Solver backend

| Variable | Default | Notes |
| --- | --- | --- |
| `USE_SOLVER` | `flaresolverr` | `flaresolverr` (or alias `flaresolver`) or `byparr`. Unknown values fall back to `flaresolverr`. |

When `USE_SOLVER=byparr`:

- the default endpoint becomes `http://byparr:8191/v1`; `FLARESOLVERR_URL` and
  the package-specific `*_FLARESOLVERR_URL` variables still override it;
- only GET-style `request.get` payloads are sent. Byparr is stateless and does
  not support sessions or `request.post`, so `sessions.*` and POST payloads
  return no result instead of being sent;
- named sessions are skipped, because Byparr opens a fresh browser per request.
  The shared session-locking/cleanup machinery stays inactive in this mode;
- proxy details are removed from the JSON body and sent as per-request
  `X-Proxy-Server`, `X-Proxy-Username` and `X-Proxy-Password` headers instead.
  Byparr silently ignores a FlareSolverr-style JSON `proxy` object.
  `X-Proxy-Username` and `X-Proxy-Password` only apply alongside
  `X-Proxy-Server`; xscrape omits credentials when no proxy server is set.

With `USE_SOLVER=flaresolverr` (the default), named sessions are reused, and
the proxy is passed in the request payload.

FlareSolverr 3.5.2 accepts an authenticated HTTP proxy as a `proxy` object
with `url` (without credentials), `username` and `password`; the inline
credential URL form is reported as `ERR_NO_SUPPORTED_PROXIES`. xscrape keeps the
split-field payload and normalises Chromium solver error pages such as
`ERR_NO_SUPPORTED_PROXIES` or `ERR_PROXY_CONNECTION_FAILED` into solver errors,
so callers see the proxy failure instead of a misleading "challenge not
detected" page.

### Endpoint and timeouts

Every package accepts the shared `FLARESOLVERR_URL`, and most also accept a
package-specific override. The built-in default is
`http://flaresolverr:8191/v1`, which works when Stash and FlareSolverr share a
Docker network.

| Variable | Default | Notes |
| --- | --- | --- |
| `FLARESOLVERR_URL` | `http://flaresolverr:8191/v1` | Shared solver API endpoint. |
| `BOYFRIENDTV_FLARESOLVERR_URL` | falls back to `FLARESOLVERR_URL` | BoyFriendTV override. |
| `CLASSICRETROSEX_FLARESOLVERR_URL` | falls back to `FLARESOLVERR_URL` | Classic Retro Sex override. |
| `HQPORNER_FLARESOLVERR_URL` | falls back to `FLARESOLVERR_URL` | HQPorner override. |
| `KVS_FLARESOLVERR_URL` | falls back to `FLARESOLVERR_URL` | CrazyPorn/Love4Porn and KVS family. |
| `RULE34VIDEO_FLARESOLVERR_URL` | falls back to `FLARESOLVERR_URL` | Rule34Video override. |
| `WORLDPHQ_FLARESOLVERR_URL` | falls back to `FLARESOLVERR_URL` | WorldPHQ override. |
| `XREDWAP_FLARESOLVERR_URL` | falls back to `FLARESOLVERR_URL` | xRedWap override. |
| `YOUSEX_FLARESOLVERR_URL` | falls back to `FLARESOLVERR_URL` | YouSexMe override. |

Per-solve budgets are in milliseconds. Keep the solver budget comfortably
below Stash's 60-second scraper HTTP timeout; a cold solve that starts Chrome
can take much longer than a warm one.

| Variable | Default | Applies to |
| --- | --- | --- |
| `BOYFRIENDTV_FLARESOLVERR_TIMEOUT_MS` | `120000` | BoyFriendTV Stash and yt-dlp solves. |
| `BOYFRIENDTV_FLARESOLVERR_WARM_TIMEOUT_MS` | `150000` | BoyFriendTV session warm-up. |
| `CLASSICRETROSEX_FLARESOLVERR_TIMEOUT_MS` | `25000` | Classic Retro Sex Stash scraper. |
| `HQPORNER_FLARESOLVERR_TIMEOUT_MS` | `20000` | HQPorner Stash scraper (the yt-dlp plugin allows 120 s). |
| `KVS_FLARESOLVERR_TIMEOUT_MS` | `45000` | KVS Stash and yt-dlp solves. |
| `WORLDPHQ_FLARESOLVERR_TIMEOUT_MS` | `25000` | WorldPHQ Stash scraper. |
| `XREDWAP_FLARESOLVERR_TIMEOUT_MS` | `15000` | xRedWap Stash scraper (the yt-dlp plugin allows 60 s). |

Rule34Video (45 s) and YouSexMe (60 s) have fixed solver budgets. See each
package's `README.md` for its full list of variables.

### Named sessions

In FlareSolverr mode all solver-backed packages reuse a named session. The
defaults keep Stash and yt-dlp separate; setting the environment variable
overrides both clients. Byparr ignores these settings.

| Variable | Default | Notes |
| --- | --- | --- |
| `BOYFRIENDTV_FLARESOLVERR_SESSION` | `boyfriendtv` (Stash), `boyfriendtv-ytdlp` (yt-dlp) | BoyFriendTV Stash and yt-dlp. |
| `CLASSICRETROSEX_FLARESOLVERR_SESSION` | `classicretrosex` | Classic Retro Sex Stash scraper. |
| `HQPORNER_FLARESOLVERR_SESSION` | `hqporner` (Stash), `hqporner-ytdlp` (yt-dlp) | HQPorner Stash scraper and yt-dlp plugin. |
| `KVS_FLARESOLVERR_SESSION` | `kvs` (Stash), `kvs-ytdlp` (yt-dlp) | CrazyPorn, Love4Porn and the KVS family. |
| `RULE34VIDEO_FLARESOLVERR_SESSION` | `rule34video` | Rule34Video Stash scraper. |
| `WORLDPHQ_FLARESOLVERR_SESSION` | `worldphq` | WorldPHQ Stash scraper. |
| `XREDWAP_FLARESOLVERR_SESSION` | `xredwap` (Stash), `xredwap-ytdlp` (yt-dlp) | xRedWap Stash scraper and yt-dlp plugin. |
| `YOUSEX_FLARESOLVERR_SESSION` | `yousex` | YouSexMe Stash scraper. |

### Concurrency queue and idle sessions

FlareSolverr starts a Chrome driver for every solve when no session name is
used. Several Stash scrapers, yt-dlp plugins or orchestrator search hints can
otherwise start overlapping solvers at once, which exhausts RAM or `/tmp` and
causes `tab crashed` / `invalid session id`. xscrape serialises solver API
calls through file-lock slots shared by every process that uses the same lock
directory:

- script scrapers import the queue from `xscrape_common.flaresolverr`;
- yt-dlp plugins use the same lock protocol from their extractor plugins;
- the Scrape Orchestrator uses the same slots for its search-hint solves when
  it runs in the same container/user lock directory.

Each solve waits for a free slot, runs while holding it, and releases it on
exit or process termination. A named session also gets a per-session lock so
two requests cannot navigate the same session tab concurrently.

| Variable | Default | Notes |
| --- | --- | --- |
| `FLARESOLVERR_MAX_CONCURRENCY` | `1` | Maximum simultaneous solver requests across processes sharing the lock directory. |
| `FLARESOLVERR_QUEUE_TIMEOUT_MS` | `120000` | Maximum wait for a slot before treating the solver as unavailable. |
| `XSCRAPE_FLARESOLVERR_LOCK_DIR` | `<temp>/xscrape-flaresolverr-<uid>` | Shared lock/state directory. Set the same path for Stash and a host-side downloader only if that directory is visible at the same path in both environments. |
| `FLARESOLVERR_SESSION_IDLE_SECONDS` | `300` | Named sessions idle longer than this are destroyed on a later solver call (closing their browser tab). Set `0` to disable idle cleanup. |

Requests without a session already close their temporary Chrome driver after
each solve. Named sessions stay warm while active; once idle past
`FLARESOLVERR_SESSION_IDLE_SECONDS`, the next solver request from any package
destroys them through `sessions.destroy`, which also releases the browser tab
and profile.

### Proxy behavior

The solver browser does not inherit `HTTP_PROXY`/`HTTPS_PROXY`. xscrape
therefore resolves the proxy for the request (site override, then the standard
proxy environment variables), skips it for `NO_PROXY` hosts, and forwards it to
the solver:

- in `flaresolverr` mode it is sent in the request payload as FlareSolverr's
  `proxy` object;
- in `byparr` mode it is sent as the `X-Proxy-Server`, `X-Proxy-Username` and
  `X-Proxy-Password` HTTP request headers.

The browser that solves the challenge then uses the same egress as the direct
requests. The API call to the solver itself is always made directly and must
bypass the external proxy, so include `flaresolverr` and `byparr` (plus any
hostname you use for them) in `NO_PROXY` on the Stash and downloader
containers.

FlareSolverr receives credentials in the request body. Because its INFO logging
prints the whole body, keep `LOG_LEVEL=warning` unless you are actively
debugging and can protect the logs. Byparr receives proxy credentials in
plaintext HTTP request headers, so keep Byparr on loopback or a private
container network and never publish it to the internet.

### Solver container settings

FlareSolverr settings:

| Variable | Default | Notes |
| --- | --- | --- |
| `LOG_LEVEL` | `info` | Use `warning` normally; `info` logs proxy credentials. `debug` is very verbose. |
| `CAPTCHA_SOLVER` | `none` | Upstream currently ships no working automatic CAPTCHA solver; leave `none`. |
| `DISABLE_MEDIA` | `false` | Block images, CSS and fonts to reduce load. |
| `BROWSER_WAIT_TIMEOUT` | `1` | Seconds to wait for expected page state; raise on slow hosts. |
| `TZ` | `UTC` | Log and browser timezone. |
| `LANG` | none | Browser language, for example `en_GB`. |

Byparr settings:

| Variable | Default | Notes |
| --- | --- | --- |
| `BROWSER_LOCALE` | none | Pin the browser locale, for example `en-US`. Without it a proxied request looks up the public IP through the proxy to derive the locale. |
| `BROWSER_TIMEZONE` | none | Pin the browser timezone, for example `UTC`. Without it a proxied request looks up the public IP through the proxy to derive the timezone. |

Pinning `BROWSER_LOCALE` and `BROWSER_TIMEZONE` avoids an extra public-IP lookup
through the proxy on every request, which adds latency and can fail when the
egress is slow or blocked.

The solver has no authentication. Keep it on a private Docker network or bound
to loopback; never publish port 8191 to the internet. Because Byparr carries
proxy credentials in plaintext request headers, plain loopback or a private
Docker network is strongly preferred over exposing it beyond the host.

### Clearance replay

When a Stash script scraper gets a successful solver response, the shared cookie
store saves the solver cookies together with the solver's User-Agent and a key
for the proxy egress. Later requests for the same host replay the cookies only
when the proxy matches and use the solver's User-Agent. An explicit
`<SITE>_COOKIES` override still wins. Failed solves and responses without a
User-Agent are not stored. The store lives under `XSCRAPE_COOKIE_DIR` (default
`_xscrape_shared/.state/cookies/` on the Stash config volume); see
[`COOKIES.md`](COOKIES.md).

## Troubleshooting

- **`tab crashed`, `invalid session id`, `session deleted because of page
  crash`, `cannot connect to chrome`** — Chrome ran out of shared memory, disk
  space or was killed. Set `shm_size: 2gb` (or `docker run --shm-size=2g`), give
  the container enough RAM, and avoid sending many concurrent solves. Each
  named session keeps a Chrome profile under `/tmp` of roughly 100–130 MiB;
  if `/tmp` is a small tmpfs (for example `size=256M`), two concurrent sessions
  fill it and both tabs crash. Mount a larger `/tmp` (for example
  `--tmpfs /tmp:size=1g`) or point `TMPDIR` at a persistent volume. Setting
  `DISABLE_MEDIA=true` also reduces memory and bandwidth.
- **Solves time out after 15–25 seconds** — cold solves can take 30–120 seconds
  on some sites. Raise the package timeout where the Stash 60-second limit
  allows it, and for BoyFriendTV run `--warm <url>` after a solver restart to
  establish its session. If solves time out repeatedly after earlier crashes,
  restart the solver container.
- **`ERR_TUNNEL_CONNECTION_FAILED` or "your IP is banned"** — the solver cannot
  reach the site through the forwarded proxy or egress. In Byparr mode check
  that proxy details are sent as `X-Proxy-Server`/`X-Proxy-Username`/
  `X-Proxy-Password` headers (Byparr ignores a JSON `proxy` body and ignores
  username/password headers without `X-Proxy-Server`). This is a route or IP
  ban problem, not a solver configuration problem; change the proxy/egress and
  retry.
- **Byparr solves are slow or proxy-dependent** — pin `BROWSER_LOCALE` and
  `BROWSER_TIMEZONE` in the Byparr container so proxied requests do not look up
  the public IP through the proxy to derive them on every solve.
- **Solver works from the host but not from Stash** — inside a container
  `localhost` is the Stash container itself. Use the Compose service name
  (`http://flaresolverr:8191/v1` or `http://byparr:8191/v1`) on the shared
  network, or the host's address only if it is reachable from the container.
- **Proxy credentials appear in solver logs** — `LOG_LEVEL=info` logs the
  complete request body. Switch to `warning`, rotate any credentials that were
  written to old logs, and restrict access to the log volume.
- **Package still returns an empty result** — check `GET /` on the solver for
  its version and User-Agent, then run a direct `POST /v1` request with the
  same URL and proxy payload to separate a site challenge block from a scraper
  parsing issue.
