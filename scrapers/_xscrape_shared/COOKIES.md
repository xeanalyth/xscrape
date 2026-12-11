# Shared cookie store

Stash starts a fresh Python process for every script-scraper call, so a cookie
a site sets while answering one request would normally be gone before the next
scrape. `xscrape_common.cookies` keeps a small JSON jar on the Stash config
volume and shares it across every xscrape script scraper.

## Priority

When a scraper builds a request it uses the first of:

1. an explicit `--cookies` value passed to the scraper;
2. `<SITE>_COOKIE` or `<SITE>_COOKIES` from the environment;
3. a cookie previously stored for the requested domain;
4. cookies the current response just set.

Response cookies are merged back into the store after every request, so a
self-issued session token survives the process exit and is reused by the next
scrape.

## Location and permissions

The default directory is `_xscrape_shared/.state/cookies/` in the deployed
tree, which lives on the mounted Stash config volume and survives container
updates. Override it with:

```sh
export XSCRAPE_COOKIE_DIR=/some/writable/path
```

The directory is created `0700`, the jar and the Netscape export are written
`0600` and replaced atomically. The path is gitignored; never commit a jar.

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `XSCRAPE_COOKIE_DIR` | `_xscrape_shared/.state/cookies` | Store directory |
| `XSCRAPE_COOKIE_TTL_DAYS` | `30` | Lifetime for imported/session cookies that have no server expiry |

Site-specific overrides keep their existing names, for example
`IXXX_COOKIE`, `RULE34VIDEO_COOKIES` and `BOYFRIENDTV_COOKIES`. They accept a
`Cookie:` header (`name=value; name2=value2`), a Netscape `cookies.txt` path or
a browser-extension JSON export. The first matching variable wins, and a new
value replaces the stored one.

## Harvesting rules

Ordinary `Set-Cookie` values are persisted. Challenge cookies that an anti-bot
service binds to the egress IP and User-Agent (`cf_clearance`, `__cf_bm`,
`cf_chl_*`, `__ddg*`, `datadome`) are **not** harvested from ordinary
responses, because reusing a stale clearance after a proxy or browser-profile
change only produces confusing failures. Paste those through the site's
environment override, or let a configured solver (FlareSolverr) import the
cookies it solved.

## Solver clearance replay

When a FlareSolverr request succeeds, the script scrapers store the solution's
cookies with the solver's exact `User-Agent` and an egress key derived from the
proxy that solved the challenge. The next request for the same host checks that
record before contacting the site:

- the stored `Cookie` header (including `cf_clearance`) is replayed only when
  the current proxy matches the egress that solved it;
- the request uses the solver's `User-Agent`, not the scraper's default;
- an explicit `<SITE>_COOKIES` override still wins, and a failed or
  User-Agent-less solve stores nothing.

This keeps the lightweight direct path working after one solve without leaking
a clearance into a different egress. Solver-bound entries are hidden from
`header()` and omitted from the Netscape export, so yt-dlp does not replay
them from a different route. Use the yt-dlp extractor's own solver fallback
when it needs a clearance.

## yt-dlp handoff

`CookieStore.cookiefile()` exports the live jar as a standard Netscape cookie
file and returns its path. Pass that path to yt-dlp as `--cookies` so a
download uses the same session as the metadata scrape.

## Scope

The store is shared by Stash script scrapers. The local downloader daemon runs
in a different filesystem namespace, so it does not see the jar unless both
runtimes are pointed at a shared `XSCRAPE_COOKIE_DIR`.
