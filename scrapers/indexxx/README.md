# Indexxx scraper

Stash performer metadata scraper and standalone CLI for **indexxx.com**, an
adult-model metadata catalogue.

## Files

| File | Purpose |
| --- | --- |
| `indexxx.yml` | Stash script scraper definition. |
| `indexxx_scraper.py` | Performer parser, search, CLI and Stash protocol. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser and manifest tests. |

## Stash actions

- `performerByURL` — `/m/<slug>` profiles and legacy `/models/<id>/<slug>/`
  URLs that redirect there.
- `performerByName` — resolves the direct `/m/<slug>` profile, then falls back
  to `/search/?query=<name>` model results.
- `performerByFragment` — fetches a model URL or looks up the name.

Performer fields include name, profile URL, image when fetchable, aliases,
gender, birthdate, country, ethnicity, hair/eye colour, height, weight,
measurements, tattoos and piercings. Values come from the site's structured
model tags, the flag badge and the submitted model-info block. Model search
returns exact matches before similar-name results.

## Cloudflare / solver

Indexxx answers direct requests with a Cloudflare challenge on this egress.
The scraper retries a blocked or challenged page through the configured
FlareSolverr/Byparr solver and persists the solved clearance for later
requests. Configure `INDEXXX_FLARESOLVERR_URL` or `FLARESOLVERR_URL`; the
default is `http://flaresolverr:8191/v1`, or `http://byparr:8191/v1` when
`USE_SOLVER=byparr`. A cold solver solve can take longer than Stash's
60-second scraper timeout; a previously stored clearance or an
`INDEXXX_COOKIE` override lets the request run directly.

The model image CDN (`img.indexxx.com`) is also challenge-protected. Final
results embed the image as a data URI when it can be fetched and omit it when
the CDN blocks the request.

## Proxy

`INDEXXX_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY`. SOCKS URLs
are normalised to `socks5h://` / `socks4a://`.

## Tests

```sh
python3 -m pytest -q
```
