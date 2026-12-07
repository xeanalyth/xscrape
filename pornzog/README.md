# PornZog tools

Two independent integrations for **pornzog.com** live in this folder:

- a **yt-dlp extractor plugin** (`yt_dlp_plugins/extractor/pornzog.py`), and
- a **Stash metadata scraper** (`pornzog.yml` + `pornzog_scraper.py`).

They share the site knowledge but nothing else; install the one you need.

## Files

| Path | Purpose |
| --- | --- |
| `yt_dlp_plugins/extractor/pornzog.py` | yt-dlp plugin (`PornZogIE`). |
| `pornzog.yml` | Stash scraper definition, using the Python script for all actions. |
| `pornzog_scraper.py` | Stash script scraper and standalone CLI. |
| `manifest` | Stash package manifest for `pornzog.yml` + `pornzog_scraper.py`. |
| `tests/test_pornzog.py` | Offline tests for the yt-dlp plugin. |
| `tests/test_pornzog_stash.py` | Offline tests for the Stash scraper. |
| `tests/fixtures/` | Recorded pages used by both test suites. |

---

# yt-dlp plugin

PornZog is an aggregator: each video page embeds a player from a partner site
(PornL, TXXX, VXXX, PrivateHomeClips, VoyeurHit, TubePornClassic, ...). The
plugin reads the PornZog page for its metadata, finds the partner player, and
asks the partner's `videofile.php` endpoint for the downloadable files.

## Install

yt-dlp loads plugins from a `yt_dlp_plugins` package inside a directory under
its plugin path (standard yt-dlp releases since 2022.10 support this). Copy
(or symlink) this repository's `yt_dlp_plugins` folder into a plugin package
directory:

```text
# Linux / macOS
~/.config/yt-dlp/plugins/pornzog/yt_dlp_plugins/extractor/pornzog.py

# Windows
%APPDATA%\yt-dlp\plugins\pornzog\yt_dlp_plugins\extractor\pornzog.py
```

For example, from this `pornzog/` directory:

```bash
mkdir -p ~/.config/yt-dlp/plugins/pornzog
ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/pornzog/yt_dlp_plugins
```

Confirm the plugin was loaded:

```bash
yt-dlp --verbose --simulate '<pornzog url>' 2>&1 | grep 'Extractor Plugins'
# [debug] Extractor Plugins: PornZogIE
```

## Use

```bash
yt-dlp -F 'https://pornzog.com/video/27793390/threesome-sensual-tickle-challenge/'
yt-dlp 'https://pornzog.com/video/27793390/threesome-sensual-tickle-challenge/'
yt-dlp --simulate --dump-json 'https://pornzog.com/video/27793390/'
```

Supported URL forms:

- `https://pornzog.com/video/<id>/<slug>/`
- `https://pornzog.com/video/<id>/` (redirects to the slugged page)
- `https://pornzog.com/embed.php?id=<id>`

## How it works

1. Fetch the PornZog video page and read the OpenGraph metadata, model list
   and tag list.
2. Pick the partner-player `<iframe>` (ignoring PornZog's own `embed.php`
   iframe) and extract the partner host and video id.
3. Request `https://<partner>/api/videofile.php?video_id=<id>&lifetime=86400`.
   Some partner names are aliases (`videotxxx.com` → `txxx.com`,
   `videovoyeurhit.com` → `voyeurhit.com`); the plugin follows that redirect
   and uses the canonical host for the media URL and `Referer`, because the
   CDN rejects the alias host.
4. Decode each `video_url`. The partner player uses a custom base64 alphabet
   where `A/B/C/E/M` are Cyrillic homoglyphs and `.`, `,`, `~` stand for
   `+`, `/`, `=`. The decoded value is a short-lived `/get_file/` path.
5. Emit one yt-dlp format per file, with the canonical partner embed page as
   `Referer`.

The partner site redirects the `/get_file/` path to a tokenised CDN URL,
which yt-dlp follows normally.

---

# Stash scraper

`pornzog.yml` implements every Stash scene and performer query type:

| Stash action | Behaviour |
| --- | --- |
| `sceneByURL` | Scrapes a video page directly. |
| `sceneByName` | Searches `pornzog.com/search/?s=` and returns selectable results. |
| `sceneByQueryFragment` | Scrapes the selected search result URL. |
| `sceneByFragment` | Searches by filename/title, picks the best match, then scrapes its page. |
| `performerByURL` | Scrapes a `/pornstar/<slug>/` page. |
| `performerByName` | Searches the site's A-Z pornstar index. |
| `performerByFragment` | Scrapes by performer URL, or searches by name when no URL is present. |

