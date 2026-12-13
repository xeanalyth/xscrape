# xscrape Aylo family

Shared runtime for the xscrape Stash packages that scrape Aylo-network sites
through the Aylo catalogue API. Site packages carry only their YAML and a thin
entry point; API access, token handling, URL rewriting, studio-name fixes and
dispatch live here.

Supported sites:

- BangBros
- Brazzers
- Czech Hunter
- Gay Wire
- LetsDoeIt
- Mofos
- MyPervyFamily
- Reality Kings
- SexyHub
- TouchMyWife
- Why Not Bi

## Layout

```text
_xscrape_aylo/
  xscrape_aylo.py    shared dispatch and Stash protocol handling
  aylo_api.py        catalogue client, token cache, API parsing and search
  aylo_http.py       proxy-aware requests, logging and Stash GraphQL calls
  aylo_sites.py      per-site domains, URL preparation and post-processing
  aylo_util.py       dependency-free helpers (dig, slugify, query cleanup)
```

A site package imports the family from its sibling directory:

```python
from xscrape_aylo import main_for

sys.exit(main_for("brazzers"))
```

Every entry point accepts the standard explicit Stash form
`--stash <camelCaseOperation>` and reads the JSON fragment from stdin.

## Dependencies

The family is self-contained. It does not import the community `AyloAPI`
helper, does not need the community scrapers directory on `sys.path`, and does
not use `py_common`. The only third-party runtime dependency is `requests`,
which the xscrape installer already provides. When `curl_cffi` is available it
is used to retry a blocked homepage or API request with browser
impersonation.

Per-domain instance tokens are cached in `.state/aylo_tokens.json` beside these
modules and refreshed from the site homepage when they are stale. The cache is
merged under a file lock, written atomically with `0600` permissions, and its
location can be changed with `XSCRAPE_AYLO_TOKEN_FILE`.

## Settings

All settings are environment variables; no `config.ini` is needed.

| Variable | Default | Effect |
| --- | --- | --- |
| `AYLO_USER_AGENT` | a current desktop Chrome UA | User agent for API and page requests |
| `AYLO_TIMEOUT` | `15` | Per-request timeout in seconds |
| `AYLO_MINIMUM_SIMILARITY` | `0.75` | Minimum search match ratio for URL-less fragments |
| `AYLO_LIMIT_IMAGE_SIZE` | `true` | Keep the resized image when the original exceeds 10 MiB |
| `AYLO_SCRAPE_MARKERS` | `false` | Add scene markers when a fragment has a Stash scene id |
| `AYLO_DEBUG` | `false` | Save the latest API response to `api_response.json` |
| `XSCRAPE_AYLO_TOKEN_FILE` | `.state/aylo_tokens.json` | Token cache path |
| `AYLO_PROXY` | — | Proxy for all Aylo requests |
| `<SITE>_PROXY` | — | Proxy for one site, for example `BRAZZERS_PROXY` |

The standard `HTTPS_PROXY`, `HTTP_PROXY` and `ALL_PROXY` variables (upper or
lower case) are honoured next, and `NO_PROXY` bypasses the proxy. `requests`
handles the proxy itself, so no scraper needs to shell out to `curl`.

## URL handling

Aylo's API returns canonical `brand.com/scene/<id>/<slug>` links, but several
brands use different public routes. The site rules translate those links:

| Site | Public route / fix |
| --- | --- |
| BangBros | `/video/`; Sex Selector and Virtual Porn keep their own hosts |
| Brazzers | `/video/` and `/pornstar/`; VR releases use `brazzersvr.com` |
| Czech Hunter | `bigstr.com` links map to Czech Hunter, Debt Dandy or Dirty Scout |
| Gay Wire | `gaywire.com`, with Guy Selector on its own host |
| LetsDoeIt | DoeGirls links redirect to LetsDoeIt |
| Mofos | `mofos.com`, except I Know That Girl |
| MyPervyFamily | legacy `/en/video/` links redirect to the current id |
| Reality Kings | `realitykings.com`, except Look At Her Now |
| SexyHub | `sexyhub.com` lookups reuse the Dane Jones token; performers use `/modelprofile/` |
| TouchMyWife | legacy `/en/video/` links redirect to the current id |
| Why Not Bi | flattens the API's "WhyNotBy" parent and filters Men results |

Only URLs on the site's own Aylo domains are read from a fragment, so numeric
IDs on unrelated metadata sites are not fetched as Aylo scenes.
