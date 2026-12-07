# Supported platform features

Feature matrix for every scraper/extractor package maintained in this
repository. `✓` means supported; `—` means not provided.

Stash query columns map directly to Stash scraper action names.

| Platform | YT-DLP | Stash | Scene URL | Scene name | Scene fragment | Scene query fragment | Performer URL | Performer name | Performer fragment | Notes |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | --- |
| 01Tube | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for 01tube.com (JSON API based). |
| 12MILF | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for 12milf.com (schema.org VideoObject, Clean Tube Player base64 sources and WordPress actors taxonomy).  Stash: optional curl_cffi impersonation fallback. |
| AdultFilmIndex | — | ✓ | — | — | — | — | ✓ | — | ✓ | Group and performer metadata for adultfilmindex.com (Stash JSON API). |
| Aloha Tube | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | — | Scene metadata for alohatube.com (aggregator cards, /ktm redirects, destination OpenGraph fallback). |
| Aznude | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | — | Scene metadata for aznude.com (HTML, relative dates and token-gated search). |
| BDSMX | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for bdsmx-porn.com (JSON API based). |
| Beeg | ✓ | ✓ | ✓ | — | ✓ | ✓ | — | — | — | Scene metadata for beeg.com (Externulls fact API). |
| Bi Guys Fuck | — | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | — | Local BiGuysFuck JSON scraper. |
| BigVideo | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | — | Scene metadata for bigvideo.net (JSON-LD, source tube, categories and AJAX search). |
| Burning Angel | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for burningangel.com (Algolia freetour API and trailer URLs). |
| Darknessporn | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for darknessporn.com (JSON-LD). |
| DefineBabe | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for definebabe.com (pure XPath, with an optional script alternative). |
| DrTuber | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for drtuber.com (player JSON, HTML and site search).  Stash: optional curl_cffi impersonation fallback. |
| EastBoys | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for eastboys.com (JSON-LD). |
| Eporner | — | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | — | Scene metadata for eporner.com via the public Eporner API v2. |
| FamilyStrokes | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for familystrokes.com (JSON-LD and site search). |
| FapHouse | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for faphouse.com and fhchannel.com (view-state JSON, HTML and site search).  Stash: curl_cffi impersonation used; YT-DLP: impersonation used. |
| FapNado | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | Scene and performer metadata for fapnado.xxx (JSON-LD and HTML metadata panel). |
| FetishShrine | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for fetishshrine.com (VideoObject, flashvars and site search). |
| Fuxxx | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for fuxxx.com (JSON API based). |
| Hot Guys Fuck | — | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | — | Scene metadata for hotguysfuck.com (JSON API, with complete date handling and filename search). |
| Hot Guys Fuck (legacy id) | — | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | — | Compatibility alias for the collection hotguysfuck package (old queue id). Legacy package. |
| HQPorner | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for hqporner.com (HTML pages and partner players). |
| IAFD | — | ✓ | ✓ | — | — | — | ✓ | — | ✓ | Group, scene and performer metadata for iafd.com. |
| IcePorn | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for iceporn.com (player JSON, HTML and site search).  Stash: optional curl_cffi impersonation fallback. |
| InPorn | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for inporn.com (JSON API based). |
| Iporntv | ✓ | — | — | — | — | — | — | — | — | yt-dlp extractor only. |
| iXXX | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for ixxx.com (outbound source links, cards and JSON-LD).  Stash: curl_cffi impersonation used; YT-DLP: impersonation used. |
| KePorn | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for keporn.com (JSON API based). |
| Kink | — | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | Scene and performer metadata for kink.com, kinkmen.com and kinktrans.com (server-rendered pages behind an age gate).  Stash: optional curl_cffi fallback; YAML uses useSurf impersonation. |
| Kink (legacy id) | — | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | Compatibility alias for the collection kink package (old queue id). Legacy package. |
| Kinky Tom | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for kinkytom.com (JSON-LD and page metadata). |
| KVS | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Shared package covering multiple KVS tube sites. |
| ManPorn | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for manporn.xxx (JSON-LD, KVS player). |
| ManyVids | — | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | Scene and performer metadata for manyvids.com (BFF search API and store API). |
| ManyVids (legacy id) | — | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | Compatibility alias for the collection manyvids package (old queue id). Legacy package. |
| MyVidster | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | — | Scene metadata for myvidster.com bookmarks (JSON-LD and page metadata). |
| Nuvid | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for nuvid.com (player config JSON and site search). |
| PimpBunny | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for pimpbunny.com (KVS flashvars + JSON-LD, BunnyShield-aware).  Stash: curl_cffi impersonation required; YT-DLP: impersonation required. |
| PornBaker | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for pornbaker.com (JSON-LD). |
| PornDoe | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for porndoe.com (JSON-LD, player API and site search).  Stash: curl_cffi impersonation used; YT-DLP: impersonation used. |
| PornFlip | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for pornflip.com (HTML pages, JSON-LD, HLS/DASH players).  Stash: optional curl_cffi challenge fallback. |
| PornHat | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for pornhat.com (schema.org JSON-LD). |
| Pornhub | — | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | Local Stash scraper for Pornhub. |
| PornMegaload | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for Porn Mega Load and the Score Group network. |
| PornOne | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for pornone.com (JSON-LD, HTML and site search). |
| PornSlash | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for pornslash.com (JSON-LD, HLS). |
| PornTry | — | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | — | Scene metadata for porntry.com (KVS-style pages, models, categories and search cards). |
| PornZog | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for pornzog.com (HTML pages and partner players). |
| PrivateHomeClips | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | — | Scene metadata for privatehomeclips.com (KVS JSON API and search). |
| PRNVIDS | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | — | Scene metadata for prnvids.com (VideoObject microdata and WordPress taxonomy). |
| Qorno | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene, performer and search metadata for qorno.com (aggregator redirects, schema.org/OpenGraph partner pages, age-gate aware).  Stash: curl_cffi impersonation required behind Cloudflare. |
| RedTube | — | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for redtube.com (JSON-LD). |
| Rocco Siffredi Films | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for roccosiffredifilms.com (Next.js RSC and JSON-LD). |
| Search Helper | — | — | — | — | — | — | — | — | — | Utility wrapper that strips images from `sceneByName` results. |
| Sexy Hub | — | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Local Stash scraper for Sexy Hub network sites using the AyloAPI helper. |
| Some.Porn | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for some.porn (JSON-LD, HTML and site search). |
| Stiefmutter | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for stiefmutter.com (Aylo/YouPorn watch pages, player mediaDefinitions and site search).  Stash: optional curl_cffi impersonation fallback. |
| Sugar Daddy Porn | — | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | — | Local SugarDaddyPorn JSON scraper. |
| Teen21 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for teen21.com (JSON API based). |
| TeenTuber | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | — | Scene metadata for teentuber.xxx (schema.org JSON-LD and data-attribute search cards). |
| TheFantazy | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | — | Scene metadata for thefantazy.com (Next.js JSON-LD + media API). |
| Thumbzilla | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | — | Scene metadata for thumbzilla.com (Pornhub network JSON-LD and HTML). |
| TNAFlix | — | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for tnaflix.com (JSON-LD). |
| Torrent | — | ✓ | — | ✓ | ✓ | ✓ | — | — | — | Utility helper for local torrent files; not a site. |
| TPorn | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for tporn.xxx (video pages, search cards, model pages). |
| Tube BDSM | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for the tubebdsm.com aggregator. |
| Txxx | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | — | Scene metadata for txxx.com and txxx.tube (KVS JSON API and search). |
| UAnal | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for uanal.com (JSON API based). |
| VIP4K | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | — | Scene metadata and free trailer extraction for the VIP4K network. |
| Vxxx | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for vxxx.com (JSON API based). |
| WapBold | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | — | Scene metadata for wapbold.com / wapbold.net (JSON-LD, XVideos embeds). |
| xcavy | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for xcavy.com (KVS HTML). |
| Xfeed | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | — | Scene metadata for xfeed.com (VIDEO_INFO globals and site search). |
| xHamster | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | ✓ | Scene and performer metadata for xhamster.com (window.initials JSON, with mobile fallback).  YT-DLP: impersonation via curl_cffi. |
| XNXX | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | ✓ | Scene and performer metadata for xnxx.com (HTML, JSON-LD and window.xv.conf based). |
| xRedWap | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | — | Scene metadata for xredwap.com (WAP HTML5 player, XVideos CDN). |
| XVideos | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for xvideos.com (JSON-LD and window.xv.conf based). |
| XXXBunker | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — | — | — | Scene metadata for xxxbunker.com (JSON-LD and player page). |
| ZenPorn | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for zenporn.com (JSON-LD, partner source, tags and search). |

