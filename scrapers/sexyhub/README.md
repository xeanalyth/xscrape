# Sexy Hub scraper

Local Stash scraper for Sexy Hub network sites through the shared
`_xscrape_aylo` catalogue runtime. There is no local yt-dlp extractor: the Aylo
API exposes only the public `mediabook` trailer (`isMemberUnlocked: false`) and
the page player contains trailer qualities only, so a full video cannot be
downloaded without member cookies.

## Fixes

- `sexyhub.com` currently serves an anti-bot challenge instead of the
  `instance_token` cookie, which made scene searches fail.
- Searches use the shared `danejones`/`lesbea` brand tokens only.
- URLs on `sexyhub.com` are rewritten to `danejones.com` for API lookups, since
  the token belongs to the same SexyHub brand. Results are written back to the
  studio's own domain, and performer URLs use `/modelprofile/` instead of the
  network-standard `/model/`.
