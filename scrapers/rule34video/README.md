# Rule34Video Stash scraper

Metadata scraper for [Stash](https://stashapp.cc) for **rule34video.com**
scenes and artists.

Rule34Video is a KVS site with schema.org `VideoObject` metadata, category/tag
markup and artist/uploader columns. The site is protected by DDoS-Guard, so
requests may return HTTP 403 without a browser session.

## Files

| File | Purpose |
| --- | --- |
| `rule34video.yml` | Stash scraper definition. |
| `rule34video_scraper.py` | Standalone Stash script scraper. |
| `manifest` | Stash package manifest. |
| `tests/test_rule34video_stash.py` | Offline parsing/action tests. |
| `tests/fixtures/` | Recorded scene, search and model pages. |

## Actions

| Stash action | Behaviour |
| --- | --- |
| `sceneByURL` | Scrapes `/video/<id>/...` and `/videos/<id>/...` pages. |
| `sceneByName` | Searches `/search/<query>/` and returns selectable cards. |
| `sceneByQueryFragment` | Accepts a scene URL, a numeric id/code or a title. |
| `sceneByFragment` | Same inputs as `sceneByQueryFragment`. |
| `performerByURL` | Scrapes `/models/<slug>/` pages. |
| `performerByName` | Tries the model directory and falls back to scene search. |
| `performerByFragment` | Accepts a model URL or a name. |

A fragment miss returns `{}` instead of `null`.

## DDoS-Guard

Set a browser cookie header:

```sh
export RULE34VIDEO_COOKIES='__ddgid_=...; __ddgmark_=...; PHPSESSID=...'
```

or point the scraper at a solver instance (FlareSolverr by default, or Byparr
with `USE_SOLVER=byparr`; see
[the solver guide](https://github.com/xeanalyth/xscrape/blob/main/docs/FLARESOLVERR.md) for solver setup and
shared behaviour):

```sh
export RULE34VIDEO_FLARESOLVERR_URL=http://flaresolverr:8191/v1
```

`FLARESOLVERR_URL` is also accepted. Without either, the site returns HTTP 403
from this host. Cookies solved by FlareSolverr, or exported through
`RULE34VIDEO_COOKIES`, are kept in the shared persistent jar documented in
[docs/COOKIES.md](https://github.com/xeanalyth/xscrape/blob/main/docs/COOKIES.md). Also set `RULE34VIDEO_PROXY`, or the standard
`HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` variables, when a proxy is required.
The configured proxy is forwarded to the solver's browser (as a FlareSolverr
JSON proxy block or Byparr `X-Proxy-*` headers); the solver API itself is
always called directly. In FlareSolverr mode the scraper reuses a named session
(`RULE34VIDEO_FLARESOLVERR_SESSION`, default `rule34video`) and rebuilds it
once if FlareSolverr reports the browser or tab as gone. Byparr skips sessions.

## Fields

Scenes: title, details, date, image, URL, duration, studio and tags.
Artists: name, URL, image and details when present.

## Tests

```bash
python3 -m pytest rule34video/tests -q
```

The tests are offline and use recorded HTML fixtures.

## Limitations

- DDoS-Guard blocks unauthenticated requests from many hosts.
- Rule34Video content is largely 3D/animation; the "Artist" field is modelled
  as the scene studio, not as a performer.
- Rule34Video is an adult site (18+). Respect its terms of service and avoid
  aggressive request rates.