## Disabled packages

| Platform | YT-DLP | Stash | Scene URL | Scene name | Scene fragment | Scene query fragment | Performer URL | Performer name | Performer fragment | Notes |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | --- |
| Porn300 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene and performer metadata for porn300.com (schema.org microdata). Disabled package. |
| SpankBang | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Scene, performer and channel metadata for spankbang.com (Cloudflare-safe curl_cffi script). Stash/YT-DLP: curl_cffi impersonation required; optional FlareSolverr fallback. Disabled package. |

## Legend

- **Scene URL** — `sceneByURL`
- **Scene name** — `sceneByName`
- **Scene fragment** — `sceneByFragment`
- **Scene query fragment** — `sceneByQueryFragment`
- **Performer URL** — `performerByURL`
- **Performer name** — `performerByName`
- **Performer fragment** — `performerByFragment`
- **YT-DLP** — a local extractor plugin exists in `yt_dlp_plugins/extractor/`.
- **Stash** — at least one Stash YAML scraper exists.
## Network requirements

- **FlareSolverr:** only the disabled SpankBang package uses it, as an optional fallback when configured with `SPANKBANG_FLARESOLVERR_URL` / `FLARESOLVERR_URL`.
- **TLS impersonation (`curl_cffi`):** used by the packages noted in the table above. Stash scripts will use it when available and fall back to stdlib/system `curl`; yt-dlp plugins use the host yt-dlp impersonation support.

