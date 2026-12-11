# Pornhub scraper

Local Stash scraper for Pornhub.

## Fixes

- `sceneByQueryFragment` no longer uses `queryURL: "{url}"`, which failed during
  fragment scraping with `Get "%7Burl%7D"` when no URL was present.
- It now searches by the fragment title through the existing Pornhub search
  helper and returns the first result.
- `sceneByQueryFragment` now opens the matched scene page and returns the full
  metadata (code, date, duration, image, studio, performers and tags) instead of
  only the search hit. This is what Stash's `scrapeSingleScene` uses, so
  title/URL scraping no longer loses performers and tags.
- Scene page fetches now reject redirects to the Pornhub homepage, which the
  site returns for blocked or removed videos instead of an error.
- When the plain request is redirected or blocked, the script retries with
  Chrome TLS impersonation through optional `curl_cffi`, matching the current
  yt-dlp Pornhub extractor. If `curl_cffi` is unavailable the script falls back
  to the search hit and logs that detailed metadata could not be fetched.
- `sceneByURL` also accepts the legacy `/video/show?viewkey=` links that the
  official yt-dlp Pornhub extractor still recognises.
- `performerByURL` runs through the script parser, so performer pages no longer
  depend on the YAML XPath engine.
- The installer reuses the existing Stash directory name (`Pornhub`) instead of
  creating a second lowercase package directory.

## yt-dlp

`yt_dlp_plugins/extractor/pornhub.py` is a scene-focused extractor adapted from
the last built-in `PornHubIE` under the yt-dlp Unlicense (checked against the
official extractor shipped with yt-dlp 2026.12.06). Re-check upstream when a
live Pornhub extraction regresses. It supports
`view_video.php?viewkey=`, `/video/show?viewkey=`, `/embed/<id>` and
`/shorties/<id>` on `pornhub.com`, `.net` and `.org` (including premium and
language subdomains), with the `mediaDefinitions`, HLS and MP4 extraction
paths, age cookies and optional netrc login. Playlist, user, channel and paged
listing support are intentionally not included.

```bash
yt-dlp "https://pornhub.com/view_video.php?viewkey=<key>"
```

Pornhub redirects some plain HTTP clients to the homepage. The extractor asks
yt-dlp for browser impersonation, which needs the optional `curl_cffi`
package; without it yt-dlp may be unable to load the scene page.
