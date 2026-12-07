# Sexy Hub scraper

Local Stash scraper for Sexy Hub network sites using the AyloAPI helper.

## Fixes

- `sexyhub.com` currently serves an anti-bot challenge instead of the
  `instance_token` cookie, which made scene searches fail.
- Searches now use the shared `danejones`/`lesbea` brand tokens only.
- URLs on `sexyhub.com` reuse the Dane Jones token for API lookups, since the
  token belongs to the same SexyHub brand.
