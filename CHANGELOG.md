# Changelog

User-facing changes to xscrape. Build, release and other internal tooling
changes are not listed here; see the commit history for those.

## 2026-12-31

- **UPDATED SCRAPER: EPORNER.** Scene URL lookups now recognise the
  `/hd-porn/<id>/<slug>/` watch URL shape in both Stash URL matching and the
  scraper ID parser. Direct URL searches using that shape previously returned
  no candidates even though the Eporner API lookup worked for the extracted ID.
- **Scraper display names no longer use the `(XS)` suffix.** Every scraper
  YAML and package manifest now uses the plain site display name, for example
  `"Darkness Porn"` instead of `"Darkness Porn (XS)"`. Scrape Orchestrator now
  adds its own xscrape badge, so the suffix is no longer needed to separate
  packages from community scrapers. Package ids, YAML filenames and installed
  scraper ids are unchanged.
- **NEW SCRAPER: BdsmVilla.** Adds a Stash script scraper and local yt-dlp
  extractor for bdsmvilla.com, a Next.js BDSM tube backed by a public JSON
  API. Scene URL lookups cover `/video/<id>/<slug>` and the
  `bdsmstreak.com/embed/<id>` player alias, with title, date, runtime, poster,
  description, performers and normalised categories/tags. Title and filename
  lookups retry titles containing stopwords and return full metadata for the
  best match; performer URL, name and fragment lookups return the profile,
  image and biography; member photo albums are covered by gallery URL and
  fragment actions. The `BdsmvillaIE` extractor returns the free direct MP4
  (or resolves the embedded player's MP4) with metadata, and `--index` reads
  the latest scenes from the API.
- **NEW SCRAPER: hcBDSM.** Adds a Stash script scraper and local yt-dlp
  extractor for hcbdsm.com, a Next.js BDSM tube. Scene URL lookups cover
  `/video/<id>/<slug>/` and `/embed/<id>/` pages through the site's public JSON
  API, with title, code, details, date, runtime, poster, performers, optional
  studio and normalised categories/tags. Title, filename-fragment and
  query-fragment looks return each search card's thumbnail for Scrape
  Orchestrator candidates; performer URL, name and fragment lookups return the
  profile name, portrait and full biography, using a direct slug lookup with a
  paginated `/models/` index fallback. The `HCBDSMIE` extractor returns the
  free direct MP4 source with metadata instead of the page's recommendation
  videos, and `--index` reads the latest scenes from the site API. Photo albums
  are login-gated community uploads, so no gallery/image actions are shipped.
- **NEW SCRAPER: BDSMStreak.** Adds a Stash script scraper and local yt-dlp
  extractor for bdsmstreak.com (bare domain and `v3` subdomain) BDSM tube
  videos. Scene actions cover video and playertw URLs, title search, fragment
  and query-fragment lookups with title, description, date, duration, artwork,
  performers, category and tags; performer actions cover profile URLs, name
  search and fragments. Search results include thumbnails for Scrape
  Orchestrator candidates, final lookups embed artwork, `--index` discovers
  clean scene and performer links, and the extractor returns the free direct
  MP4 with metadata.
- **NEW SCRAPER: Noodlemagazine.** Replaces the standalone UkDevilz package
  with one scraper for the Noodlemagazine mirror network: noodlemagazine.com
  (including the `adult.` subdomain), mat6tube.com, ukdevilz.com,
  tyler-brown.com/BrownPorn (including the `18.` subdomain and legacy
  waterdamagesandiego.org redirect), exporntoons.net (including the `hot.`
  subdomain) and actionviewphotography.com. Scene URL, title-search, fragment
  and query-fragment actions cover both the classic server-rendered template
  and the newer actionviewphotography.com React layout, and search results
  include thumbnails. The `NoodleMagazineIE` yt-dlp extractor handles
  `window.playlist` on the classic pages and the inline bootstrap playlist on
  actionviewphotography.com, returning signed MP4 renditions up to 1080p with
  the page Referer.
- **UPDATED SCRAPER: Assylum.** `sceneByName` search results now return each
  scene card's thumbnail URL so Scrape Orchestrator title-search candidates show
  artwork instead of blank thumbnails.
- **NEW SCRAPER: Sweet Pornstars.** Adds a metadata-only Stash script scraper
  for sweet-pornstars.com, an index of pornstar scene photo galleries served
  by its JSON API. Scene and gallery actions cover URL, name, fragment and
  query-fragment lookups with title, code, date, studio, performers, tags and
  poster artwork; performer actions cover female model and male actor profiles
  by URL, name and fragment. Search results include scene thumbnails for
  Scrape Orchestrator candidates, final lookups embed artwork, and `--index`
  reads the latest scenes from the API. No yt-dlp extractor is shipped because
  the site does not host its own video stream.
- **UPDATED SCRAPER: Thumbzilla.** `sceneByName` search results now return each
  scene card's thumbnail URL so Scrape Orchestrator title-search candidates show
  artwork instead of blank thumbnails. The search action now runs the scraper
  directly rather than through the image-stripping helper.

## 2026-12-30

- **UPDATED SCRAPER: PlayVids.** `sceneByName` search results now return each
  scene card's thumbnail URL so Scrape Orchestrator title-search candidates show
  artwork instead of blank thumbnails. The search action now runs the scraper
  directly rather than through the image-stripping helper.
- **Feature matrix category labels.** The Markdown feature matrix now uses the same `studio`, `network`, `market` and `tube` category labels as the searchable web page.
- **UPDATED SCRAPER: AbuseMe, AdultEmpireCash, AdultFilmDatabase, AdultPrime, AdultSiteRunner, Aussie Fellatio Queens, AussieAss, Baberotica, BBW Highway, BondageCafe, BornToBeBound, Bound Heat, BoyCrush Network, BoyFun, CruisingPorn, CuckoldWish, ENFHub, EroProfile, ExploitedX, Femjoy, Fetishnetwork, GayAdultEmpire, GayNetwork, HDPorn, kinkyfamily, LetThemWatch, Max-Hardcore, ModelMayhem, MyNakedDolls, PornBaseData, Pornopedia, Slim4k, sweetfemdom, Teen Dreams, ThisVid, TheMovieDB, vTubie, WhoresHub, Wikidata, X-Art, XXXBios and YourVids.** All 42 recently adopted community packages are now standalone Python script scrapers with explicit site-specific parsing and shared `xscrape_common` helpers instead of the temporary shared XPath/JSON runtime. The rewrite adds canonical and source URLs across scene/performer/gallery results, fills the previously missing dates, tags, performers, studios, images and performer URLs, adds new search actions where the site exposes them (including HDPorn scene search and ModelMayhem performer search), fixes the Max-Hardcore scene title selector, and replaces generic JSON/JavaScript handling in PornBaseData, Pornopedia and Wikidata with direct API/entity parsing. Each package now has offline HTML/JSON fixtures and parser tests in place of the generated boilerplate tests. The temporary `community_scrape` runtime and the feature-matrix wrapper indicator were removed.
- **Feature matrix Python indicator.** The feature matrix Python column now uses the snake icon (🐍) for pure Python script scrapers; the temporary puzzle-piece wrapper badge has been retired.

## 2026-12-29

- **NEW SCRAPER: AbuseMe.** Adopted the community `AbuseMe` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: AdultEmpireCash.** Adopted the community `AdultEmpireCash` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: AdultFilmDatabase.** Adopted the community `AdultFilmDatabase` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: AdultPrime.** Adopted the community `AdultPrime` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: AdultSiteRunner.** Adopted the community `AdultSiteRunner` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: Aussie Fellatio Queens.** Adopted the community `AussieFelatioQueens` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: AussieAss.** Adopted the community `AussieAss` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: Baberotica.** Adopted the community `Baberotica` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: BBW Highway.** Adopted the community `BBWHighway` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: BondageCafe.** Adopted the community `BondageCafe` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: BornToBeBound.** Adopted the community `BornToBeBound` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: Bound Heat.** Adopted the community `BoundHeat` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: BoyCrush Network.** Adopted the community `BoyCrush` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: BoyFun.** Adopted the community `BoyFun` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: CruisingPorn.** Adopted the community `CruisingPorn` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: CuckoldWish.** Adopted the community `CuckoldWish` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: ENFHub.** Adopted the community `ENFHub` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: EroProfile.** Adopted the community `EroProfile` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: ExploitedX.** Adopted the community `ExploitedX` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: Femjoy.** Adopted the community `Femjoy` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: Fetishnetwork.** Adopted the community `FetishNetwork` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: GayAdultEmpire.** Adopted the community `GayAdultEmpire` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: GayNetwork.** Adopted the community `GayNetwork` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: HDPorn.** Adopted the community `HDPorn` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: kinkyfamily.** Adopted the community `kinkyfamily` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: LetThemWatch.** Adopted the community `LetThemWatch` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: Max-Hardcore.** Adopted the community `MaxHardcore` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: ModelMayhem.** Adopted the community `ModelMayhem` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: MyNakedDolls.** Adopted the community `MyNakedDolls` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: PornBaseData.** Adopted the community `PornBaseData` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: Pornopedia.** Adopted the community `Pornopedia` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: Slim4k.** Adopted the community `Slim4k` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: sweetfemdom.** Adopted the community `SweetFemdom` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: Teen Dreams.** Adopted the community `TeenDreams` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: TheMovieDB.** Adopted the community `TMDB` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: ThisVid.** Adopted the community `ThisVid` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: vTubie.** Adopted the community `vTubie` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: WhoresHub.** Adopted the community `WhoresHub` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: Wikidata.** Adopted the community `WikiData` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: X-Art.** Adopted the community `X-artcom` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: XXXBios.** Adopted the community `XXXBios` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **NEW SCRAPER: YourVids.** Adopted the community `YourVids` YAML scraper as a script-only Stash package with explicit site-specific Python parsing; no community YAML or `py_common` dependency remains.
- **Container deployments stage the whole install payload once.** `install.sh --stash-container` now copies all selected packages into one temporary directory in the container and runs the installer there, instead of issuing several `docker` command calls for every scraper package. Package selection, stale-YAML and duplicate-directory cleanup, and superseded-scraper disabling behave as before.
- **UPDATED SCRAPER: Adult Time, Adult Empire, AdultFilmIndex, BoyFriendTV, ExtremeMoviePass, HotMovies, iXXX, PeekVids, PornLUX, xHamster TV and the other packages using the shared Stash normaliser.** Scene JSON keeps `duration` as an integer, matching Stash's `ScrapedScene` field, while group/movie durations remain strings and performer `height`/`weight` remain strings. This fixes `cannot unmarshal string into Go struct field ScrapedScene.duration of type int` failures in `scrapeSingleScene` and fragment scrapes, including the Adult Time fragment scrape reported by the Scrape Orchestrator.
- **Feature matrix page labels and footer.** The published searchable feature list now displays `tube` for `aggregator` packages and `market` for `marketplace` packages, omits the Scrape Orchestrator phase column, and explains the studio, network, market and tube categories in the footer.
- **UPDATED SCRAPER: Aylo network (BangBros, Brazzers, Czech Hunter, Gay Wire, LetsDoeIt, Mofos, MyPervyFamily, Reality Kings, SexyHub, TouchMyWife, Why Not Bi and other Aylo titles).** Scene image extraction now accepts the catalogue API's dictionary-keyed poster objects as well as lists, so scene search results and group covers carry their artwork again. Title-search candidates in the Scrape Orchestrator show thumbnails for Mofos, MyPervyFamily, Brazzers, SexyHub, LetsDoeIt and the other Aylo packages instead of blank placeholders.
- **UPDATED SCRAPER: Oops Family.** `sceneByName` search results now include each scene card's poster thumbnail, so title-search candidates in the Scrape Orchestrator show their artwork instead of blank thumbnails.
- **UPDATED SCRAPER: CzechAV.** `sceneByName` search results now include each card's poster thumbnail for Czech Casting, so title-search candidates in the Scrape Orchestrator show their artwork instead of blank thumbnails.
- **Installer disables superseded scrapers from manifests.** Package manifests now carry a `supersedes` block listing replaced community scrapers (`supersedes.community`) and older xscrape package ids absorbed into network packages (`supersedes.xscrape`). `install.sh` reads the lists for the selected packages and moves matching installed community packages/YAMLs and old xscrape package directories out of the scrapers tree into `<target>/scrapers-disabled/` before reloading Stash, so only the preferred scraper answers for each site. `builder/check_package.py` validates the new field, and `tools/disable_scrapers.py` exposes the same move operation for standalone use.
- **UPDATED SCRAPER: Adult Time.** Merges the standalone 21Sextury and Burning Angel packages into the Adult Time network package. `21sextury.com` and `burningangel.com` scene and performer URLs are now handled by `adulttime_scraper.py`, both brands are included in the manifest trigger words and network domain mappings, and the `Sextury21IE` and `BurningAngelIE` yt-dlp extractors now ship from the Adult Time package for their free public trailers. The standalone `21sextury` and `burningangel` packages are removed; their search coverage is already part of the shared Gamma/Algolia catalogue, and 21Sextury scenes keep the `21 Sextury (Network)` studio parent mapping.
- **NEW SCRAPER: Youngtek.** Merges the standalone EMPFlix and TNAFlix packages into one `youngtek` aggregator package covering `empflix.com` and `tnaflix.com`. `youngtek_scraper.py` routes each host to its URL shapes (EMPFlix locale-prefixed, short `/video/<id>` and legacy `/videos/<slug>-<id>.html` links; TNAFlix `/video<id>` and player embeds), supports scene and performer URL, name, fragment and query-fragment lookups, combines title searches across both tubes, and exposes `--site` and `--index` discovery for either host. Scene metadata comes from the shared schema.org `VideoObject`, badge and `#video-data` blocks, with TNAFlix tagged cast and EMPFlix profile slug variants. The package keeps the `EMPFlixIE` and `TNAFlixIE` yt-dlp extractors for the free signed MP4 sources, is categorized as `aggregator` with `preferred_phase: 3`, and advertises trigger words for Youngtek, EMPFlix and TNAFlix. The standalone `empflix` and `tnaflix` packages are removed.
- **NEW SCRAPER: Blurred Media.** Replaces the individual HotGuysFuck, GayHoopla, SugarDaddyPorn, BiGuysFuck and HotGuysHouse packages with one `blurredmedia` network package covering all five Blurred Media sites. The master `blurredmedia_scraper.py` replaces the shared `hgf_network_scraper.py` runtime, maps each host to its `api.hotguysfuck.com` `SITE` header and studio, combines scene and performer name searches across the five catalogues, applies title-match ranking for fragment lookups, and exposes `--site` and `--index` discovery for every brand. The package is categorized as `network` with `preferred_phase: 2` and trigger words for Blurred Media and all five brands. Full scenes remain members-only with only public trailers, so the merged package is metadata-only and the old HotGuysFuck/SugarDaddyPorn trailer extractors are removed.
- **Network scraper category.** Adds `metadata.category: network` for scrapers that cover more than two studios, using `preferred_phase: 2` like single-studio packages. The existing multi-studio packages — 21Sextury, Adult Time, AnalVids, Bang, Bang Bros, Brazzers, Corbin Fisher, CzechAV, Czech Hunter, ExtremeMoviePass, Family Therapy XXX, Gay Wire, Kink, Little Caprice Dreams, Mofos, Nasty Club, Nubiles, Porn Mega Load, Reality Kings, RealityLovers, Reptyle, SexyHub and VIP4K — are now categorized as networks, and their descriptions call them network packages where applicable. `builder/check_package.py`, `builder/scaffold_package.py` and the generated feature matrix accept the new category.
- **NEW SCRAPER: GayHoopla.** Adds a metadata-only Stash package for `gayhoopla.com`, one of the five Blurred Media brands sharing `api.hotguysfuck.com` (`SITE: 1`) with HotGuysFuck, BiGuysFuck, SugarDaddyPorn and HotGuysHouse. The shared network runtime now recognises all five brands from page URLs, strips their brand names from downloader titles and supports per-site proxy overrides. Scene and performer actions cover URL, name, fragment and query-fragment lookups, with scene metadata from the API and model profiles from the Next.js page payload. Full scenes are members-only and only a short trailer is public, so no yt-dlp extractor is shipped.
- **NEW SCRAPER: HotGuysHouse.** Adds a metadata-only Stash package for `hotguyshouse.com`, another Blurred Media brand using `api.hotguysfuck.com` (`SITE: 9`). Scene URL, name, fragment and query-fragment lookups plus performer URL, name and fragment lookups use the same shared Blurred Media network runtime; the site root redirects to its live-camera page, so `--index` discovery reads `/videos`. Full scenes are members-only and only a short trailer is public, so no yt-dlp extractor is shipped.
- **NEW SCRAPER: Pornbox.** Adds a metadata-only Stash package for `pornbox.com`, rewritten from the community `Pornbox` scraper. The community YAML declared `sceneByQueryFragment` with `queryURL: "{url}"`, so title-only fragment scrapes requested the literal `%7Burl%7D` and failed with `unsupported protocol scheme ""`. The package uses the site's public GTFlix JSON endpoints for `sceneByURL` (`/application/watch-page/<id>`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment` (URL, title/code search and filename fallback), `performerByURL` (`/application/model/<id>`), `performerByName` and `performerByFragment`. Scenes return title, production code, CET release date, runtime, description, studio, poster, cast with gender/profile URLs and normalised niche tags; performers return name, profile URL, gender, country, aliases, image and niche tags. Misses return `{}`; `--index` reads `/store/trending`. Full scenes are paid (PPV or membership), so no yt-dlp extractor is shipped and the live target is Stash-only.
- **NEW SCRAPER: ExtremeMoviePass.** Adds a Stash package for the ExtremeMoviePass network of studio brand tours and umbrella sites (`extrememoviepass.com`, `realporn.xxx`, `vidzflix.com` and the brand domains), rewritten from the community `ExtremeMoviePass` scraper. The community copy only declared `sceneByFragment`, so Stash's `scrapeSingleScene` failed with `scraper operation not supported`; this package declares both fragment actions, returns `{}` on a miss, supports scene URL/name/query-fragment and performer URL/name/fragment lookups, resolves the studio across shared brand tours, and translates retired `t7/scenes/<old-id>_vids.html` links and downloader filenames through the search API. Public scene metadata comes from the Next.js page payload and search API; full scenes are available on the free signed HLS playlist, so a local `ExtremeMoviePassIE` yt-dlp extractor is included. Photo sets are membership-only, so no gallery/image actions are shipped.
- **UPDATED SCRAPER: Adult Time.** Expanded brand coverage to the current Adult Time network Gamma tour sites: Addicted2Girls, AllBlackX, Biphoria, Blowpass, Chaos Men, DFXtra, Diabolic, Disruptive Films, Filthy Kings, Gangbang Creampie, Girlfriends Films, HardX, InterracialVision, LesbianX, Lethal Hardcore, Lethal Hardcore VR, Mommy Blows Best, Only Teen Blowjobs, Pride Studios, Throated, Wicked and Zero Tolerance Films now have scene, gallery and performer URL patterns plus domain and sitename mappings. The package now also merges the full Evil Angel network (17 brand domains plus its studio and parent overrides, gallery and group URLs), GenderXFilms (with partner-channel studio mapping), Taboo Heat and Female Submission, including scene, gallery, group and performer actions. Name and fragment searches query each brand catalogue and rank the combined results. Channels without a separate Gamma tour site, including internal Adult Time channels and non-Gamma partner channels such as Vixen, Tushy, Blacked and Deeper, resolve search-result URLs to `adulttime.com` instead of guessing a `.com` host. The standalone Female Submission package and the community Evil Angel, GenderXFilms and Taboo Heat scrapers are superseded by this package; the `FemaleSubmissionIE` yt-dlp extractor now ships from the Adult Time package for its free public trailer qualities (160p through 4k).
- **UPDATED SCRAPER: FapHouse.** Scene lookups now cover the 18Videoz/Discreet Access catalogue carried on FapHouse/FHChannel: filenames with a network or tour prefix (for example `18Videoz - <performer> - <title>`) strip the site name and retry without a leading performer segment before matching, `fhgte.com` outbound links are canonicalised to `fhchannel.com`, and studio-only catalogue entries no longer emit the studio as a performer. The manifest advertises the network brands as default trigger words.
- **NEW SCRAPER: Family Therapy XXX.** Adds a metadata-only Stash package for the Family Therapy XXX WordPress network (`familytherapyxxx.com`, `analtherapyxxx.com`, `momcomesfirst.com`, `perfectgirlfriend.com`). It reads the public WordPress REST API for scene URL, name, fragment and query-fragment lookups, returning title, details, date, performers, tags, artwork and network studio. Rewritten from the community `FamilyTherapyXXX` YAML scraper as a script scraper; full videos are member-only, so no yt-dlp extractor is shipped.
- **NEW SCRAPER: Little Caprice Dreams.** Adds a metadata-only Stash package for `littlecaprice-dreams.com` and its channels (POVdreams, ButtMuse, Caprice Divas, NASSTYx and others), with scene and performer URL/name/fragment actions. Rewritten from the community `LittleCapriceDreams` YAML scraper; artwork is resolved through the embedded player and full videos require a membership, so no yt-dlp extractor is shipped.
- **NEW SCRAPER: Subspaceland.** Adds a metadata-only Stash package for `subspaceland.com` BDSM sessions with scene URL, name and fragment actions. Rewritten from the community `SubspaceLand` YAML scraper against the current session markup; full scenes require a membership, so no yt-dlp extractor is shipped.
- **NEW SCRAPER: Oops Family.** Adds a metadata-only Stash package for `oopsfamily.com` stepfamily scenes with scene, gallery and performer actions (URL, name and fragment lookups). Rewritten from the community `OopsFamily` YAML scraper; the free site exposes previews/trailers and no yt-dlp extractor is shipped.
- **NEW SCRAPER: MyDirtyHobby.** Adds a metadata-only Stash package for `mydirtyhobby.com` and `mydirtyhobby.de` amateur video pages and search, using the site's current profile payload and JSON search endpoint. Rewritten from the community `MyDirtyHobby` YAML scraper; full videos require a membership, so no yt-dlp extractor is shipped.
- **NEW SCRAPER: Corbin Fisher.** Adds a metadata-only Stash package for Corbin Fisher, Bi College Fucks and Hot College Fucks public trailer and model pages, with scene and performer URL/fragment actions. Rewritten from the community `CorbinFisher` YAML scraper; full scenes require a membership, so no yt-dlp extractor is shipped.
- **NEW SCRAPER: CzechAV.** Adds a metadata-only Stash package for the CzechAV network of studio sites, with scene URL, name, fragment and query-fragment actions and current search support. Rewritten from the community `CzechAV` YAML scraper; public pages expose previews/trailers and no yt-dlp extractor is shipped.
- **NEW SCRAPER: Club Seventeen.** Adds a metadata-only Stash package for `clubseventeen.com` and `clubsweethearts.com` video and photoset pages, supporting both legacy and current slug URL shapes. Rewritten from the community `ClubSeventeen` YAML scraper; full media requires a membership, so no yt-dlp extractor is shipped.
- **NEW SCRAPER: Nubiles.** Adds a metadata-only Stash package for the Nubiles network (nubilesporn.com, nubiles.net, nubilefilms.com and the studio sites), covering scene, gallery and performer URL/fragment lookups across the network's three page templates. Rewritten from the community `Nubiles` YAML scraper; full scenes require a membership and public pages may present a Cloudflare Turnstile challenge, so no yt-dlp extractor is shipped.
- **NEW SCRAPER: Abby Winters.** Adds a metadata-only Stash package for `abbywinters.com` amateur shoots, with scene URL and fragment actions. Rewritten from the community `AbbyWinters` YAML scraper; full videos require a membership, so no yt-dlp extractor is shipped.
- **NEW SCRAPER: Assylum.** Adds a metadata-only Stash package for `assylum.com` BDSM session pages, with scene URL, name, fragment and query-fragment actions. Rewritten from the community `Assylum` YAML scraper; full scenes require a membership, so no yt-dlp extractor is shipped.
- **NEW SCRAPER: Exploited Teens.** Adds a metadata-only Stash package for `exploitedteens.com` public preview pages and optional `members.exploitedteens.com` scene pages (via `EXPLOITEDTEENS_COOKIES`), with scene URL, name and fragment actions. Rewritten from the community `ExploitedTeens` script scraper without `py_common`; full videos require a membership, so no yt-dlp extractor is shipped.
- **NEW SCRAPER: Adult Empire.** Adds a metadata-only Stash marketplace package for `adultempire.com` and `adultdvdempire.com` VOD titles and clips, covering scene, movie group and performer actions (URL, name and fragment lookups). Rewritten from the community `AdultEmpire` YAML scraper; media availability depends on the customer account/trailer and no yt-dlp extractor is shipped.
- **UPDATED SCRAPER: Reptyle.** The Reptyle package now merges TeamSkeet into the same scraper instead of shipping a separate package. TeamSkeet is treated as a studio network member: its scenes map to the canonical substudio/series name from the `/series` catalog, the six TeamSkeet/Reptyle umbrella studio sites (TeamSkeet, FamilyStrokes, MYLF, Swappz, FreeUse and Pervz) are recorded in the package, and the CLI exposes the live catalogs with `series` and `studios` commands. The manifest stays a studio scraper with `preferred_phase: 2`, advertises `index_url` and `scrapes`, and its `trigger_words` list covers every series found across all supported Reptyle/TeamSkeet site catalogs in joined and spaced forms. `teamskeet.com` is routed through Reptyle again and the `ReptyleIE` yt-dlp extractor claims its `/movies/<slug>` URLs alongside the other network domains.
- **Manifest scraper metadata.** Trigger words now live only in each package manifest's `metadata.trigger_words` list, replacing the script `trigger_words()` / `--trigger-words` contract and the shared `xscrape_common.triggers` helper. Every package manifest also records `metadata.category` (`studio`, `marketplace` or `aggregator`) and `metadata.preferred_phase` (`2` for studio scrapers, `3` for marketplaces and aggregators). The generated feature matrix now publishes the category and preferred phase columns, and `builder/check_package.py` and `builder/scaffold_package.py` validate and generate the metadata fields.
- **UPDATED SCRAPER: Kink.** Scene parsing now handles the current shoot markup: it derives the scene code from the canonical URL, takes the full scene runtime from the page clock instead of the trailer `VideoObject` duration, reads the studio from the channel link, uses uncensored performer names from the tracking payload, and limits tags to the scene's category row instead of polluting them with navigation links. Performer search now skips the site's global featured-model rail and returns the models matching `/models?q=`, and the manifest advertises `Kink`, `KinkMen`, `KinkTrans` and their spaced forms as trigger words.
- **Builder workflow tools.** Adds `builder/community_check.py` to find covering community scrapers by stem, name and URL domain and optionally quarantine them into `.community-backup`; `builder/scaffold_package.py` to generate a convention-compliant new or adopted package skeleton, manifest, README, tests, live target and optional family mapping without copying community code; and `builder/check_package.py` to validate a package before deployment (manifest/hash, script-only YAML actions, `--stash` operations, trigger words, yt-dlp status, live target and family wiring).
- **UPDATED SCRAPER: PornoReino.** Performer lookups now read the current `<h1>` performer header (stripping the `Porn Videos` / `2026: Free Porn Videos XXX` suffixes) so `performerByName` returns the live profile instead of an empty list.
- **UPDATED SCRAPER: TrahKino.** Scene search and URL validation now accept the current tokenized `/video/<token>/<id>/` links as well as the legacy numeric-first form, and `TrahKinoIE` matches both shapes.
- **UPDATED SCRAPER: Thumbzilla.** Performer search now sends the site's `query` parameter (instead of the ignored `search` parameter), and the manifest advertises the default trigger words.
- **UPDATED SCRAPER: YouSexMe.** Search queries are capped at the site's five-word limit, only the primary query attempts the expensive solver fallback so timeouts cannot stack past Stash's scraper limit, the solver timeout is configurable with `YOUSEX_FLARESOLVERR_TIMEOUT_MS`, and the manifest advertises the default trigger words.
- **UPDATED SCRAPER: PornoTubeguru.** Marked the Stash and yt-dlp halves as a known Cloudflare/solver limitation after direct, curl_cffi impersonation and configured FlareSolverr/Byparr attempts all hit the managed challenge; the extractor's cold-solve budget is now 60 s and the manifest advertises the default trigger words.
- **UPDATED SCRAPER: xHamster TV.** The yt-dlp extractor now recognises xHamster mirror embed domains such as `xhamster46.desi` and `rdrfw.com` when resolving the `xh.video` player redirect, instead of only `xhamster.com`, and the manifest advertises the default trigger words.
- **NEW SCRAPER: Freeones.** Adds a metadata-only Stash package for freeones.com and the legacy freeones.xxx host, rewritten from the community `FreeonesCommunity` scraper against the current page markup. It covers `sceneByURL` (`/movie/<slug>/` and legacy `/vod/<slug>/`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `groupByURL` (movie page mapped to a Stash group with duration, studio, director, date and front/back images), `performerByURL` (`/<slug>/` or `/<slug>/bio/`), `performerByName` and `performerByFragment`, plus manifest trigger words and `--index` listing discovery. Scene lookups return the title, canonical URL, date, duration, artwork, studio, cast and normalised tags; performer lookups return the name, profile and social URLs, birthdate, death date, gender, country, ethnicity, hair/eye colour, height, weight, measurements, career dates, tattoos, piercings and biography. Full media is paid or external, so no yt-dlp extractor is shipped. Final artwork is embedded as a data URI, and the scraper uses `safari17_0` browser impersonation to pass Cloudflare.
- **UPDATED SCRAPER: PimpBunny.** When the direct route is still answered by BunnyShield or an edge 403/404/429/503, scene, search and performer lookups now retry once through the configured FlareSolverr/Byparr solver instead of failing immediately; the solver timeout is configurable with `PIMPBUNNY_FLARESOLVERR_TIMEOUT_MS`. Adds default manifest trigger words.
- **UPDATED SCRAPER: Reality Kings.** Documents the metadata-only Aylo catalogue package (no yt-dlp extractor because full scenes require a membership), adds a README, marks the live target as Stash-only, and advertises manifest trigger words covering RealityKings and every site listed on the Reality Kings sites page in both spaced and joined forms. `metadata.scrapes` now lists the complete current network site set.
- **UPDATED SCRAPER: FapHouse.** Scene URL handling now accepts the canonical `/videos/<shortid>` form without a slug as well as the older `/videos/<slug>-<shortid>` form, so URL scrapes and Scrape Orchestrator lookups of those pages return the scene instead of falling back to a lightweight title search without tags. Advertises the default filename keywords in the manifest.
- **UPDATED SCRAPER: BiGuysFuck.** Advertises `BiGuysFuck` and `Bi Guys Fuck` as default filename keywords in the package manifest for Scrape Orchestrator's Keyword Triggers, and `docs/TRIGGER-WORDS.md` describes how Orchestrator discovers the list from installed package manifests.
- **NEW SCRAPER: PORNKUT.** Adds a Stash package for pornkut.com covering `sceneByURL` (`/videos/<id>/<slug>/` and `/embed/<id>`, with embeds resolved through their canonical scene link), `sceneByName` (`/search/?q=<query>`), `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/models/<slug>/`), `performerByName` and `performerByFragment`, plus a `PornkutIE` yt-dlp extractor in the KVS family for the free 480p/720p MP4 sources. Scene pages supply the title, canonical URL, upload date, duration, artwork, linked models and normalized categories/tags; model pages expose the name and profile URL. No existing community scraper was found in the installed tree.
- **UPDATED SCRAPER: BiGuysFuck.** The package is now metadata-only and no longer ships a yt-dlp extractor: full scenes are members-only and the only public media is a short trailer. The Stash scene and performer actions (`sceneByURL`, `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL`, `performerByName`, `performerByFragment`) are unchanged.
- **NEW SCRAPER: MAX.PORN.** Adds a Stash package for max.porn covering `sceneByURL` (`/videos/<id>/<slug>/` and `/embed/<id>`, with embeds resolved through their canonical scene link), `sceneByName` (`/search/?q=<query>`), `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/models/<slug>/`), `performerByName` and `performerByFragment`, plus a `MaxPornIE` yt-dlp extractor for the free 360p/480p/720p MP4 sources. Scene pages supply the title, canonical URL, upload date, duration, artwork, description when distinct, channel as studio, linked models and normalized tags from the schema.org `VideoObject` JSON-LD and visible tag row. Long title searches fall back to a capitalised/salient-word query and progressively shorter meaningful queries before matching results with the shared title scorer. Model pages supply the name and profile URL, with name lookup trying the direct model slug before scene cast links. No existing community scraper was found in the installed tree.
- **NEW SCRAPER: xHamster TV.** Adds a Stash package for xhamster.tv covering `sceneByURL` (`/video/<slug>/`, including optional language and `gay`/`shemale` orientation prefixes), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/model/<slug>/`), `performerByName` and `performerByFragment`, plus an `XHamsterTvIE` yt-dlp extractor that resolves the `xh.video` player embed to its xHamster video id and delegates transparently to the xHamster extractor. Scene pages supply the title, canonical URL, published date, duration, artwork, linked models and the combined category/tag list; language-prefixed URLs are normalised to English metadata while preserving orientation. The site has no studio field and its meta description is a generic SEO template, so neither studio nor details are returned; model pages supply only the name and profile URL. No existing community scraper was found in the installed tree.
- **NEW SCRAPER: 4kPorn.XXX.** Adds a Stash package for 4kporn.xxx covering `sceneByURL` (`/videos/<id>/<slug>/` and `/embed/<id>`, ignoring tracking query strings), `sceneByName` (`/search/<query>/`), `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/models/<slug>/`), `performerByName` and `performerByFragment`, plus a `FourKPornIE` yt-dlp extractor in the KVS family for the free MP4 renditions. Scene pages supply the title, canonical URL, upload date, duration, artwork, description when present, linked Pornstars and normalized categories/tags; model pages supply the name, image, country, height, weight and hair/eye colour when present. The site answers a plain HTTP client with a Cloudflare challenge, so both the scraper and extractor use `curl_cffi` browser impersonation first and fall back to the configured FlareSolverr/Byparr solver; the KVS runtime now replays stored solver clearance cookies on the matching proxy route, and the 4kPorn extractor applies the same impersonation strategy. No existing community scraper was found in the installed or upstream collections.


## 2026-12-28

- **NEW SCRAPER: Noa Porn.** Adds a Stash package for noaporn.com, an index of videos hosted by Pornhub and XVideos, covering `sceneByURL` (`/video/<embedId>/<slug>`), `sceneByName` (the site's `/api/search` JSON endpoint), `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/pornstar/<slug>`), `performerByName` (the `/api/suggest` JSON search) and `performerByFragment`, plus a `NoaPornIE` yt-dlp extractor that reads the page's SSR state or JSON-LD and delegates to the bundled Pornhub or XVideos extractor. Scene lookups return the title, `embedId` code, canonical URL, publish date, duration, artwork, source studio, linked performers and normalized tags; performer lookups return the name and profile URL. The package ships a standalone CLI, batch mode and offline tests. Long title searches retry with shorter punctuation-free prefixes when the site search API returns no matches. No existing community scraper was found in the installed tree.
- **UPDATED SCRAPER: Fuxxx.** Scenes whose tag list is empty now fall back to the site's categories, and populated tag lists are merged with categories (deduplicated case-insensitively), so URL, name and Scrape Orchestrator lookups no longer return scenes without tags.
- **NEW SCRAPER: PornLUX.** Adds a Stash package for pornlux.com, an index of free Pornhub and xHamster videos, covering `sceneByURL` (`/video/<id>`), `sceneByName` (`/videos/<hyphen-slug>`), `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/pornstar/<slug>`), `performerByName` (the site's `/ajax/page_search/pm` JSON search) and `performerByFragment`, plus a `PornLuxIE` yt-dlp extractor that delegates Pornhub iframe embeds and xHamster iframe/Playerjs sources to the bundled source extractors. Scene pages supply the title, thumbnail, performers, channel (as the studio) and tags; a still-available Pornhub embed is fetched best-effort to fill duration and upload date, while removed embeds and xHamster scenes omit them. Performer pages expose the name and canonical URL. The package ships a standalone CLI and offline tests.
- **NEW SCRAPER: EMPFlix.** Adds a Stash package for empflix.com covering `sceneByURL` (`/<locale>/<category>/<slug>/video<id>`, short `/video/<id>`, legacy `/videos/<slug>-<id>.html` and `player.empflix.com/video/<id>` links), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/<locale>/profile/<slug>`), `performerByName` and `performerByFragment`, plus an `EMPFlixIE` yt-dlp extractor that replaces the bundled extractor's legacy-only URL parser. Scene pages supply the title, artwork, upload date, duration, description, categories and tags from the schema.org `VideoObject` JSON-LD and `video-data` block; performer profiles supply the name, canonical URL and artwork. Scene lookups do not emit cast because EMPFlix links only uploader profiles on scene pages. The yt-dlp plugin reads the signed 720p–144p MP4 sources from the inline player and falls back to `/ajax/video-player/<id>` on older pages.
- **UPDATED SCRAPER: Sleazyneasy.** Scene details now fall back to the `VideoObject` JSON-LD description when the meta description is the site's generic "Watch … Porn Movie" wrapper, so real scene blurbs are returned instead of being dropped. Performer names repeated in the site's tag list are no longer emitted as tags.
- **NEW SCRAPER: PlayVids.** Adds a Stash package for playvids.com covering `sceneByURL` (`/<locale>/<short-id>/<slug>`, optional locale and `/vf/` marker, legacy `/v/<short-id>` and `/embed/<short-id>`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/<locale>/pornstar/<slug>`), `performerByName` and `performerByFragment`, plus a `PlayVidsIE` yt-dlp extractor that replaces the bundled extractor's stale `<video data-id>` parser. Scene pages supply the title, artwork, details paragraph when present, upload date, duration, linked performers and categories/tags from the schema.org `VideoObject` block and detail rows; the linked channel is returned as the studio while user uploads are not misattributed as studios. Performer profiles supply the name, canonical URL and artwork when fetchable. Title search uses `/videos?qry=<query>` and performer lookup uses `/s/suggests-all`; final results embed artwork as a data URI and search results stay lightweight. The yt-dlp plugin reads the direct MP4 renditions from `/v-alt/<numeric-id>` with the page's HLS source as an alternative.
- **UPDATED SCRAPER: TNAFlix.** Scene artwork now prefers the page's Open Graph image over the legacy JSON-LD `thumbnailUrl`, so older scenes whose resized JSON-LD variant returns HTTP 404 still supply a working cover image to Stash and the Scrape Orchestrator.
- **NEW SCRAPER: PornoTubeguru.** Adds a Stash package for pornotubeguru.com, a free tube aggregator running the custom "phono" theme. Scene URLs are query URLs (`/?v=<token>&c=<name>`) and related `/c/?...` links redirect to them. Scene actions cover URL, name, fragment and query fragment; scene pages supply the title, thumbnail, duration and tag list including the category, and the site has no performer pages. Name and fragment lookups retry with shorter leading-word queries when the search results are noisy. The scraper uses browser impersonation with FlareSolverr/Byparr as the Cloudflare fallback, and the package ships a yt-dlp extractor for the free HLS stream that also falls back to the configured solver when challenged.

- **UPDATED SCRAPER: AdultFilmIndex, Adult Time, BoyFriendTV, GayBingo, Hegre, HobbyPorn, HotMovies, ManyVids, PeekVids and iXXX.** Stash JSON output now emits numeric `duration`/`height`/`weight` values as strings and `circumcised` as `Cut`/`Uncut` through the shared `xscrape_common.stash` helper, fixing Stash unmarshal failures. ManyVids maps `hairColor`/`careerStart` to Stash field names, PeekVids maps `description` to `details`, and iXXX drops `rating` from search results. Adult Time gallery results no longer emit the unsupported `image` field.
- **UPDATED SCRAPER: PRNVIDS.** Scene parsing and the yt-dlp extractor now accept articles marked with `itemtype="https://schema.org/VideoObject"` without `itemprop="video"`, and prefer the real title when the page repeats `itemprop="name"` (the leading site logo meta is ignored).
- **UPDATED SCRAPER: Alohatube.** `/ktm/view.cgi?gid=<id>` links without a `u` destination now resolve through the site's HTTP redirect in both the Stash scraper and the yt-dlp plugin.
- **UPDATED SCRAPER: Fapnado.** The yt-dlp extractor appends a missing trailing slash before requesting a scene page, matching the site's canonical URL form.
- **UPDATED SCRAPER: YouSexMe.** Long title searches now retry shorter leading-word queries when the site returns an empty search page.

## 2026-12-25

- **NEW SCRAPER: JustSexTube.** Adds a Stash package for justsextube.com, a free tube aggregator running the custom "phono" theme. Scene URLs are query URLs (`/?video=<token>&c=<name>`) and related `/c/?...` links redirect to them. Scene actions cover URL, name, fragment and query fragment; scene pages supply the title, thumbnail, duration and tag list. The site has no performer pages, so no performer actions are offered. Search results are noisy for long titles, so name and fragment lookups retry with shorter leading-word queries. The scraper uses `curl_cffi` browser impersonation with a direct retry when the proxy is challenged and FlareSolverr as a last resort. The package ships a yt-dlp extractor for the free HLS stream.
- **NEW SCRAPER: Adult Time.** Adds a Stash package for the Adult Time network (`adulttime.com`, `puretaboo.com`, `girlsway.com`, `devilsfilm.com`, `joymii.com`, `21naturals.com` and the other network tour sites, with `21sextury.com` remaining in its dedicated package). It covers `sceneByURL`, `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `galleryByURL`, `galleryByFragment`, `groupByURL`, `performerByURL`, `performerByName` and `performerByFragment` using the shared Gamma/Algolia catalogue, including Adult Time's studio and network-parent mappings, scene codes/durations/images/tags, gallery photosets, movie groups and performer profiles. This replaces the community `AdultTime` scraper's coverage while avoiding duplicate scrapers for the network.
- **UPDATED SCRAPER: Reptyle.** Merged the separate `teamskeet` and `familystrokes` packages into one `reptyle` package covering the full Reptyle/TeamSkeet/Gamma network domain list, including `mylf.com`, `freeuse.com`, `swappz.com`, `badmilfs.com`, `dadcrush.com`, `app.reptyle.com` and the other tour sites. Scene, performer and series actions preserve the per-site host, apply the network studio-name and tag normalisations, and the merged `ReptyleIE` yt-dlp extractor covers every network domain for the free public trailer.
- **UPDATED SCRAPER: Rocco Siffredi Films.** Added support for the legacy `roccosiffredi.com` Gamma site alongside `roccosiffredifilms.com` and `roccosiffredi.fr`, covering scenes, galleries, groups and performers through the public Algolia catalogue so the community `RoccoSiffredi` scraper is no longer needed.
- **UPDATED SCRAPER: ManyVids.** `sceneByURL` and fragment lookups now handle legacy `/Post/<id>` URLs through the public feed-post API, including post title, body, date, image, author and tags, replacing the community `ManyVidsClub` scraper.
- **Scraper names now use an `(XS)` suffix.** Every scraper YAML and package manifest now uses a quoted display name such as `"Xozilla (XS)"` instead of the `XS: ` prefix, so xscrape scrapers sort alongside community scrapers by site name in Stash and the Scrape Orchestrator while still standing out with the trailing marker. Package IDs, ZIP filenames and installed scraper IDs are unchanged.
- **UPDATED SCRAPER: PornZog.** Re-enabled the package after `pornzog.com` returned from its domain outage; PornZog is installed and published in the index again with its scene and performer scrapers and yt-dlp extractor.
- **NEW SCRAPER: PornoXO.** Adds a yt-dlp extractor package for pornoxo.com scene pages (`/videos/<id>/<slug>/`) and embed pages (`/embed/<id>/<token>/<width>/<height>/`). The plugin reads the page's player configuration (`hlsAuto` adaptive HLS or `hls`/`mp4` source lists) and schema.org `VideoObject` JSON-LD/HTML metadata, returning the title, description when distinct, duration, upload date, thumbnail, tags, uploader, view count and formats. The package is extractor-only with no Stash scraper actions; it retries age-gated or Cloudflare-challenged pages through the configured FlareSolverr/Byparr endpoint, forwarding yt-dlp's proxy, and overrides yt-dlp's broken bundled PornoXO extractor.
- **NEW SCRAPER: SexyPorn.** Adds a yt-dlp extractor package for sxyprn.com post pages (`/post/<id>.html`, with optional query strings). The plugin decodes the page's hidden `vidsnfo` stream path into the direct MP4, returning the title, description, duration, upload date, thumbnail, tags, linked performers, studio/uploader and a single source-quality MP4 format with height, bitrate and file size when available. The package is extractor-only with no Stash scraper actions, and the plugin takes precedence over yt-dlp's built-in unsupported-site classification for the domain.
- **UPDATED SCRAPER: PornDoe.** The yt-dlp extractor now mirrors the Stash scraper's proxy policy: it requests watch pages and player manifests directly by default because PornDoe's edge returns HTTP 403 to the shared datacenter proxy. `PORNDOE_PROXY` can override the proxy (`direct`/`none`/`off` forces direct), and `PORNDOE_USE_GLOBAL_PROXY=1` restores the global yt-dlp proxy.
- **UPDATED SCRAPER: JizzBunker.** The jizzbunker2.com mirror is now recognised by the Stash scene scraper (canonicalised to jizzbunker.com) and by the `JizzBunkerIE` yt-dlp extractor, so downloader URLs on either host extract the signed MP4 source.

## 2026-12-23

- **NEW SCRAPER: Straight Naked Thugs.** Adds a performer-metadata package for straightnakedthugs.com covering `performerByURL` (`/models/<slug>`), `performerByName` and `performerByFragment`, with a standalone CLI. Model profiles supply the name, canonical profile URL, image, gender, biography, hair/eye colour, height, weight, ethnicity, circumcision status, tattoos, piercings and birthdate when present from the page's `__NEXT_DATA__` payload; remaining profile fields (age, body, dick size, orientation, sexual positions, pubic) are appended to `details`. Final results embed the profile image as a data URI. The tour has no model directory, so name lookup resolves the canonical model slug directly, and full scenes remain members-only, so the package has no scene actions or yt-dlp extractor.
- **NEW SCRAPER: Indexxx.** Adds a performer-metadata package for indexxx.com covering `performerByURL` (`/m/<slug>` and legacy `/models/<id>/<slug>/` redirects), `performerByName` and `performerByFragment`, with a standalone CLI. Model profiles supply the name, profile URL, aliases, gender, birthdate, country, ethnicity, hair/eye colour, height, weight, measurements, tattoos and piercings from the site's structured model tags, flag badge and submitted model-info block; name lookup resolves the direct model slug first and falls back to `/search/?query=<name>` exact and similar-name results. Requests retry a Cloudflare challenge through the configured FlareSolverr/Byparr solver and replay the stored clearance, and final results embed artwork as a data URI when fetchable. Indexxx is a metadata catalogue, so the package has no scene actions or yt-dlp extractor.
- **NEW SCRAPER: TeamSkeet.** Adds a Stash package for teamskeet.com covering `sceneByURL` (`/movies/<slug>`), `sceneByName` (`/search?filter=<query>`), `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/models/<slug>`), `performerByName` (direct model slug with sitemap fallback), `performerByFragment` and `groupByURL` (`/series/<slug>`), plus a `TeamSkeetIE` yt-dlp extractor for the free public trailer HLS via the network's stream endpoint. Movie pages supply the title, code, canonical URL, date, poster, description, series studio (with its series URL), linked performers and tags from the schema.org `VideoObject` JSON-LD; model profiles supply the biography, hair, ethnicity, nationality mapped to a country code, measurements, height, weight and birthdate when present; series pages map to Stash groups with their synopsis and artwork. Final results embed artwork as a data URI, and the scraper reports the site's region/age `/verify` redirect clearly when a proxy is required.
- **UPDATED SCRAPER: RAT.XXX.** Performer profiles now map the `Birthplace` row to Stash's `country` field (for example `Saint Petersburg, Russian Federation` becomes `RU`), and the shared KVS parser accepts the `Birthplace` label used by RAT.XXX as well as `Place of birth`.
- **UPDATED SCRAPER: TNAFlix.** Combined category labels such as "Gay / Bi-Male Sex" are now split into separate tags ("Gay" and "Bi-Male Sex"), so the tags survive Stash/Scrape Orchestrator tag filters instead of being dropped as a single over-long tag. Scenes that only carry those category tags now contribute tags on URL and name lookups.

