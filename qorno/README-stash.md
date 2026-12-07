# Qorno for Stash

## Install

1. Copy `qorno.yml` and `qorno_scraper.py` into the Stash `scrapers` directory
   (or keep the package directory and use an absolute script path in the yml).
2. Install `curl_cffi` in the Python that Stash uses:

   ```bash
   pip install curl_cffi
   ```

3. Reload Stash scrapers.

## Actions

| Action | Behaviour |
| --- | --- |
| `sceneByURL` | Resolves a Qorno `/out/?l=...` redirect and reads the partner page's schema.org/OpenGraph metadata. The scene URL stays the Qorno `/out/` URL. |
| `sceneByName` | Searches Qorno and returns matching scene cards as an array. |
| `sceneByQueryFragment` | Same search using the fragment title/name. |
| `sceneByFragment` | Uses a stored Qorno `/out/` URL when present, otherwise searches by title/filename. |
| `performerByURL` | Parses a `/pornstar/<slug>` page. |
| `performerByName` | Tries the stable performer slug, then Qorno search (which redirects exact matches to the performer page). |
| `performerByFragment` | Uses the performer URL when present, otherwise the name. |

Qorno has no native scene page. Search results therefore use the Qorno `/out/`
URL as the scene URL; running `sceneByURL` on that URL resolves the partner
metadata.

## Age-gated regions

If Stash runs in a region where Qorno shows `/age-verification`, the scraper
returns a clear error. Set `QORNO_PROXY` to an HTTP/SOCKS proxy in a region
where Qorno serves content:

```bash
export QORNO_PROXY=socks5h://user:pass@host:1080
```

`socks5://` is automatically normalized to `socks5h://`. You can also pass
`--proxy` on the command line. The gate is server-side; it cannot be bypassed
with a cookie or header, and this package does not try to.

## Notes

* `curl_cffi` is used with Chrome TLS impersonation. Without it the script
  tries a plain `urllib` request and usually gets a Cloudflare challenge.
* No media is downloaded.
* Qorno performer pages currently expose only the performer name, so no bio or
  image is returned.
* See `README.md` for live-verification results and limitations.
