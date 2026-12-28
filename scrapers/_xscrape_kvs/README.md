# xscrape KVS family

Shared runtime for the xscrape Stash packages that scrape Kernel Video Sharing
(KVS) tube sites. Each site package carries its YAML, manifest and a thin entry
point; the flashvars parser, HTTP/proxy handling, site tables and Stash
fragment wiring live here.

Supported sites:

- 3Movs
- 4kPorn.XXX
- Analdin
- AveXXX
- BabesTube
- BDSMhole
- CrazyPorn
- Gay0Day
- GayXNow
- HDTube
- inXXX
- Love4Porn
- OK.XXX
- PornGem
- Pornicom
- PornBimbo
- PornID
- PornKut
- PornoReino
- PornTrex
- RAT.XXX
- SexVid
- Sleazy N Easy
- TeenPorn24
- TrahKino
- VikiPorn
- XGroovy
- Xozilla
- XXXi.PORN
- xCafe

## Layout

```text
_xscrape_kvs/
  kvs_scraper.py            site tables, parsers, CLI and Stash dispatch
  yt_dlp_plugins/extractor/ shared yt-dlp extractors for the free video sites
  tests/                    parser, fixture and yt-dlp tests
```

A site package imports the family from its sibling directory:

```python
from kvs_scraper import main_for

sys.exit(main_for("porntrex", package_dir=Path(__file__).resolve().parent))
```

`main_for` supplies the site key when the YAML omits `--site` and points
`--index` at the site package so the manifest's URL patterns are used.

Every entry point accepts the standard explicit Stash form
`--stash <camelCaseOperation>` and reads the JSON fragment from stdin.

## yt-dlp extractors

The family ships one extractor module covering the sites that expose free
media: 4kPorn.XXX, BabesTube, BDSMhole, Analdin, CrazyPorn, Gay0Day, GayXNow, HDTube, inXXX, Love4Porn,
PornBimbo, PornID, PornKut, PornoReino, PornGem, PornTrex, RAT.XXX, SexVid, Sleazy N Easy, TeenPorn24, TrahKino, XGroovy,
Xozilla, inXXX, XXXi.PORN, xCafe and OK.XXX. 3Movs, Pornicom, VikiPorn and AveXXX expose no free stream the
extractor can resolve, so those packages are Stash-only. The installer merges
this tree with the other package extractors into one `xscrape` yt-dlp plugin
package.

Love4Porn and CrazyPorn answer every request with a Cloudflare challenge, so
both the scraper and the extractor fetch pages through a solver (FlareSolverr
by default, or Byparr with `USE_SOLVER=byparr`). 4kPorn.XXX uses `curl_cffi`
Chrome impersonation first and falls back to the solver when the challenge is
not cleared; `KVS_IMPERSONATE` overrides the browser profile. Configure
`KVS_FLARESOLVERR_URL` (or `FLARESOLVERR_URL`) and, optionally,
`KVS_FLARESOLVERR_TIMEOUT_MS` (default 45000). In FlareSolverr mode both
clients reuse named sessions (`KVS_FLARESOLVERR_SESSION`, default `kvs` for
Stash and `kvs-ytdlp` for yt-dlp), rebuilding a dead session once; Byparr is
stateless and uses per-request `X-Proxy-*` headers. Solver cookies are stored
in the shared cookie jar and replayed on the matching proxy route by both the
Stash runtime and the 4kPorn yt-dlp extractor. See
[the solver guide](https://github.com/xeanalyth/xscrape/blob/main/docs/SOLVERS.md) for solver setup and
shared behaviour.

## Settings

All settings are environment variables; no `config.ini` is needed.

- `KVS_PROXY` overrides the standard `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY`
  variables (upper or lower case) for every KVS site.
- If a configured proxy is rejected or serves a Cloudflare challenge, the
  request is retried directly before falling back to FlareSolverr.
- `NO_PROXY` is honoured, and localhost, `127.0.0.1`, `::1`, `10.10.0.0/16`,
  `flaresolverr`, `byparr` and `jellyfin` always bypass the proxy.
- `--proxy` overrides the environment for one run.
- SOCKS proxies are supported through `curl`.

## Tests

```sh
python -m pytest scrapers/_xscrape_kvs/tests -q
```

The per-site package wiring is covered by each site package's own `tests/`
directory.