## 2026-12-22

- **NEW SCRAPER: TheGay.** Adds a Stash package for thegay.com and its thegay.tube and thegay.cc mirrors covering `sceneByURL` (`/videos/<id>/<slug>/` and `/embed/<id>`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/models/<slug>/`), `performerByName` and `performerByFragment`, plus a `TheGayIE` yt-dlp extractor for the direct MP4 source. Scene metadata comes from the KVS JSON API (title, code, date, duration, artwork, description, linked performers, categories/tags and real channel studios; the placeholder "FULL VIDEO" channel is ignored), model pages supply biography, birthdate, country, gender, height, weight, measurements and aliases, and title search runs through `/api/videos2.php`.
- **NEW SCRAPER: JizzBunker.** Adds a Stash package for jizzbunker.com covering `sceneByURL` (`/<id>/<slug>.html` and `/embed/<id>`), `sceneByName`, `sceneByFragment` and `sceneByQueryFragment`, plus a `JizzBunkerIE` yt-dlp extractor for the signed direct MP4 source. Scene pages supply the title, code, canonical URL, poster, duration, upload date and tags from the `VideoObject` JSON-LD block and tag row; embed pages resolve back to the canonical scene URL. Title search runs through `/search?query=<query>`. The site has no performer profile pages, so no performer actions are declared.
- **NEW SCRAPER: King Twinks.** Adds a Stash package for kingtwinks.com covering `sceneByURL` (`/view/gallery-<id>-<slug>.html`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/pornstar/<slug>`), `performerByName` and `performerByFragment`, plus a `KingTwinksIE` yt-dlp extractor for the direct signed MP4 source. Scene pages supply the title, gallery ID, poster, channel studio, linked performers and tags/categories from the player and info blocks, with the relative upload date converted to an approximate date; performer pages supply the name and URL, with name lookup resolving the `/pornstar/<slug>` page directly. Title search runs through `/search/<query>`.
- **NEW SCRAPER: HotMovies.** Adds a Stash package for hotmovies.com covering `sceneByURL` (`/adult-clips/<id>/<slug>`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `groupByURL` (`/<id>/<slug>-porn-video.html`), `performerByURL` (`/<id>/<slug>-pornstar.html`), `performerByName` and `performerByFragment`. Clip pages supply the title, clip ID as `code`, canonical URL, date, duration, poster frame, studio, linked performers and tags from the schema.org `VideoObject` JSON-LD, Open Graph metadata and attribute links; movie pages map to Stash groups with synopsis, cover, runtime, cast and categories; performer profiles supply aliases, birthdate, height, weight, measurements, hair/eye colour, biography and image. Clip-name search runs through `/adult-clips/search`, performer lookup through `/porn-star/search`, and final results embed artwork as a data URI. The default `ageConfirmed=true` cookie satisfies the simple age gate on proxied egress, with `HOTMOVIES_COOKIE` for a verified browser session. Clips and full movies are purchase-gated, so the package is metadata-only with no yt-dlp extractor.
- **NEW SCRAPER: Sinx.** Adds a Stash package for sinx.com covering `sceneByURL` (`/<channel>/movie/<id>/<slug>`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/girls/<id>-<slug>`), `performerByName` and `performerByFragment`. Scene pages supply the title, movie ID, canonical URL, date, duration, full description, poster, channel studio, linked performers and tags; performer profiles supply the name, URL and image, with name lookup through the `/<letter>` performer directory. Title search combines the straight, bi and gay catalogues, and final scene/performer results embed artwork as a data URI. Full videos are purchase-gated (Pay-Per-Video or All Access), so the package is metadata-only with no yt-dlp extractor.
- **NEW SCRAPER: Gay.Bingo.** Adds a Stash package for gay.bingo covering `sceneByURL` (`/video/<id>` and `/embed/<id>`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/model/<name>`), `performerByName` and `performerByFragment`, plus a `GayBingoIE` yt-dlp extractor for the signed HLS stream. Scene pages supply the title, code, canonical URL, date, duration, artwork, linked models, categories and tags from the schema.org microdata and hidden `videoInfo` JSON; model pages supply the name, biography, country, gender, ethnicity, hair/eye colour, height, weight, tattoo/piercing flags and circumcision status, with artwork resolved from the model listing card. Title search runs through `/search/<query>` and model search through `/models/search/<query>`.
- **NEW SCRAPER: Gay0Day.** Adds a Stash package for gay0day.com covering `sceneByURL` (`/videos/<id>/<slug>/`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/models/<slug>/`), `performerByName` and `performerByFragment`, plus a `Gay0DayIE` yt-dlp extractor for the direct MP4 source. Scene pages supply the title, artwork, duration, upload date, categories and tags from the `VideoObject` JSON-LD and linked info rows; scene pages do not list cast links, while model pages supply name, image and profile details. Title search runs through `/search/?q=<query>`.
- **NEW SCRAPER: WAYBIG.** Adds a Stash package for waybig.com covering `sceneByURL` (`/video/<slug>-<id>.html`, `/blog/<YYYY>/<MM>/<DD>/<slug>/` and `/embed/<id>`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/pornstars/<slug>-<id>.html`), `performerByName` and `performerByFragment`, plus a `WayBigIE` yt-dlp extractor for the direct MP4 clips (including blog MP4s and `/embed/` iframes). Tube scene pages supply the title, code, canonical URL, date, duration, artwork, description, studio, performers, categories and tags from the `VideoObject` JSON-LD and content blocks; blog posts supply title, post ID, date, artwork, description, categories as tags, performer tags and performer links; performer profiles supply name, image, biography, aliases, height and hair/eye/ethnicity details. Video search uses `/search/videos/<query>/`, blog search uses `/blog/?s=<query>` and performer lookup uses the closest-matches grid at `/pornstars/<query>/`.
- **NEW SCRAPER: NicePorn.Tv.** Adds a Stash package for niceporn.tv covering `sceneByURL` (`/mov/<id>/<slug>/`, `/xid/<id>/`, `/embed/<id>/` and `/embedx/<id>/`), `sceneByName`, `sceneByFragment` and `sceneByQueryFragment`, plus a `NicePornIE` yt-dlp extractor that delegates `/mov/` scenes to their source tube extractor and `/xid/` scenes to XVideos. Scene pages supply the title, code, canonical URL, artwork, date, duration, source tube as the studio and category/tag links from the schema.org `VideoObject` JSON-LD, `video_data` object and info card; title search runs through `/cache/find/1/?format=ajax&s=<query>`. The site has no performer pages and the visible description is a generic SEO template, so neither performers nor details are returned.
- **NEW SCRAPER: Cum Eating Cuckolds.** Adds a Stash package for cumeatingcuckolds.com covering `sceneByURL` (`/fhgs/flash/<model>/<id>`, `/fhgs/movies/<model>/<id>` and `/tour/updates/<id>`), `performerByURL` (`/tour/models/<id>`), `performerByName` and `performerByFragment`. Scene pages supply the title, visible description, artwork, date, studio and cast from the schema.org `VideoObject` block and page markup; performer profiles supply the name, image and biography summary, with name lookup through the alphabetical model listing. The tour has no title search, so scene-name and filename fragment actions are not provided. Full scenes are members-only, so the package is metadata-only with no yt-dlp extractor.
- **NEW SCRAPER: OK.XXX.** Adds a Stash package for ok.xxx covering `sceneByURL` (`/video/<id>/` and `/embed/<id>`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/models/<slug>/`), `performerByName` and `performerByFragment`, plus an `OkXxxIE` yt-dlp extractor for the 360p, 480p and 720p MP4 sources. Scene pages supply the title, description, artwork, duration, upload date, channel studio, performers and tags from the schema.org `VideoObject` JSON-LD and info block; model pages supply the name and image, and title search runs through `/search/?q=<query>`.
- **NEW SCRAPER: PornID.** Adds a Stash package for pornid.xxx and its pornid.tv mirror covering `sceneByURL` (`/<slug>.html`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/pornstars/<slug>/`), `performerByName` and `performerByFragment`, plus a `PornIdIE` yt-dlp extractor for the 480p/720p MP4 sources. Scene pages supply the title, description, artwork, duration, upload date, channel studio, linked performers and categories from the KVS flashvars, `VideoObject` JSON-LD and info rows; model pages supply the name, image, aliases, birthdate and country, and title search runs through `/search/<query>/`.
- **NEW SCRAPER: xCafe.** Adds a Stash package for xcafe.com covering `sceneByURL` (`/<id>/` and `/embed/<id>/`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/models/<slug>/`), `performerByName` and `performerByFragment`, plus an `XCafeIE` yt-dlp extractor for the direct MP4 source. Scene pages supply the title, description, artwork, duration, upload date, channel studio, performers and categories from the KernelTeam microdata and `pageContext` block; model pages supply the name and image, and title search runs through `/videos/?q=<query>`.
- **NEW SCRAPER: TeenPorn24.** Adds a Stash package for teenporn24.net and its mac.teenporn24.net alias covering `sceneByURL` (`/videos/<id>/<slug>/` and `/embed/<id>/`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/models/<slug>/`), `performerByName` and `performerByFragment`, plus a `TeenPorn24IE` yt-dlp extractor. Scene pages supply the title, description, artwork, duration, date, studio, performers and categories from the KVS flashvars and info rows; model pages supply the name, and title search runs through `/search/?q=<query>`. Scene results record both the canonical host and the mac alias.
- **NEW SCRAPER: Upornia.** Adds a Stash package for upornia.com and upornia.tube covering `sceneByURL` (`/videos/<id>/<slug>/` and `/embed/<id>/`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/models/<slug>/` and `/model/<slug>/`), `performerByName` and `performerByFragment`. Pages are populated from the KVS JSON API, which supplies the title, description, date, duration, thumbnail, channel studio, performers, categories/tags and model details. yt-dlp's bundled `TxxxIE` extractor covers the media hosts, so no site-specific plugin is shipped.
- **UPDATED SCRAPER: Txxx.** The yt-dlp `TxxxIE` plugin now also matches `upornia.com` and `upornia.tube`, so installing the xscrape plugin tree no longer shadows yt-dlp's bundled extractor coverage for Upornia.
- **NEW SCRAPER: AnyPorn.** Adds a Stash package for anyporn.com covering `sceneByURL` (`/<id>/` and `/embed/<id>/`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/models/<slug>/`), `performerByName` and `performerByFragment`, plus an `AnyPornIE` yt-dlp extractor for the 360p/720p signed MP4 sources. Scene pages supply the title, description, artwork, duration, release date, channel studio, linked/unlinked models and category tags from the schema.org `VideoObject` JSON-LD and the Video Info block; model pages supply the name and URL, and title search runs through `/search/<query>/`.
- **UPDATED SCRAPER: YouJizz.** Transient HTTP 403/429/503 responses (including proxy tunnel 403s) on scene and search pages are retried with short backoff, using a browser-impersonated request via `curl_cffi` when available, instead of failing the scrape immediately.
- **UPDATED SCRAPER: PeekVids.** The scraper now sends cookies from `PEEKVIDS_COOKIE`/`PEEKVIDS_COOKIES` or the shared cookie store, retries captcha/429 responses with short backoff, and repeats an environment-proxied request directly once when the proxy egress is the rate-limited route. Persistent rate limits on search/name lookups now return an empty result instead of logging a Stash scraper error; scene-by-URL lookups still report the limit clearly.
- **NEW SCRAPER: Sex.com.** Adds a Stash package for sex.com covering `sceneByURL` (`/en/videos/<id>`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/en/pornstars/<id>`), `performerByName` and `performerByFragment`, plus a `SexComIE` yt-dlp extractor for the CloudFront-signed HLS stream. Scene pages supply the title, canonical URL, artwork, duration, publication date, channel studio, performers and tags from schema.org `VideoObject` JSON-LD and the Next.js flight payload; performer profiles supply the name, URL, image, biography, birthdate, country, ethnicity, hair/eye colour, height, weight and tattoo/piercing flags, with name search through the public auto-suggest endpoint. Final scene and performer results embed artwork as a data URI, as does the extractor's playback using the short-lived CloudFront cookies carried in the scene page.
- **UPDATED SCRAPER: AveXXX.** The site migrated from KVS to a gtube-rendered layout, so AveXXX is now a standalone package for `/watch/<slug>_<id>` scenes, `/search/<query>` title lookup and numeric `/members/<id>` uploader profiles. Scene pages supply the title, artwork, relative date, categories/tags and uploader; `sceneByURL`, `sceneByName`, `sceneByFragment`, `sceneByQueryFragment` and `performerByURL` are supported. The site has no member directory or search, so `performerByName` and `performerByFragment` were dropped.
- **UPDATED SCRAPER: PornSlash.** The yt-dlp extractor now recognises the current `pimps.top` HLS master URL shape instead of only the old `/master/<token>` path.
- **UPDATED SCRAPER: HotNtubes.** The yt-dlp extractor now sends a short plain User-Agent so the site returns the video page instead of an unrelated category listing for full modern browser UAs.
- **UPDATED SCRAPER: GayHDPorno.** Stash requests that get HTTP 403/429/503 from the edge now fall back to the configured FlareSolverr/Byparr solver and persist its clearance, instead of failing the scrape directly.
- **Solver proxy error handling.** Solver responses whose body is a Chromium proxy error page (for example `ERR_NO_SUPPORTED_PROXIES`) are now reported as solver errors rather than being returned as a solved page or "challenge not detected". Authenticated HTTP proxies keep the split `url`/`username`/`password` payload that FlareSolverr 3.5.2 accepts.
- **Stale clearance and cookie invalidation.** Stored solver clearances and seeded cookies are dropped after two consecutive 401/403 responses on the matching route, and a successful response resets the failure count, so a stale clearance is not replayed indefinitely.
- **Repository yt-dlp test helper.** `tools/run_ytdlp.py` runs yt-dlp in isolation with a temporary `XDG_CONFIG_HOME` and the working-tree plugin tree (or `YTDLP_NO_PLUGINS=1` with `--no-plugins`), preventing an installed copy from shadowing repository extractors.

- **UPDATED SCRAPER: PornZog disabled.** Moved the PornZog package to `disabled/pornzog` because `pornzog.com` is offline (NXDOMAIN), so it is no longer installed or included in the published index.

## 2026-12-21

- **UPDATED SCRAPER: AdultFilmIndex.** Final group cover images and performer images now use the shared image data-URI helper, and a failed image fetch drops the image instead of returning a raw URL for Stash to retry in its own HTTP context.
- **UPDATED SCRAPER: IAFD.** Performer images now use the shared image data-URI helper and drop failed fetches; `sceneByName` and `performerByName` return `[]` on errors instead of `{}`, matching Stash's list-action response shape.
- **UPDATED SCRAPER: HeavyFetish.** Scene and performer thumbnails are embedded through the shared image helper when a final result is fetched, while parser/search results keep raw card URLs; failed image downloads omit the image instead of returning the raw URL.
- **UPDATED SCRAPER: PimpBunny.** Scene and performer thumbnails are embedded through the shared image helper when a final result is fetched, while parser/search results keep raw card URLs; failed image downloads omit the image instead of returning the raw URL.
- **UPDATED SCRAPER: KVS.** Flaky-host scene images now use the shared image data-URI helper and failed target-host fetches drop the image instead of leaving a raw URL. Overlong title search queries are trimmed at a word boundary before building the search URL. Solver failures now report the solver status/message and the proxy/direct request error instead of always saying FlareSolverr is unavailable.
- **UPDATED SCRAPER: iXXX.** `performerByFragment` returns `{}` silently when the site has no matching performer instead of raising an error that Stash logs at ERROR level.
- **UPDATED SCRAPER: RealityLovers.** A performer name lookup miss no longer writes to stderr, so ordinary misses are not logged as scraper errors.
- **UPDATED SCRAPER: EPORNER.** HTTP status is captured from curl, a 429/503 response is retried once after a short backoff, and a repeated rate limit reports a clear "rate limited" error instead of a bare curl exit code.
- **Aylo catalogue provider misses.** Aylo API responses with 1xxx validation errors or code 2000 are treated as provider misses and logged once at INFO, so the family's search continues through remaining providers without ERROR noise.
- **UPDATED SCRAPER: Darkness Porn, PornBaker and Punishworld.** Their yt-dlp extractors now request browser impersonation when downloading the scene page, fixing the Cloudflare 403 that hit yt-dlp's default TLS fingerprint even with a Chrome user agent.
- **Live-test target harvesting.** Documentation and test placeholder URLs such as `title.rme/id=` and `id=abc` are ignored when resolving fallback targets, and IAFD has an explicit real group target.

- **Shared image data-URI helper.** `xscrape_common.images.get_image_data_url()` fetches an image through the scraper's own session/client (cookies, headers, Referer, browser impersonation and proxy), resolves relative URLs, validates the content type, caps the response size, deduplicates within a scrape run and returns a `data:image/...;base64,...` URI or `None` on failure so Stash never retries the URL in its own HTTP context. Final scene and performer lookups embed thumbnails; search actions stay lightweight.
- **NEW SCRAPER: Hegre.** Adds a Stash package for hegre.com covering `sceneByURL` (`/movies/`, `/films/`, `/massage/` and `/sexed/`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `galleryByURL` (`/photos/` and `/galleries/`), `galleryByFragment`, `performerByURL` (`/models/<slug>`), `performerByName` and `performerByFragment`. Every page request forces `?locale=en`; scene pages supply the title, canonical URL, description, duration, 640px thumbnail, studio, linked models and tags, gallery pages supply title/performers, and model profiles supply name, image, birthdate, country, height, weight, biography and tags. Final results embed the thumbnail as a data URI through the same browser session; `sceneByName` is wrapped with `search_images_scraper.py`. Full films are members-only, so the package is metadata-only.
- **NEW SCRAPER: HobbyPorn.** Adds a Stash package for hobby.porn covering `sceneByURL` (`/video/<slug>/`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/model/<slug>/`), `performerByName` and `performerByFragment`. Video pages supply the title, canonical and partner-player URLs, upload date, duration, thumbnail, description, author/model studio, performers, categories and tags; model pages supply the name, thumbnail, biography, country, ethnicity, height, weight and hair colour. Final results embed the thumbnail as a data URI through the same browser session; `sceneByName` is wrapped with `search_images_scraper.py`. Videos play through partner players and the site has no galleries or groups, so the package is metadata-only.
- **Solver backend switch for FlareSolverr and Byparr.** `USE_SOLVER=flaresolverr` (default) keeps the existing named-session behavior, while `USE_SOLVER=byparr` switches the solver clients to Byparr: the default endpoint becomes `http://byparr:8191/v1`, only `request.get` payloads are sent (stateless sessions and POST payloads are skipped because Byparr does not implement them), and per-request proxy credentials are sent through the `X-Proxy-Server`, `X-Proxy-Username` and `X-Proxy-Password` headers instead of the JSON proxy block. Proxy credentials are omitted unless `X-Proxy-Server` is present, local `byparr` hosts bypass the proxy, and the guide covers Byparr's loopback/plaintext-header warning and pinning `BROWSER_LOCALE`/`BROWSER_TIMEZONE` to avoid per-request public-IP lookups. Existing `FLARESOLVERR_URL` and package-specific URL overrides still apply in either mode. `byparr` is included in the built-in no-proxy host lists and `.env.example` documents `USE_SOLVER`.
- **Solver guide renamed.** Renamed the solver guide to `docs/SOLVERS.md` and updated all links to it.
- **FlareSolverr named sessions for all solver scrapers and extractors.** The shared create/reuse, proxy-binding and broken-session recovery logic now lives in the shared FlareSolverr helper and the standalone yt-dlp plugin helper. BoyFriendTV uses that common implementation, and HQPorner, Classic Retro Sex, WorldPHQ, Rule34Video, xRedWap, YouSexMe, the KVS family and their yt-dlp extractors now reuse named sessions instead of opening a temporary browser for every solve. Stash and yt-dlp default to separate session names per package, and each package accepts a `<SITE>_FLARESOLVERR_SESSION` override.

## 2026-12-19

- **UPDATED SCRAPER: Tubeon.** `sceneByName` now hydrates the leading search cards from their video pages, so title-search candidates in the Scrape Orchestrator include the player tags, studio, date and performers instead of only the search-card fields. `sceneByFragment` and `sceneByQueryFragment` title lookups fetch the matched video page for the same metadata.
- **UPDATED SCRAPER: inXXX.** Title and performer lookups now retry the request directly when the configured proxy egress is rejected or served a Cloudflare challenge, instead of timing out after FlareSolverr fails. The shared `sceneByName` thumbnail-stripping wrapper now reads the action after `--stash` even when `--site` follows it, so Stash no longer downloads search thumbnails for inXXX and the other KVS packages. Scene, fragment and performer actions are unchanged.
- **NEW SCRAPER: BigFuck.** Adds a Stash package for bigfuck.tv covering `sceneByURL` (`/video/<id>/<slug>/` and `/embed/<id>/<slug>`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/stars/<slug>/`), `performerByName` and `performerByFragment`, plus a `BigFuckIE` yt-dlp extractor for the signed MP4 and HLS media URLs. Scene pages supply the title, poster, duration, upload date, channel studio, cast, categories and tags; performer pages supply name, image, aliases, gender, birthdate, country, height, weight and biography.
- **NEW SCRAPER: 2beeg.** Adds a Stash package for 2beeg.me and 2beeg.mobi covering `sceneByURL` (`/video/<id>/<slug>.html`), `sceneByName` (tag search), `sceneByFragment` and `sceneByQueryFragment`, plus a `TwoBeegIE` yt-dlp extractor for the direct MP4 source. Scene pages supply the title, poster, duration, relative upload date, video code and category tags. The site has no performer pages or full-text title search.
- **NEW SCRAPER: PornoReino.** Adds a Stash package for pornoreino.com covering `sceneByURL` (`/videos/<slug>` and `/embed/<id>`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/pornstar/<slug>`), `performerByName` and `performerByFragment`, plus a `PornoReinoIE` yt-dlp extractor for the SD/HD MP4 renditions in the KVS flashvars. Scene pages supply the title, full description, poster, duration, upload date, studio, performers, categories and tags; performer pages supply the name, image, country, height and weight.
- **NEW SCRAPER: Tubeon.** Adds a Stash package for tubeon.com covering `sceneByURL` (`/<lang>/video/<id>/<slug>`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/<lang>/pornstar/<slug>`), `performerByName` and `performerByFragment`. Video pages supply the title, video code, poster, source paysite, relative publish date, player category tags (named from their canonical slugs so Dutch/localized pages return English tags) and any linked performers; search cards supply title, thumbnail and duration, and performer pages supply name, URL and image.
- **UPDATED SCRAPER: PornTry.** The yt-dlp extractor now probes each listed MP4 rendition and drops unreachable ones before format selection, so a 720p download link that returns HTTP 404 from the CDN no longer causes downloads to fail when a working 480p rendition is available.
- **UPDATED SCRAPER: Thumbzilla.** The yt-dlp extractor now resolves the page's `/media/hls/` and `/media/mp4/` JSON endpoints into the signed 240p-1080p HLS and MP4 formats instead of treating them as direct downloads. The JSON-LD poster image is no longer offered as a 720p MP4 format, which previously caused yt-dlp to save the thumbnail as the video.
- **NEW SCRAPER: Tuboff.** Adds a Stash package for tuboff.com covering `sceneByURL` (`/<id>/`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/pornstars/<slug>/`), `performerByName` and `performerByFragment`. Scene pages supply the title, description, artwork, date, duration, cast, tags and linked channel studio; performer pages supply name and URL. Direct signed MP4s are left to yt-dlp's bundled generic extractor.
- **NEW SCRAPER: UkDevilz.** Adds a Stash package for ukdevilz.com covering `sceneByURL` (`/watch/<owner>_<video>`), `sceneByName`, `sceneByFragment` and `sceneByQueryFragment`, plus a `UkDevilzIE` yt-dlp extractor for the signed 144p-720p MP4 renditions in the page playlist. Scene pages supply the title, artwork, upload date, duration and tag links; the site has no performers, studio or usable description.
- **NEW SCRAPER: 21Sextury.** Adds a Stash package for 21sextury.com covering `sceneByURL` (`/en/video/<site>/<slug>/<id>` and `/en/video/<id>`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/en/pornstar/view/<name>/<id>`), `performerByName` and `performerByFragment`, plus a `Sextury21IE` yt-dlp extractor for the free public trailer qualities. Scene and performer metadata comes from the Gamma/Adult Time Algolia catalogue, filtered to the 21 Sextury network: title, description, date, duration, images, studio, performers and categories/tags for scenes, and profile fields for performers. Full scenes remain membership-only.
- **NEW SCRAPER: HeavyFetish.** Adds a Stash package for heavyfetish.com covering `sceneByURL` (`/videos/<id>/<slug>/`, `/videos/<slug>/` and `/embed/<id>/`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/fetish-models/<slug>/`), `performerByName` and `performerByFragment`, plus a `HeavyFetishIE` yt-dlp extractor for the 480p/720p/1080p progressive MP4 renditions in the KVS flashvars. Scene pages supply the title, canonical URL, release date, duration, poster, studio, linked models, categories and tags; the site has no per-scene description. Model pages supply the name, URL, official site when present, image and biography when present. Site search feeds title lookups, filename-title fragments resolve the direct video slug first, and the BunnyShield edge is handled with `curl_cffi` browser impersonation and proxy support.
- **UPDATED SCRAPER: Bang Bros.** `sceneByURL`, `galleryByURL` and `performerByURL` now also accept `bangusa.com` promotional pages that are absent from the Aylo catalogue API. The scraper reads the scene title, code, studio, cast, description and poster (and performer name, image and tags) from the page; BangUSA pages carry no date or tags, and full videos remain membership-only.
- **UPDATED SCRAPER: RAT.XXX.** Scene pages now extract the channel/author (`/sites/` link or VideoObject author) as the studio and fall back to the page description paragraph when metadata descriptions are absent.
- **NEW SCRAPER: MegaTube.** Adds a Stash package for megatube.xxx covering `sceneByURL` (`/videos/<id>/<slug>/`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/<slug>.pornstar`), `performerByName` and `performerByFragment`, plus a yt-dlp extractor for the HD and SD MP4 files on the player element. Scene pages supply the title, description, poster, duration, relative date, paysite studio, pornstars and categories/tags; site search feeds title lookups and performer lookup uses the direct performer page with a scene-cast fallback.
- **UPDATED SCRAPER: PornZog.** Scene pages now extract the description into `details` when the page has one, and `sceneByName` fetches the leading result pages so name-search results include the description, performers and other page metadata instead of only the search card fields.
- **NEW SCRAPER: HDZog.** Adds a Stash package for hdzog.com and hdzog.tube covering `sceneByURL` (`/videos/<id>/<slug>/` and `/embed/<id>/`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/models/<slug>/`), `performerByName` and `performerByFragment`. Pages are populated from the KVS JSON API, which supplies the title, description, date, duration, thumbnail, channel studio, performers, categories/tags and model details. yt-dlp's bundled `TxxxIE` extractor covers the media hosts, so no site-specific plugin is shipped.
- **UPDATED SCRAPER: Txxx.** The yt-dlp `TxxxIE` plugin now also matches `hdzog.com` and `hdzog.tube`, so installing the xscrape plugin tree no longer shadows yt-dlp's bundled extractor coverage for HDZog.
- **UPDATED SCRAPER: IcePorn.** Scene studio now comes from the page's external `Website:` link when present, then the channel, and otherwise defaults to IcePorn itself instead of using the uploader/submitter as the studio.
- **NEW SCRAPER: eros.ws.** Adds a Stash package for eros.ws covering `sceneByURL` (`/<slug>/<YYYY-MM-DD>/`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` (`/model/<slug>/`), `performerByName` and `performerByFragment`. Scene pages supply the title, description, date, duration, studio, performers, tags and thumbnail from schema.org `VideoObject` JSON-LD and the rendered page; model pages supply the name and URL; site search feeds title and performer lookups. eros.ws is a metadata catalogue whose full videos are paid or membership-gated on external stores, so the package is metadata-only.

## 2026-12-18

- **UPDATED SCRAPER: Punishworld.** Scene descriptions that use the
  "The wait is over:" SEO template now have the template phrase and the
  trailing "hosted by punishworld.com" plug removed, like the other generated
  description templates.
- **FlareSolverr request queue and idle-session cleanup.** Serialises
  FlareSolverr API requests across xscrape script scrapers, yt-dlp extractor
  plugins and orchestration search hints through shared lock slots, with a
  configurable maximum concurrency (default 1) and queue timeout. Named solver
  sessions also share a per-session lock, and tracked sessions are destroyed
  when idle so their Chrome tabs/browser profiles are released.
- **NEW SCRAPER: Gosexpod.** Adds a Stash package for gosexpod.com covering
  `sceneByURL` (`/videos/<slug>--<id>.html`), `sceneByName`,
  `sceneByFragment`, `sceneByQueryFragment`, `performerByURL`
  (`/pornstars/indexpornstars.php?pornstar=<slug>`), `performerByName` and
  `performerByFragment`. Scene pages supply the title, description, date,
  duration, poster, linked performers, categories, tags and `Site` studio from
  the schema.org `VideoObject` JSON-LD and details block; performer pages
  supply the name and URL. Title search reads `/search/videos.php?q=<query>`
  cards and retries a shorter title query for older scenes. A matching
  `GosexPodIE` yt-dlp plugin extracts the signed MP4 sources and metadata.
- **NEW SCRAPER: inXXX.** Adds a Stash package for inxxx.com (KVS flashvars)
  covering `sceneByURL` (`/v/<slug>.xxx-video` and `/embed/<id>`),
  `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`, `performerByURL`,
  `performerByName` and `performerByFragment`. Scene pages supply the title,
  date, duration, poster, linked models and tags; model pages supply the name
  and URL; `/s/<query>/` search results supply the title, link, thumbnail and
  duration. The yt-dlp family extractor gains a matching `InxxxIE`.
- **NEW SCRAPER: CamSoda.** Adds a Stash package for camsoda.com covering
  scene and performer URL, name and fragment actions. Scene pages supply
  recorded model clips (`/<model>/media/<slug>/<id>`) and free exclusive
  videos (`/porn/video/<slug>`) with title, artwork, date, duration,
  description when present, performers and tags. Performer pages supply live
  model profiles (`/<model>`) and free-video pornstar profiles
  (`/porn/pornstar/<slug>`) with name, image, bio, country, eye/hair colour,
  aliases and tags. Title search combines `/search/video/<term>` clips and
  `/porn/search/<term>` free videos. The package ships yt-dlp extractors for
  free exclusive videos and free recorded clips; token-priced clips are
  metadata-only. Live cam rooms remain covered by yt-dlp's bundled
  `CamsodaIE` extractor.
- **NEW SCRAPER: APornVideo.** Adds a Stash package for apornvideo.com
  covering `sceneByURL` (`/video/` and `/embed/`), `sceneByName`,
  `sceneByFragment`, `sceneByQueryFragment`, `performerByURL` and
  `performerByFragment`. Scene pages supply the title, description, poster,
  upload date, duration, model and tags; `/porn/<slug>/` search pages supply
  scene-name result cards and a performer heading/URL. A matching `APornVideoIE`
  yt-dlp plugin extracts the HLS master playlist and metadata from the Next.js
  flight payload.

- **NEW SCRAPER: XXXi.PORN.** Adds a Stash package for xxxi.porn (KVS
  flashvars) covering `sceneByURL`, `sceneByName`, `sceneByFragment`,
  `sceneByQueryFragment`, `performerByURL`, `performerByName` and
  `performerByFragment`. Scene pages supply the title, date, duration, poster,
  linked models, categories and tags; model pages supply the avatar and listed
  facts; search results supply the title, link, thumbnail and duration. The
  yt-dlp family extractor gains a matching `XxxiIE` for `video` and `embed`
  URLs. Language subdomains such as `zh.xxxi.porn` share the same layout and
  are routed to the package, and scraped URLs stay on the site's own domain
  instead of the alias shown in its canonical link.

## 2026-12-17

- **UPDATED SCRAPER: XNXX.** `sceneByName` (scrape by title/search) now
  reloads the best match from its video page, so the description, tags,
  performers, studio and date are included instead of only the search result
  card's title, URL and thumbnail.
- **FlareSolverr guide.** Added `docs/SOLVERS.md` with a Stash and
  FlareSolverr Docker Compose example, the endpoint and timeout environment
  variables used by each package, proxy forwarding, clearance replay, and
  troubleshooting for crashed Chrome tabs, log-level credential leakage and
  egress failures. The README proxy section links to it.
- **Shared cookie store.** A new FlareSolverr solution now replaces earlier
  solver cookies for the same site even when the cookie domain changes between
  the bare domain and a `www` subdomain, so stale `cf_clearance` values are not
  replayed alongside the fresh one.
- **UPDATED SCRAPER: xHamster.** Title search now strips a leading numeric
  video id (for example `5200970 Painful anal sex ...` or a JDownloader
  `5200970_Title_720p.mp4` name) before querying and matching the best result,
  so filename-derived title searches find the scene instead of unrelated
  results. `fetch_video` no longer returns a desktop parse early while the
  description is missing: it falls back to the mobile page to fill `details`
  and retries the desktop page once when both lack it.
- **UPDATED SCRAPER: BoyFriendTV.** The Stash scraper and yt-dlp extractor now
  use separate named FlareSolverr sessions (`boyfriendtv` and
  `boyfriendtv-ytdlp`), avoiding the concurrent-tab crash that made the daily
  Stash and yt-dlp halves return empty/403 on cold runs. Both recreate a dead
  session once on browser/tab/connection failures and reuse a session created
  concurrently by a peer. The scraper also rewrites `cc.bftv.tv` and
  `cc.boyfriendtv.*` performer/search image URLs to the public
  `cc.boyfriendtv.com` host so Stash no longer gets HTTP 403 setting images.
  Added the additional BoyFriendTV mirror and redirect domains
  (`boyfriendtv.com`, `boyfriendtv3.com`, `bftv.gay`, `boyfriendtv.im`,
  `boyfriendtv.xyz`, `boyfriendtv.xxx`, `boyfriendtv.info`, `boyfriendtv.me`,
  `boyfriendtv.ws`) to the Stash YAML routing, manifest metadata and yt-dlp
  extractor alongside the existing mirrors, with `videos`, `embed`,
  `pornstars` and `creators` routes.

## 2026-12-15

- **NEW SCRAPER: Bang.** Adds a Stash package for bang.com, bangpremium.com
  and yngr.com (the shared Bang catalogue), replacing the community scraper.
  Scene, performer, group and gallery actions cover URL, name and fragment
  lookups where the site supports them. Scene and gallery pages supply the
  OpenGraph/JSON-LD title, description, date, duration, tags, performers,
  studio and movie link; performer profiles supply the avatar and facts, and
  DVD pages supply the synopsis, covers, tags and studio. Title search now uses
  `/search?term=` (the old `/videos?term=` path is Cloudflare-blocked) and
  hydrates scene result pages so scraping by title returns tags and
  descriptions instead of only search-card fields. Videos are members-only
  with preview clips, so the package is metadata-only with no yt-dlp extractor.
- **UPDATED SCRAPER: xHamster.** `sceneByName` (scrape by title/search) now
  reloads the best match from its video page, so the description, tags,
  performers, studio and date are included instead of only the search result
  card's title, URL, date and duration.

## 2026-12-14

- **NEW SCRAPER: Love4Porn.** Adds a Stash package for love4porn.com, a KVS
  tube. Scene actions cover URL, name, fragment and query fragment. Scene pages
  supply the title, artwork, description, duration, upload date, categories and
  tags; the site's keyword-derived "models" are filtered out instead of being
  reported as performers because they only repeat scene tags. Every page
  answers a Cloudflare challenge on most egress routes, so the shared KVS
  runtime now requests solver sites through FlareSolverr. The package ships a
  yt-dlp extractor for the 480p/720p MP4 sources.
- **NEW SCRAPER: CrazyPorn.** Scene and performer metadata for crazyporn.xxx,
  a KVS tube whose player embeds the Love4Porn player. Scene actions cover URL,
  name, fragment and query fragment, and performer actions cover URL, name and
  fragment. Scene pages supply the title, artwork, duration, upload date,
  categories, tags and cast; model pages supply the name. Cloudflare is handled
  through FlareSolverr like Love4Porn. The package ships a yt-dlp extractor
  that follows the embedded player.
- **NEW SCRAPER: Classic Retro Sex.** Adds a Stash package for
  classicretrosex.com, a free tube aggregator running the custom "phono"
  theme. Scene actions cover URL, name, fragment and query fragment; there are
  no performer pages, so no performer actions are offered. Scene pages supply
  the title, thumbnail, duration and tag list, and `/c/?...` related links
  redirect to the canonical `/?v=...` URL. Search cards carry no titles, so
  name and fragment lookups hydrate the leading results and retry with shorter
  leading-word queries. The site sits behind a Cloudflare managed challenge
  that rejects the configured proxy's browser fingerprint; the scraper uses
  `curl_cffi` browser impersonation and repeats a challenged proxied request
  directly, with FlareSolverr as a last resort. The package ships a yt-dlp
  extractor for the free HLS stream.
- **NEW SCRAPER: PornBimbo.** Scene and performer metadata for pornbimbo.com,
  a KVS tube. Scene actions cover URL, name, fragment and query fragment, and
  performer actions cover URL, name and fragment. Scene pages supply the title,
  artwork, description, duration, approximate upload date, the `Pornstars:` row
  and categories/tags; model pages supply the name, avatar, bio and profile
  list. Search uses the `?q=` form because the pretty search path answers 403.
  The package also ships a yt-dlp extractor for the free 480p/720p MP4 sources.
- **NEW SCRAPER: WorldPHQ.** Adds a Stash package for worldphq.com, a free
  tube aggregator running a custom "phono" theme. Scene actions cover URL,
  name, fragment and query fragment; the model hook is always empty and there
  are no performer pages, so no performer actions are offered. Scene pages
  supply the title, thumbnail and tag list. Search returns noisy catch-all
  listings for long titles, so name and fragment lookups retry with shorter
  leading-word queries. The site sits behind a Cloudflare managed challenge
  that rejects the configured proxy's browser fingerprint; the scraper uses
  `curl_cffi` browser impersonation and repeats a challenged proxied request
  directly, with FlareSolverr as a last resort. The package ships a yt-dlp
  extractor for the free HLS stream.
- **NEW SCRAPER: PeekVids.** Scene and performer metadata for peekvids.com.
  Scenes return the title, artwork, description, upload date, duration,
  pornstar(s), the related channel as the studio, and tags; pornstar profiles
  return the name and avatar. Scene search uses the site's own listing and
  performer search uses its autocomplete. The package also ships a yt-dlp
  extractor that replaces the stale bundled one, reading the direct MP4 sources
  from the site's `/v-alt/<id>` endpoint.
- **UPDATED SCRAPER: TNAFlix.** Title lookups now hydrate the best search
  result with the scene page, so tags, description, date, performers and image
  come back when scraping by name or filename instead of URL. Scene fragments
  also read Stash's `urls` list, and tags fall back to the page's hidden
  `video-data` JSON when badge markup is missing.
- **UPDATED SCRAPER: YouJizz.** Scene tags now split camel-case compound
  names before deduplication, so `GroupSex` becomes `Group Sex` and
  `HighDefinition` becomes `High Definition`. This stops the Scrape
  Orchestrator from showing the same Stash tag twice when a page carries both
  the compound and spaced/aliased form. The splitter lives in
  `xscrape_common.tags.split_compound_tag_name` and is opt-in, so sites with
  deliberate mixed-case tag names keep them.
- **Tag normalisation keeps MMF and FFM uppercase inside compound tags.**
  Shared tag normalisation now preserves `MMF` and `FFM` when they appear
  inside another string, for example `mmfthreesome` -> `MMFthreesome`,
  `ffmfun` -> `FFMfun` and `mmf/ffm` -> `MMF/FFM`, matching the existing
  embedded `BBC` handling. Standalone and space-separated forms were already
  uppercased.

## 2026-12-13

- **NEW SCRAPER: Subby Hubby.** Adds a Stash package for subbyhubby.com, a
  paid membership site whose public tour exposes trailer metadata. Scene
  actions cover URL, name, fragment and query fragment; performer actions cover
  URL, name and fragment. Scene pages supply title, release date, thumbnail,
  runtime, categories and featured models, with a fixed Subby Hubby studio.
  Tour search links are mapped from `/tour/updates/` to `/tour/trailers/`, and
  photo-only updates are skipped. Performer name search uses the direct model
  slug and falls back to the paginated model index. The free tour has no
  downloadable stream, so the package is Stash-only and ships no yt-dlp
  extractor.
- **NEW SCRAPER: GayXNow.** Adds a Stash package for gayxnow.com, a KVS tube
  running the "vxg" theme. Scene actions cover URL, name, fragment and query
  fragment; performer actions cover URL, name and fragment. Scene metadata
  comes from flashvars and the VideoObject JSON-LD (title, date, image,
  duration, categories, tags and cast with performer URLs); performer pages
  supply name, image, bio, origin, height, hair colour and measurements. The
  shared KVS yt-dlp extractor resolves the page's multi-resolution MP4
  sources.
- **The scrapers list keeps its heading fixed.** The title, description, search
  box and result count stay in place while the matrix scrolls in its own pane,
  with the column header sticky and the back-to-top button scrolling that pane.
- **Published searchable feature matrix.** The generated supported-features
  matrix now groups capabilities the way the community scraper list does:
  sites, scene, gallery, images, groups and performer actions (URL, name,
  fragment and query fragment), plus yt-dlp, Python, partial-title and
  last-update columns. Columns run name, sites, Python, scene, performer,
  images, gallery, groups, partial title, yt-dlp, last update and notes, and
  the Markdown matrix follows the same scene, performer, images, gallery,
  groups order. Site URLs sit behind an expand toggle and network
  subsites are always listed under the package name, with a single subsite
  hidden. Shared libraries are not listed as packages. The Markdown matrix
  remains available at
  `docs/SCRAPER-FEATURES.md`, and a static searchable page at
  <https://xeanalyth.github.io/xscrape/> loads the generated `scrapers.json`,
  so a release only regenerates the data, not the page.
- **UPDATED SCRAPER: PimpBunny.** `performerByName` reads the site's current
  Astro scoped model cards, so searches such as "Aria Taylor" return the model
  again instead of an empty list. The legacy card markup is still supported.
- **UPDATED SCRAPER: Aylo network (BangBros, Brazzers, Czech Hunter, Gay Wire,
  LetsDoeIt, Mofos, MyPervyFamily, Reality Kings, SexyHub, Stiefmutter,
  TouchMyWife, Why Not Bi and the other Aylo titles).** Performer name search
  no longer fails when the API returns a null `aliases` field, and scene name
  search orders candidates by word coverage (the shared title scorer) rather
  than raw similarity, matching the RedTube-family behaviour.
- **UPDATED SCRAPER: KVS.** The single sixteen-site `kvs` package is now a
  shared `_xscrape_kvs` runtime plus one package per site: 3Movs, Analdin,
  AveXXX, BabesTube, BDSMhole, HDTube, PornGem, Pornicom, PornTrex, RAT.XXX,
  SexVid, Sleazy N Easy, TrahKino, VikiPorn, XGroovy and Xozilla. The site
  YAMLs, Stash scraper IDs, actions and URL patterns are unchanged. Each site
  can now be installed, updated and disabled on its own, carries its own
  manifest metadata and feature-matrix row, and the shared yt-dlp extractors
  move with the runtime. The family is selected automatically for a KVS site
  package, and the daily live tests exercise each site's Stash scraper plus the
  merged extractors (the four sites with no free stream stay Stash-only).
  Remove the old `kvs` package after upgrading so Stash does not load duplicate
  YAMLs; `install.sh` removes it automatically.

- **Aylo-family runtime is self-contained.** The shared Aylo package now owns
  the catalogue client, instance-token cache, lodash-compatible URL slugger,
  search and fragment handling instead of importing the community `AyloAPI`
  helper or `py_common`. Aylo scrapers no longer fail with `ModuleNotFoundError:
  No module named 'AyloAPI'` when the community helper directory is absent.
  Requests honour `AYLO_PROXY` and per-site overrides such as
  `BRAZZERS_PROXY`, fall back to the standard proxy variables and `NO_PROXY`,
  retry a blocked page with browser impersonation when `curl_cffi` is
  available, and cache tokens atomically under `.state/aylo_tokens.json`.
  Behaviour is tunable through `AYLO_*` environment variables instead of a
  community `config.ini`.
- **UPDATED SCRAPER: SexyHub.** The package now runs through the shared
  `_xscrape_aylo` dispatcher instead of importing the community `AyloAPI` and
  `py_common` helpers. Scene and performer lookups keep working around the
  `sexyhub.com` challenge by reusing the Dane Jones token, and results still
  write back to each studio's own domain with `/modelprofile/` performer URLs.
- **UPDATED SCRAPER: 01Tube, AZNude, Burning Angel, DefineBabe, EastBoys,
  EPORNER, FapHouse, Fuxxx, Hot Guys Fuck, Kink, PornHat, PornZog, TeenTuber,
  WapBold, XVideos, YouJizz, RedTube and KVS.** Title lookups now score every
  search result by how many of the requested words it contains instead of
  falling back to the first hit. Middle-of-title and reordered queries (for
  example `Cock For Kleio` selecting `Big Black Cock For Kleio`) now find the
  right scene, and a search that returns only loosely related titles produces
  an empty result instead of the wrong scene. The matcher is shared as
  `xscrape_common.titles`.
- **UPDATED SCRAPER: AZNude, Bang Bros, BiGuysFuck, Darkness Porn, EPORNER,
  Family Strokes, Gay HD Porno, Porn Mega Load, SexyHub, SugarDaddyPorn, VXXX
  and KVS.** Package display names now follow how each site writes its own
  name, for example `Darkness Porn` instead of `Darknessporn`, `Bang Bros`
  instead of `BangBros`, `Gay HD Porno` instead of `GayHDPorno` and `Porn Mega
  Load` instead of `PornMegaload`. The KVS entries for AveXXX, PornTrex,
  Sleazy N Easy and VikiPorn are aligned the same way. Manifest ids stay
  lowercase and match the package directories; the Stash scraper IDs (YAML
  filenames) are unchanged.
- **Installed package directories use the manifest id.** `install.sh` installs
  each package under `<scrapers path>/xscrape/<manifest id>/`. Manifest ids are
  lowercase and equal the repository directory (for example `pornhub/`,
  `12milf/`), so the installed directory name matches the package source and is
  predictable. `install.sh` also removes directories from the older layout.
  Stash's package manager addresses an installed package by its manifest id,
  so uninstalling or updating an xscrape package from the Stash UI previously
  failed with `reading manifest file ".../12MILF/manifest": no such file or
  directory`. Scraper IDs are unchanged — those still come from the YAML
  filename.
- **Package manifests record their published source.** Every scraper manifest
  now sets `source_repository` to the xscrape index. Stash's package status
  check lists the source repository of each installed package, and an empty
  value produced a recurring `Get "": unsupported protocol scheme ""` warning.
  Packages installed from the published index now also resolve their upgrade
  state correctly.
- **UPDATED SCRAPER: xRedWap, HQPorner, BoyFriendTV.** These sites report an
  age gate or uncleared Cloudflare challenge as a normal miss, so the Scrape
  Orchestrator no longer logs one ERROR line per scene. The two solver-backed
  sites also cap the direct request plus solver attempt inside the
  orchestrator's 45-second budget (tunable with
  `XREDWAP_FLARESOLVERR_TIMEOUT_MS` / `HQPORNER_FLARESOLVERR_TIMEOUT_MS`).
- **UPDATED SCRAPER: PornZog.** The shared proxy intermittently answers
  `CONNECT 503`; when no proxy was requested explicitly the scraper retries the
  page directly. Pages without `og:image` get the deterministic `tn1`
  thumbnail for their video id.
- **UPDATED SCRAPER: RedTube, Nuvid, Thumbzilla, XNXX, XXXBunker, XVideos,
  TNAFlix, WapBold, ManPorn, DefineBabe, PornFlip and KVS.** Sites now treat a
  404 for an empty query as an empty result set. The same packages capture the
  HTTP status from the curl path, which the old `curl -f` wrapper discarded.
- **UPDATED SCRAPER: YouPorn.** A removed `/watch/<id>/` or a `/search/` query
  with no matches now returns an empty scene or result list. The script already
  emitted valid JSON on failures.
- **UPDATED SCRAPER: iPornTV.** A search 404 is treated as no results, and an
  unexpected Stash-action error prints an empty fragment instead of exiting
  with no stdout (which Stash reported as `EOF`).
- **UPDATED SCRAPER: GayHDPorno.** HTTP 448 (Cloudflare custom block), 429 and
  503 on the search route are retried with a short backoff before the error is
  surfaced.
- **UPDATED SCRAPER: ManyVids.** A detail endpoint 403 plus the existing
  404/410 now count as an unavailable video, so the next search result is tried
  without an error line.
- **UPDATED SCRAPER: iXXX, NastyClub, RealityLovers.** iXXX returns an empty
  fragment instead of raising, and NastyClub/RealityLovers no longer print a
  no-match message to stderr (which Stash logs at ERROR) when the site simply
  has no matching scene.
- **UPDATED SCRAPER: Vxxx.** A fragment's URL is only read as a Vxxx id when
  the host is `vxxx.com`, so a `/videos/17/…` URL from another site no longer
  fetches video id 17.
- **UPDATED SCRAPER: InPorn, StepRoleplay.** Their internal request timeout
  dropped from 30 to 20 seconds so a stalled request cannot consume the
  orchestrator's 45-second per-scraper deadline.
- **NEW SCRAPER: Hotntubes.** Scenes from `hotntubes.com/to/<id>-<slug>.html`
  now scrape their title, artwork and tag links, with title search through the
  site's `/top/<query>` listing. A local yt-dlp extractor handles the direct
  MP4 (the advertised HLS manifest answered HTTP 403). The site exposes no
  performers, studio, description, date or duration.
- **UPDATED SCRAPER: Sleazyneasy.** The site's `/search/` path sits behind a
  Cloudflare challenge, so every title lookup returned HTTP 403. Search now
  uses the site's unblocked listing endpoint (`latest-updates/?q=…`) and reads
  its `div.thumb` result cards, which differ from the old `div.item` markup.
  Scene-name lookups return results again.
- **UPDATED SCRAPER: RedTube.** Title lookups used to fall back to the
  first search result whenever no title matched exactly or as a prefix, so a
  middle-of-title or reordered query (for example `bellatrix taboo encounter`)
  could return a completely unrelated scene. Results are now scored by the
  share of the wanted words they contain, and a lookup returns no scene
  instead of a wrong one when nothing matches confidently.
- **UPDATED SCRAPER: Faplane.** A local extractor now handles
  `faplane.com/video/<id>/<slug>` and reads the public video API for the real
  title, duration, upload date and poster; yt-dlp previously fell through to the
  generic HTML5 extractor, which reported a filename-derived title. The scene
  page's schema.org `VideoObject`, OpenGraph tags and `<video>` element are the
  fallback when the API is unavailable.
- **UPDATED SCRAPER: KVS.** Scenes whose preview is served from the
  `mjedge.net` screenshot CDN now embed the image as a `data:` URI at scrape
  time. Stash refetches scene images without the page's Referer, and that CDN
  intermittently answered the refetch with HTTP 403; embedding removes the
  second request. Other image hosts are left as ordinary URLs.
- **UPDATED SCRAPER: KVS.** Model pages that dropped the `bm-right` wrapper
  around the headline now parse their name instead of
  falling back to the page title (`Alisa Ford's - 4 Movies`), and a trailing
  possessive `'s` no longer prevents an exact-name match when a model page
  titles the performer that way.
- **UPDATED SCRAPER: YouJizz.** A failed or removed scene page now prints valid
  JSON (`{}` or `[]`) and exits 0 instead of exiting with empty stdout, so
  Stash reports a normal miss rather than
  `could not unmarshal json from script output: EOF`.
- **UPDATED SCRAPER: ManyVids.** A 404/410 from the video detail endpoint is
  now treated as a miss: `sceneByURL` returns an empty fragment, and a
  fragment/title lookup skips the deleted search result and tries the next one
  instead of failing the whole scrape.

- **UPDATED SCRAPER: TNAFlix.** Scene pages tag performers in the detail
  badge row (`badge-kiss` profile links), so `sceneByURL`,
  `sceneByName` and the fragment actions now return them. The description is
  read from schema.org JSON-LD and falls back to the page's
  `video-detail-description` paragraph when the JSON-LD omits it, so scenes
  whose markup only carries the paragraph no longer scrape with empty details.
  The `No description provided` placeholder is treated as no description, and
  profile pages that serve the site's generic `avatar_male.png` placeholder no
  longer return it as the performer image.
- **UPDATED SCRAPER: Tube BDSM.** Destination metadata: The `/out/` token is now decoded and the
  destination page is parsed for title, description, date, duration, image,
  performers, tags and studio, instead of trusting the first Tube BDSM search
  result. A card is used only when its token decodes back to the same
  destination, so a similarly titled but unrelated video can no longer supply
  the metadata. Direct destination URLs are also accepted by the CLI.
- **UPDATED SCRAPER: ZenPorn.** Performer parsing: ZenPorn publishes JSON-LD `actors` as a JSON
  string, often the literal `"[]"`; it is now decoded instead of being
  iterated as characters, which previously produced performers named `[` and
  `]`. Pages that name nobody now fall back to a conservative
  `with`/`starring` clause in the title, accepting only capitalised 1–4 word
  names.
- **UPDATED SCRAPER: YouPorn.** Script output and name search: Every Stash action now prints
  valid JSON even when the page request or parse fails, so a blocked or
  removed page reports zero results instead of `could not unmarshal json from
  script output: EOF`. `sceneByName` and `performerByName` return the list
  shapes Stash expects instead of a single object, fixing
  `cannot unmarshal object into Go value of type []models.ScrapedScene` and
  `[]models.ScrapedPerformer` errors. youporn.com blocks Australian traffic
  (deep links redirect to the homepage), so scraping needs an egress outside
  the blocked region; this is now noted in the package metadata and README.
- **UPDATED SCRAPER: LoyalFans.** Scene fragments: `sceneByFragment` and
  `sceneByQueryFragment` are now declared, so Stash's Scrape button and the
  Scrape Orchestrator reuse the scene URL they already hold. The site has no
  public title search, so a title-only fragment still returns no match.
- **Scraper names are prefixed with `XS: `.** Every scraper YAML now uses a
  quoted display name such as `"XS: Xozilla"`, so Stash and the Scrape
  Orchestrator show `xozilla (XS: Xozilla)`. Community scrapers keep their
  unprefixed names, making the xscrape entries easy to tell apart. Package
  names, manifest IDs, ZIP filenames and installed scraper IDs are unchanged.

## 2026-12-12

- **Punishworld.** New scene and performer scraper for punishworld.com
  (`sceneByURL` including `/embed/<id>`, name, fragment and query-fragment,
  plus `performerByURL`, name and fragment), a local yt-dlp extractor for the
  free nosofiles MP4 streams, and live-test coverage.
- **Consistent package IDs.** Every package manifest now uses the site's
  display name as its `id` (`youporn` → `YouPorn`, `01tube` → `01Tube`,
  `roccosiffredifilms` → `RoccoSiffrediFilms`, `xcavy` → `XCavy`), matching
  the scraper `name`. Package directories, scraper YAML filenames and installed
  scraper IDs are unchanged, so existing Stash scrapers keep their identity;
  the package index, catalog, zip filenames and `--scrapers <id>` selection use
  the new IDs.
- **BoyFriendTV cold solves.** The Stash scraper's FlareSolverr window is now
  120 seconds instead of 45, so an unattended cold Cloudflare solve (about
  85-90 seconds) can finish. `BOYFRIENDTV_FLARESOLVERR_TIMEOUT_MS` overrides
  the window for both the Stash scraper and the yt-dlp extractor. The live-test
  harness now accepts a per-package `stash_timeout`, and BoyFriendTV uses
  120 seconds.
- **TPorn title lookups return full scene metadata.** `sceneByName`,
  `sceneByFragment` and `sceneByQueryFragment` used to return only the search
  result card, so the best match was applied without tags, performers, studio,
  date or details. The best match is now re-read from its video page, which
  also fixes TPorn scenes scraped by filename in the Scrape Orchestrator.
  Video pages without a `Source:` row now use the hosting `Site:` as the
  studio, and slash-doubled TPorn URLs match the scene/performer URL patterns.
- **FlareSolverr clearance replay.** Solver-backed script scrapers now store
  the cookies from a successful solve (including `cf_clearance`) with the
  solver's exact User-Agent and the proxy that solved it. Later requests reuse
  that header through the scraper's direct HTTP client only on the same egress,
  so one solve keeps working without re-solving while a clearance is valid.
  Ordinary scrapes and the Netscape export never see solver-bound entries.

## 2026-12-11

- **FlareSolverr uses the proxy.** Solver-backed scrapers and yt-dlp
  extractors (BoyFriendTV, HQPorner, Rule34Video, YouSex, xRedWap) now forward
  the configured proxy to FlareSolverr's browser, so challenge solves use the
  same egress as direct requests instead of the Stash host's own IP. The
  FlareSolverr API call itself still bypasses the proxy, and `NO_PROXY` hosts
  are solved directly.
- **Installer dependency repair.** `install.sh --install-deps` now installs
  every runtime module the container's Python is missing instead of only
  `curl_cffi`, so a base image without `PyYAML` no longer reports
  `Missing: yaml` on every run.
- **Index scraper CLI.** Every package now accepts `--index [URL]` and prints
  the content URLs and titles found on that index or home page. Live-test
  targets can be refreshed without editing the scraper; the option reuses the
  package's Stash YAML/manifest URL patterns, supports per-package
  `metadata.index_url`/`index_urls` overrides and JavaScript-site providers,
  and honours the standard proxy environment. Each package exposes it from its
  own site script, so no separate wrapper file is needed.
- **Script-only scrapers.** The remaining YAML `scrapeXPath`/`scrapeJson`
  actions in Bi Guys Fuck, Sugar Daddy Porn, ManyVids, GayHDPorno, Kink and
  Pornhub were rewritten as `--stash` script scrapers. Every packaged action
  now runs through a script, and a test guards against YAML parsers returning.
- **MyVidster name search.** `sceneByName` is now exposed with strict title
  filtering, so distinctive performer names work without returning loosely
  related bookmarks. MyVidster profile pages belong to bookmarkers, not
  performers, so the package still has no performer actions; that limitation
  is recorded in its manifest and README.
- **One installer.** `install.sh` replaces the separate scraper, container
  setup and extractor installers. Extractor-only is the default; add
  `--stash-local PATH` or `--stash-container NAME` to install Stash scrapers.
  Select packages with `--scrapers`, list coverage with `--list`, and install
  missing runtime dependencies with `--install-deps`.
- **Stash UI is the recommended way to install scrapers.** The README now
  points at Stash's own package manager first, with the script documented for
  development and direct-management setups.
- **More reliable package updates.** Stash compares each package's version and
  date, so it now detects and offers updates without re-downloading unchanged
  packages.
- **One yt-dlp extractor package.** Extractors are installed as a single
  `xscrape` package instead of one directory per site, and re-running the
  installer removes the old per-site directories.
- **Better site sessions.** A shared cookie store keeps self-issued sessions
  across restarts, improving sites that gate content behind a session. Used by
  iXXX, Rule34Video, PornDoe and BoyFriendTV.
- **BoyFriendTV** now handles the Australian age gate through FlareSolverr, and
  its yt-dlp extractor follows the current HLS source.
- **Local-first defaults.** The default Stash GraphQL endpoint is now
  `http://127.0.0.1:9999/graphql`; hosts can override it with
  `STASH_GRAPHQL_URL`.