The scraper is script-based because **Stash does not support the xpath action
for `performerByFragment`**. Using the script for every action also keeps the
metadata consistent and lets `sceneByFragment` do exact-title matching.

## Install

Copy **both** files into the Stash scrapers directory, keeping them together:

- Linux/macOS: `~/.stash/scrapers/`
- Windows: `%USERPROFILE%\.stash\scrapers\`
- Docker: the host directory mounted at `/root/.stash/scrapers/`

```text
<scrapers>/
  pornzog.yml
  pornzog_scraper.py
```

If you prefer to keep the script elsewhere, change the `script:` paths in
`pornzog.yml` to an absolute path. Then, in Stash:

1. **Settings → Metadata Providers → Reload scrapers**.
2. Scrape a scene from a PornZog URL, or use **Scrape by name** / the query
   dialog for scene and performer searches.

The `manifest` is the installable package description; it lists both files.

## How it works

- **Video pages** (`/video/<id>/<slug>/`) provide OpenGraph title, image,
  duration and release date, plus the model list, tag list and source site.
- **Search/tag/model listings** use the same `ul.thumbs-videos-list` markup,
  which gives title, URL, thumbnail, duration, date, tags and source.
- **Pornstar pages** (`/pornstar/<slug>/`) provide the name, photo, aliases,
  birth date, country, ethnicity, height, weight, measurements, hair/eye
  colour, tattoos, piercings and bio.
- **Performer search** uses the 2,000-entry A-Z index on `/pornstars/`. The
  index contains legacy slugs (for example, *Lana Rhoades* is
  `/pornstar/anna-kiriyama/`), so the scraper uses the index URL rather than
  generating a slug from the name.

## Standalone CLI

The same script works without Stash:

```bash
# Scene from URL or numeric id
python3 pornzog_scraper.py scene 'https://pornzog.com/video/27793390/'

# Search by full title; marks the best match and strips downloader noise
python3 pornzog_scraper.py search 'Threesome Sensual Tickle Challenge - PornZog.com - XXX Videos'

# Performer from URL or slug
python3 pornzog_scraper.py performer 'https://pornzog.com/pornstar/dani-daniels/'
python3 pornzog_scraper.py performers dani

# Many scenes: one URL or id per line, write JSONL
python3 pornzog_scraper.py batch urls.txt --out scenes.jsonl
```

Every command prints JSON. The `--stash <action>` mode reads a JSON fragment
on stdin and writes JSON on stdout, which is how Stash invokes it.

## Proxy / geoblocking

The script honours the same proxy environment Stash runs with, in this order:

1. `--proxy` command-line option
2. `PORNZOG_PROXY`
3. `HTTPS_PROXY` / `https_proxy`
4. `HTTP_PROXY` / `http_proxy`
5. `ALL_PROXY` / `all_proxy`

```bash
export HTTP_PROXY='socks5h://user:password@host:1080'
python3 pornzog_scraper.py scene 27793390
```

`NO_PROXY`/`no_proxy` is honoured for environment-derived proxies; an explicit
`--proxy` always wins. `curl` is used for proxied requests and supports HTTP(S)
and SOCKS proxies. The proxy is never hard-coded.

The yt-dlp plugin uses yt-dlp's normal networking, so `--proxy` and the usual
environment variables work there too.

---

# Tests

Both suites are offline and use recorded fixtures:

```bash
cd pornzog
python3 -m pytest -q
```

They cover URL matching and the custom base64 decoder, scene/performer page
parsing, search-listing parsing, the A-Z performer index (including legacy
slugs), title cleaning and best-match selection, and every Stash action.

# Limitations

- PornZog and its partner endpoints are unofficial and can change without
  notice.
- `performerByName` only searches the site's A-Z index; obscure models that
  are not indexed can still be scraped by pasting their `/pornstar/` URL.
- The Stash scraper handles scenes and performers only; PornZog has no movie
  or gallery pages.
- Media URLs are short-lived; extract and download in one yt-dlp run rather
  than reusing a URL from `--dump-json`.
- The site is for adults (18+). Respect its terms of service and do not send
  aggressive request rates.
