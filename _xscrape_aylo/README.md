# xscrape Aylo family

Shared runtime for the xscrape Stash packages that scrape Aylo-network sites
through the Aylo catalogue API. Site packages carry only their YAML and a thin
entry point; URL rewriting, studio-name fixes and dispatch live here.

Supported sites:

- BangBros
- Brazzers
- Czech Hunter
- Gay Wire
- LetsDoeIt
- Mofos
- MyPervyFamily
- Reality Kings
- TouchMyWife
- Why Not Bi

## Layout

```text
_xscrape_aylo/
  xscrape_aylo.py    shared dispatch and Stash protocol handling
  aylo_sites.py      per-site domains, URL preparation and post-processing
```

A site package imports the family from its sibling directory:

```python
from xscrape_aylo import main_for

sys.exit(main_for("brazzers"))
```

Every entry point accepts the standard explicit Stash form
`--stash <camelCaseOperation>` and reads the JSON fragment from stdin.

## Dependencies

The family uses the community `AyloAPI` helper for instance-token discovery
and API parsing, and `py_common` for logging and Stash types. Local packages
are not given the community helper directory on `sys.path`, so the runtime
adds it explicitly (looking for `community/AyloAPI` next to the installed
`xscrape` directory).

`AyloAPI` caches per-domain instance tokens in
`community/AyloAPI/aylo_tokens.json`. A stale or rejected token is refreshed
from the site homepage when possible.

## URL handling

Aylo's API returns canonical `brand.com/scene/<id>/<slug>` links, but several
brands use different public routes. The site rules translate those links:

| Site | Public route / fix |
| --- | --- |
| BangBros | `/video/`; Sex Selector and Virtual Porn keep their own hosts |
| Brazzers | `/video/` and `/pornstar/`; VR releases use `brazzersvr.com` |
| Czech Hunter | `bigstr.com` links map to Czech Hunter, Debt Dandy or Dirty Scout |
| Gay Wire | `gaywire.com`, with Guy Selector on its own host |
| LetsDoeIt | DoeGirls links redirect to LetsDoeIt |
| Mofos | `mofos.com`, except I Know That Girl |
| MyPervyFamily | legacy `/en/video/` links redirect to the current id |
| Reality Kings | `realitykings.com`, except Look At Her Now |
| TouchMyWife | legacy `/en/video/` links redirect to the current id |
| Why Not Bi | flattens the API's "WhyNotBy" parent and filters Men results |
