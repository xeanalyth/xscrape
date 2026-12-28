# Scraper trigger words

Scrape Orchestrator's **Keyword Triggers** pair a scraper with whole words or
phrases found in a scene path. When one of those words appears in a filename,
Orchestrator runs that scraper in its zero tier.

Each xscrape package can advertise a default set of trigger words so
Orchestrator can seed that table without hand-maintaining brand aliases.

## Scraper contract

A package exposes its defaults in two equivalent ways:

1. A module-level function `trigger_words()` in the package's site script,
   returning a list of strings.
2. A `--trigger-words` CLI flag on the same script. It prints a JSON array of
   strings to stdout and exits `0`. It must not read Stdin, perform network
   requests or depend on proxy settings.

```sh
python3 scrapers/<site>/<site>_scraper.py --trigger-words
["ExampleSite", "Example Site"]
```

The shared helper `xscrape_common.triggers.run_trigger_words_cli()` handles the
flag, trims whitespace and removes case-insensitive duplicates. Site scripts
call it before their regular argument parser, like `run_index_cli()`.

Trigger words should be brand or site names that identify the scraper in a
filename. Include both joined and spaced forms for multi-word brands
(`BiGuysFuck`, `Bi Guys Fuck`) because Orchestrator's matcher does not split
CamelCase. Avoid generic terms that would select the scraper for unrelated
library files. The rollout is progressive: packages without the flag simply
have no advertised defaults yet, and the keyword list can still be edited in
Orchestrator.

## How Orchestrator discovers the list

The installed package id is the lowercase package directory name and the
manifest `id` (the same id Stash reports in `listScrapers`). For each installed
xscrape package:

1. Locate the package directory under the Stash scrapers root, for example
   `<scrapers path>/xscrape/<package-id>/`.
2. Find the site script from the package `manifest` `files:` list (the
   `*_scraper.py` entry) or from the script referenced by its Stash YAML.
3. Run `python3 <package-dir>/<site>_scraper.py --trigger-words` with a short
   timeout and no Stdin input.
4. When it exits `0`, parse stdout as a JSON array of strings. If the list is
   non-empty, use it as the default row for that scraper in the Keyword
   Triggers table:

   ```json
   {"scraper": "<package-id>", "keywords": ["ExampleSite", "Example Site"]}
   ```

Ignore non-zero exits, timeouts and empty lists so packages that have not
adopted the option yet are simply skipped. Other orchestrator code can also
import the site script and call `trigger_words()`, but the CLI is the stable
interface across the installed packages.
