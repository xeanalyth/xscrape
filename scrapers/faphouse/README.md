# FapHouse / FHChannel scraper and yt-dlp plugin

Stash metadata scraper and yt-dlp extractor for **faphouse.com** and
**fhchannel.com**.  The two domains serve the same catalogue and the same
`/videos/<slug>-<shortid>` paths.

**The full videos are purchase-gated.**  The scraper reads public HTML only;
the yt-dlp extractor returns the public free trailer/preview when the page
exposes one.  Neither part bypasses a paywall, DRM or authentication, and
neither downloads media while scraping.

This package is also the metadata path for the **18Videoz / Discreet Access
catalogue**.  FapHouse/FHChannel carries the studio catalogue of 18Videoz and
its sister tour sites; those tour sites themselves are signup walls with no
search or scene pages.  See [Network coverage](#network-coverage) for what
that means in practice.

## Files

| File | Purpose |
| --- | --- |
| `faphouse.yml` | Stash script scraper configuration for both domains. |
| `faphouse_scraper.py` | Parser, CLI, batch tool and Stash script scraper. |
| `manifest` | Stash package manifest (yml + script). |
| `yt_dlp_plugins/extractor/faphouse.py` | yt-dlp extractor plugin. |
| `tests/` | Offline tests and trimmed live-page fixtures. |

Install `faphouse.yml` and `faphouse_scraper.py` in the same Stash scrapers
directory, or make the script path absolute in the YAML.  The manifest covers
those two Stash files; the yt-dlp plugin is distributed in the same folder but
is installed separately.

Install the extractor with the repository installer:

```bash
./install.sh --no-stash
```

## URL forms

- Scene: `https://faphouse.com/videos/<slug>-<shortid>` or the canonical
  `https://faphouse.com/videos/<shortid>` form
- Scene on the twin domain: `https://fhchannel.com/videos/<slug>-<shortid>`
  (and the same `/videos/<shortid>` form)
- Short redirect host used by aggregator outbound links:
  `https://fhgte.com/videos/<shortid>` (canonicalised to `fhchannel.com`)
- Performer: `https://faphouse.com/pornstars/<slug>` or
  `https://faphouse.com/models/<slug>` (also on `fhchannel.com`)
- Performer search: `https://faphouse.com/pornstars?q=<name>`
- Scene search: `https://faphouse.com/search/videos?q=<title>`
- Studio catalogue: `https://faphouse.com/studios/<slug>` (also on
  `fhchannel.com`, and the target of `fhgte.com/studios/<slug>` outbound
  links).  Stash has no studio scraper action, so a studio URL is **not** a
  scraper target; the studio name and URL are still returned as scene
  metadata.

## Network coverage

FapHouse/FHChannel carries the Discreet Access / Serious-Cash catalogue that
also powers **18Videoz** and its sister tours, including:

- Teeny Lovers
- Casual Teen Sex
- Sell Your GF
- Young Sex Parties
- Teens Analyzed
- Young Libertines
- Young Courtesans
- Bang My Teen Ass
- First Anal Date
- Porn Films 3D
- related brands such as 18Flesh, 18PussyClub, Girls Next Door Abused,
  HomePornotapes, I Shoot My Girl, My Dirty GF, Nasty Angels, Old Dicks Young
  Chix and Teen Teacher

What this means:

- **Use FapHouse/FHChannel to search for these scenes.**  The network's own
  sites (18Videoz and the tour domains) have no search form or endpoint, no
  per-scene detail pages, and route thumbnail clicks to a signup page.
  FapHouse has real scene pages and public metadata.
- **Studio pages are public catalogue indexes.**  A studio page such as
  `faphouse.com/studios/<slug>` lists that studio's available works and is the
  best public index of the network output.  FapHouse scene pages normally
  carry the original title, description, date, studio, performers and
  categories even when the tour site only shows a thumbnail and a signup
  redirect.
- **Coverage is not guaranteed to be literally every tour scene.**  FapHouse
  is the largest public catalogue for this network, but not every tour domain
  has its own studio page (for example, First Anal Date scenes can be filed
  under Casual Teen Sex or Teens Analyzed, and Porn Films 3D has no separate
  FapHouse studio page).  If a title is absent or different, the scraper
  returns no match or `{}` rather than guessing.
- **FapHouse titles are the search key.**  The headline shown on the 18Videoz
  portal can differ from the original title used on FapHouse.  Search and
  filename matching use FapHouse titles.
- **Local network filenames are handled.**  Filenames commonly start with the
  network or tour name, sometimes followed by a performer segment, for example
  `18Videoz - <performer> - <title>.mp4`.  `sceneByFragment` strips the known
  network site prefix and, when the first search has no confident match,
  retries with leading ` - ` segments removed.
- **Studio-only entries do not create fake performers.**  For studio-only
  catalogue entries FapHouse puts the studio name itself in its
  `pornstarNames` field.  Profiles whose URL is a `/studios/<slug>` page are
  not emitted as performers.
- **No studio scraping action.**  Stash does not support scraping a studio
  from a URL, so `faphouse.com/studios/<slug>` and its `fhchannel.com` /
  `fhgte.com` forms cannot be used with `sceneByURL`.  Use them to browse a
  studio, then scrape the individual `/videos/<shortid>` scene URLs or search
  by title.
- **Metadata only.**  The network catalogue on FapHouse is purchase-gated;
  there is no free full video to extract.  The yt-dlp plugin only returns the
  public trailer when one is exposed.

`faphouse.com/pornstars/<slug>` is used for pornstars and can redirect to
`/models/<slug>` for creator accounts.  Both path forms are accepted.

## Stash actions

`faphouse.yml` provides all scene and performer actions:

- `sceneByURL` (faphouse.com, fhchannel.com and fhgte.com `/videos/` URLs)
- `sceneByQueryFragment`
- `sceneByName`
- `sceneByFragment`
- `performerByURL` (both `/pornstars/` and `/models/` on both domains)
- `performerByName`
- `performerByFragment`

All actions use the standard script protocol: `--stash <action>` reads one
JSON object on stdin and writes one JSON object (or array) on stdout.
`sceneByFragment` strips FapHouse/FHChannel, network-site and downloader noise
from the filename, searches `/search/videos?q=`, and fetches the best
confidence match.
`performerByName` searches `/pornstars?q=`; Stash then calls
`performerByFragment`/`performerByURL` for the chosen profile.

## Fields

Scene: title, details, date, image, URL, studio (name and URL), performers
(name and profile URL where the page links them), tags (official `/c/`
categories) and duration.  The parser prefers the embedded `view-state-data`
JSON for the numeric video id, studio, performer names, duration and
`publishedAt`, then falls back to visible HTML and Open Graph metadata.

Performer: name, canonical URL, image, aliases (`Also known as:`) and the
public profile description.  FapHouse does not publish birthdate, country,
height, weight, measurements, hair or eye colour on performer pages, so those
fields are omitted rather than guessed.

## Player / yt-dlp formats

FapHouse renders a signed free-trailer preload on many video pages, for
example:

```text
https://video-nss.flixcdn.com/...,<token>/<path>/trailer/720.mp4
```

The extractor exposes that public file as one format:

| Field | Value |
| --- | --- |
| `format_id` | `trailer-720p` / `trailer-1080p` (quality from the path) |
| `format_note` | `Free public trailer/preview (720p); full video is purchase-gated` |
| `ext` | `mp4` |
| `protocol` | `https` |

The trailer preload link is occasionally missing from a cached edge response,
so the extractor retries the HTML a few times (with a cache-buster) before
giving up.  It never requests the media while checking.

### Paid vs public media (important)

There is **no unauthenticated full-video URL**.  The page’s `view-state-data`
describes the video as `premium` / `premium+VOD` and `videoViewAllowed: false`.
Only the signed trailer is public.  Therefore:

- If a public trailer URL is present, yt-dlp returns that one format and labels
  it clearly in `format_note`.
- If no public trailer URL is present, yt-dlp raises an expected
  `ExtractorError` stating that the full video is purchase-gated and no public
  preview was exposed.
- Downloading the full video requires a FapHouse purchase/subscription and is
  deliberately not implemented.

## Proxy handling

`FAPHOUSE_PROXY` is checked first, then `HTTPS_PROXY`, `HTTP_PROXY` and
`ALL_PROXY` (upper or lower case).  `socks5://` is rewritten to `socks5h://`
and `socks4://` to `socks4a://`, so DNS is resolved by the proxy in containers.
A `curl` subprocess fallback keeps SOCKS proxies working when `curl_cffi` is
missing.

## CLI

```bash
python3 faphouse_scraper.py scene https://faphouse.com/videos/<slug>-<id>
python3 faphouse_scraper.py search "stepsister"
python3 faphouse_scraper.py performer https://faphouse.com/pornstars/<name>
python3 faphouse_scraper.py performers "xev"
python3 faphouse_scraper.py batch urls.txt --out scenes.jsonl
```

## Tests

```bash
python3 -m pytest faphouse/tests -q
```

The tests never touch the network.  They exercise the scene/performer parsers,
Stash actions, CLI protocol, URL normalisation, proxy normalisation, network
filename cleaning, studio-only scene parsing, yt-dlp format/metadata
extraction and the manifest hash using trimmed fixtures captured from live
pages.
