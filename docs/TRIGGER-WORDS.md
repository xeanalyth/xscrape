# Scraper trigger words

Scrape Orchestrator's **Keyword Triggers** pair a scraper with whole words or
phrases found in a scene path. When one of those words appears in a filename,
Orchestrator runs that scraper in its zero tier.

Each xscrape package advertises its default trigger words in its package
manifest so Orchestrator can seed that table without hand-maintaining brand
aliases.

## Manifest contract

Trigger words live only in the `metadata.trigger_words` list of the package
`manifest`:

```yaml
id: <package-id>
name: "Example Site (XS)"
metadata:
  description: Scene and performer metadata for example.com.
  category: studio
  trigger_words:
  - ExampleSite
  - Example Site
  preferred_phase: 2
```

`metadata.trigger_words` is a non-empty YAML list of strings. Keep entries
specific to the site, trim whitespace, and avoid case-insensitive duplicates.
Include both joined and spaced forms for multi-word brands (`ExampleSite`,
`Example Site`) because Orchestrator's matcher does not split CamelCase. Avoid
generic terms that would select the scraper for unrelated library files.

Do not add a script-level `trigger_words()` function or `--trigger-words` CLI
flag: the manifest is the single source of truth for the installed package.

The same metadata block also records the scraper's role for the feature matrix
and Orchestrator priority:

- `metadata.category`: `studio` for a specific studio or brand; `network` for
  a scraper covering more than two studios; `marketplace` for a storefront or
  clip marketplace; or `aggregator` for a multi-studio tube or index.
- `metadata.preferred_phase`: the preferred Scrape Orchestrator phase. Use `2`
  for `studio` and `network` packages and `3` for `marketplace` or `aggregator`
  packages.

## How Orchestrator discovers the list

The installed package id is the lowercase package directory name and the
manifest `id` (the same id Stash reports in `listScrapers`). For each installed
xscrape package:

1. Locate the package directory under the Stash scrapers root, for example
   `<scrapers path>/xscrape/<package-id>/`.
2. Read `<package-dir>/manifest` as YAML and take
   `metadata.trigger_words` when it is a non-empty list of strings.
3. Use the list as the default row for that scraper in the Keyword Triggers
   table:

   ```json
   {"scraper": "<package-id>", "keywords": ["ExampleSite", "Example Site"]}
   ```

Skip packages without `metadata.trigger_words` or with an empty list so shared
runtime packages do not appear in the table. Orchestrator can read
`metadata.preferred_phase` from the same manifest to pick its initial phase.
