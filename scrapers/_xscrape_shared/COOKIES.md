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
proxy that solved the challenge. A later solve for the same site and egress
replaces the previous solver cookies, including across parent/subdomain cookie
domains. The next request for the same host checks that record before
contacting the site:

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

## Sharing cookies with yt-dlp

yt-dlp cannot read the JSON jar; its `--cookies` option needs a Netscape cookie
file. Two things bridge the runtimes: `CookieStore.cookiefile()`, which writes
`cookies.txt` next to the jar and returns its path, and
`builder/cookies.py export`, which copies that file wherever you point it.

```sh
# Export the jar as a Netscape file (defaults to <store>/cookies.txt).
python3 builder/cookies.py export --output /somewhere/cookies.txt

# Use the same session for a download.
yt-dlp --cookies /somewhere/cookies.txt '<scene url>'
```

Solver-bound entries are omitted from the export, so yt-dlp never replays a
challenge clearance from a different egress; the extractor's own FlareSolverr
fallback re-solves instead.

### Mounting one shared cookies file

It is tempting to bind-mount a single `cookies.txt` into both runtimes, but
that file cannot safely be the shared source of truth:

- yt-dlp rewrites the file in place on exit whenever `--cookies` is set — even
  when extraction fails — truncating first rather than writing a temp file and
  renaming it, and it takes no lock. A crash or a concurrent reader can see a
  partial file, and a concurrent writer can lose updates.
- The Netscape format has no fields for the egress and solver User-Agent that
  challenge cookies are bound to, so solver clearances cannot live in it
  without a second metadata file.
- A read-only mount is not an option: yt-dlp still tries to save and raises
  `PermissionError`.

Mount the *directory* instead and keep `cookies.json` authoritative: expose
`cookies.txt` from it for yt-dlp, and seed yt-dlp's updates back when they
matter. If the downloader runs as the same user, sharing `XSCRAPE_COOKIE_DIR`
gives both runtimes the same directory without sharing a writable file.

`CookieStore.cookiefile()` is not called automatically, so `cookies.txt` is
only as fresh as the last export. Run the export before a download that needs
the metadata scrape's session, and re-export after the scrape refreshes it.

### Same user, shared store directory

When Stash and the downloader run as the same UID, point both at one directory
and let the jar and export live there:

```sh
# Both runtimes:
export XSCRAPE_COOKIE_DIR=/shared/xscrape-cookies
```

Then pass the exported file to yt-dlp:

```sh
yt-dlp --cookies "$XSCRAPE_COOKIE_DIR/cookies.txt" '<scene url>'
```

### Different users or namespaces

The store hardens the directory to `0700` and files to `0600` on every write, so
a second user cannot read the jar in place and `chmod` does not stick. Export
from the runtime that owns the store to a path the downloader can read — for
example, run `builder/cookies.py export` inside the Stash container to a
bind-mounted directory owned by the downloader user — then point yt-dlp at that
copy. Grant read access only to the downloader user (matching owner, group or
an ACL); the exported file contains session credentials, so do not make it
world-readable, commit it or publish it.

### Returning cookies to the store

yt-dlp writes `Set-Cookie` values back into the file given to `--cookies`. To
merge them into the shared jar, seed the Netscape file; `seed` accepts a
`cookies.txt` path as well as a header or browser JSON export:

```sh
python3 builder/cookies.py seed --url '<site url>' --cookie /somewhere/cookies.txt
```

A seeded value replaces the stored one for that domain, so run the seed after
the download and before the next metadata scrape. There is no automatic
two-way sync: the jar only reaches yt-dlp through an export, and yt-dlp's file
only reaches the jar through a seed.

## Scope

The store is shared by Stash script scrapers. The yt-dlp extractor plugins run
in the downloader's own process and cannot import `xscrape_common`, so the
Netscape export and seed above are the supported bridge between the two
runtimes.

