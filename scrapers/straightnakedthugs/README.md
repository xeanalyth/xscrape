# Straight Naked Thugs scraper

Stash performer metadata scraper and standalone CLI for
**straightnakedthugs.com**.

## Files

| File | Purpose |
| --- | --- |
| `straightnakedthugs.yml` | Stash script scraper definition. |
| `straightnakedthugs_scraper.py` | Performer parser, CLI and Stash protocol. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser and manifest tests. |

## Stash actions

- `performerByURL` — `/models/<slug>` profiles (query tracking parameters are
  ignored and the canonical URL is returned).
- `performerByName` — resolves the canonical `/models/<slug>` page directly.
- `performerByFragment` — fetches a model URL or looks up the name.

Performer fields include name, profile URL, image, gender, details, hair and
eye colour, height, weight, ethnicity, country, circumcision status, tattoos,
piercings and birthdate when present. The site stores the biography and a
profile field list (age, body, cut/uncut, dick size, hair, height, orientation,
sexual positions, pubic, race) in the page's `__NEXT_DATA__` payload; mapped
values populate Stash fields and the remaining profile facts are appended to
`details`. Final results embed the profile image as a data URI.

The tour exposes only performer profiles for this package; full scenes are
members-only, so no scene actions or yt-dlp extractor are shipped.

## Proxy

`STRAIGHTNAKEDTHUGS_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY`.
SOCKS URLs are normalised to `socks5h://` / `socks4a://`.

## Tests

```sh
python3 -m pytest -q
```
