# Reality Kings scraper

Metadata-only Stash scraper for **realitykings.com** and the Reality Kings
network, built on the shared `_xscrape_aylo` catalogue runtime. It covers the
official site and the network studio sites behind it. Full scenes are
member-only, so the package provides scene, gallery and performer metadata and
ships no yt-dlp extractor.

## Community check

The disabled community `RealityKings` script covered the same two domains with
the community `AyloAPI` helper. This xscrape package adopts its studio renaming
(`rks` to `RK Shorts`) and the Look At Her Now domain rewrite, then moves the
work onto the xscrape-owned Aylo runtime: explicit `--stash <operation>` CLI,
no `py_common` or community helper dependency, offline tests, `--index`
discovery and manifest trigger-word metadata.

## Files

| File | Purpose |
| --- | --- |
| `realitykings.yml` | Stash script scraper definition for every supported action. |
| `realitykings_scraper.py` | Site entry point and Stash protocol. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline package wiring tests. |

## Stash actions

- `sceneByURL`, `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`
- `galleryByURL`, `galleryByFragment`
- `performerByURL`, `performerByName`, `performerByFragment`

Scenes return the title, code, date, duration, artwork, details, studio (with
the Reality Kings parent), performers, tags and canonical site URL. Performer
lookups return the name, gender, biography, aliases, measurements, height,
birthdate, country, artwork, tags and canonical profile URL. A miss returns
`{}` (or `[]` for name searches) so Stash and the Scrape Orchestrator never
receive a null result.

`--index` lists scenes from the realitykings.com scenes index. Scene URLs are
accepted for realitykings.com and the network studio domains listed in the
manifest and YAML; Look At Her Now scenes are written back to
`lookathernow.com`.

## Trigger words

The manifest `metadata.trigger_words` list advertises the official RealityKings
brand plus every network site listed on the Reality Kings sites page (RK Prime,
We Live Together, Cum Fiesta, Crazy College GFs, Look At Her Now, Dare Dorm,
Money Talks, Moms Lick Teens, Moms Bang Teens, Teens Love Huge Cocks, Lil
Humpers, Reckless in Miami, Sneaky Sex, In the VIP, Work Me Harder, Hot Girls
Game, Milf Hunter, Big Naturals, Monster Curves, rks, GF Leaks, Bad Tow Truck,
Captain Stabbin and First Time Auditions). Multi-word names include both the
spaced and joined forms because Orchestrator's matcher does not split
CamelCase. The manifest also sets `metadata.category: network` and
`metadata.preferred_phase: 2`. The `rks` studio is renamed to `RK Shorts` in
scraped metadata.

## yt-dlp

No local extractor is shipped. The Aylo API exposes only a public trailer for
free; full scene media is behind the site membership.

## Proxy

The shared Aylo runtime honours `REALITYKINGS_PROXY`, `AYLO_PROXY`, then the
standard `HTTPS_PROXY`, `HTTP_PROXY` and `ALL_PROXY` variables (upper or lower
case). `NO_PROXY` bypasses the proxy. Per-domain API tokens are cached under
`.state/aylo_tokens.json` beside the family runtime and refreshed from the
site homepage when stale. When `curl_cffi` is installed it is used as a
browser-impersonation fallback for blocked requests.

## Tests

```sh
python3 -m pytest scrapers/realitykings/tests -q
```
