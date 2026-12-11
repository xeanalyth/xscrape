---
name: yt-dlp Upgrade Audit
description: Upgrade yt-dlp in the local daemon virtualenv, diff official extractors between releases, map changes to xscrape packages, and record relevant findings in docs/BACKLOG-ARCHIVE.md.
---

# yt-dlp upgrade audit

Use this skill when asked to upgrade yt-dlp for the local downloader daemon,
audit extractor changes after an upgrade, or check whether a new yt-dlp release
affects an xscrape plugin or Stash scraper.

The deliverable is: the daemon virtualenv on the requested yt-dlp version, a
reviewable extractor delta, and a dated update to `docs/BACKLOG-ARCHIVE.md` when
anything is relevant.

## Local paths

Host-specific details — the daemon virtualenv, config, plugin root, systemd
unit and reload endpoint — are documented in `docs/LOCAL-ENVIRONMENT.md`. That
file is local-only and gitignored. Read it before running this skill and export:

```sh
export YTDLP_BIN="<yt-dlp binary from the local notes>"
export DAEMON_URL="<reload endpoint base from the local notes>"
export DAEMON_UNIT="<systemd unit from the local notes>"
```

The commands below use these variables.

## Ground rules

- Run from the repository root.
- The local daemon and reference trees are read-only **except** for this
  specific task. This skill may only change the yt-dlp distribution inside the
  daemon virtualenv and ask the daemon to reload. Never edit the daemon source,
  config, plugins or the Stash database.
- Never hard-code proxy credentials or addresses. The scripts read `.env.dev`
  (gitignored) and the standard proxy environment variables. Do not echo the
  file contents.
- `logs/` and `/tmp` are fine for working files.
- Reloading the daemon **interrupts and requeues active downloads**. Check the
  queue first and get user confirmation before using `--force-reload`.
- Upgrading only yt-dlp does not require re-applying the daemon's
  `yt-dlp-stash` patch; that patch belongs to the `yt-dlp-stash` plugin. Re-apply
  it only if `yt-dlp-stash` itself was reinstalled or upgraded.
- Record what was actually verified. If the reload was deferred or a live
  download test was not run, say so.

## Step 1 — Preflight

Capture the installed version and queue state:

```sh
cd /home/jared/xscrape
export NO_PROXY="localhost,127.0.0.1,::1,10.10.0.0/16,flaresolverr,jellyfin"
export no_proxy="$NO_PROXY"

"$YTDLP_BIN" --version
curl -s --noproxy '*' "$DAEMON_URL/api/status" |
  python3 -c "import json,sys; d=json.load(sys.stdin); print(d['daemon'], d['counts'])"
systemctl is-active "$DAEMON_UNIT"
```

Note whether the daemon has `RUNNING` downloads. Do not reload while they are
active unless the user agrees.

## Step 2 — Upgrade

The helper resolves the latest release from PyPI, installs it into the daemon
virtualenv, verifies the import, and reloads the daemon only when it is idle.
Pass the virtualenv path from the local notes:

```sh
# Stable channel (default; safe choice for production)
python3 .opencode/skills/ytdlp-upgrade/scripts/upgrade_ytdlp.py --venv <daemon-venv> --dry-run
python3 .opencode/skills/ytdlp-upgrade/scripts/upgrade_ytdlp.py --venv <daemon-venv>

# Nightly build, useful when stable is already current and you still need to
# inspect unreleased extractor changes
python3 .opencode/skills/ytdlp-upgrade/scripts/upgrade_ytdlp.py \
  --venv <daemon-venv> --channel nightly --dry-run
python3 .opencode/skills/ytdlp-upgrade/scripts/upgrade_ytdlp.py \
  --venv <daemon-venv> --channel nightly

# Pin a version / roll back
python3 .opencode/skills/ytdlp-upgrade/scripts/upgrade_ytdlp.py \
  --venv <daemon-venv> --version 2026.12.06
```

Useful flags:

| Flag | Purpose |
| --- | --- |
| `--venv PATH` | Virtualenv to install into (see the local notes) |
| `--dry-run` | Print the resolved target and current version; change nothing |
| `--channel stable\|nightly` | Select the PyPI stable release or the newest published build (including nightlies) |
| `--version X` | Install an explicit version; also the rollback path |
| `--no-reload` | Install only; leave the running daemon on the old module |
| `--force-reload` | Reload even with active downloads (interrupts/requeues them; confirm first) |
| `--json` | Machine-readable result |

If the script reports `deferred` because downloads are running, do not force it
on your own. Either wait for the queue to drain and re-run, or tell the user the
new version is installed but not active yet.

Check that the daemon's plugin stack still imports after the upgrade:

```sh
<daemon-venv>/bin/python - <<'PY'
import yt_dlp
import yt_dlp_plugins.postprocessor.stash as stash
print("yt-dlp", yt_dlp.version.__version__)
print("stash postprocessor", stash.__file__)
PY
```

`yt-dlp-stash` installs a postprocessor, not a top-level `yt_dlp_stash`
module; import `yt_dlp_plugins.postprocessor.stash` instead.

## Step 3 — Build the extractor delta

Diff the previous version against the new one. The helper downloads both wheels
from PyPI, compares every bundled extractor, reports added/removed/modified
modules and core changes, and maps each change to xscrape packages.

```sh
python3 .opencode/skills/ytdlp-upgrade/scripts/extractor_diff.py \
  --from <old-version> \
  --to <new-version> \
  --out /tmp/ytdlp-audit.md
```

`--from` defaults to the baseline recorded by the last upgrade in
`logs/ytdlp-upgrade-last.json`; `--to` defaults to `$YTDLP_BIN --version`.
Nightly runtime versions are automatically mapped to their exact PyPI release
names (`2026.12.08.232658` → `2026.12.8.232658.dev0`). Examples:

```sh
python3 .opencode/skills/ytdlp-upgrade/scripts/extractor_diff.py --from 2026.12.6
python3 .opencode/skills/ytdlp-upgrade/scripts/extractor_diff.py \
  --from 2025.04.30 --to 2026.12.06 --json
```

The script looks for relevance using four signals:

1. a local plugin with the same extractor module name
   (`<package>/yt_dlp_plugins/extractor/<module>.py`);
2. an explicit `yt_dlp.extractor.<module>` import;
3. a changed extractor class name referenced by the package;
4. a changed extractor domain mentioned anywhere in the package.

Always review the automatic matches by hand. A domain match can be incidental
(for example a CDN shared by many sites), and a vendored local copy can diverge
from the official code. Also inspect the core files in the report:
`extractor/common.py`, `utils/*` and `YoutubeDL.py` changes can affect local
plugins even when no extractor module matches.

For each relevant change, read the actual diff between the extracted wheels.
The script keeps them under `/tmp/xscrape-ytdlp-audit/`:

```sh
diff -u /tmp/xscrape-ytdlp-audit/yt_dlp-<old>/yt_dlp/extractor/<module>.py \
        /tmp/xscrape-ytdlp-audit/yt_dlp-<new>/yt_dlp/extractor/<module>.py
```

Assess the impact:

- **Official extractor vendored or adapted by an xscrape plugin** — compare the
  local copy with the new official code, then decide whether to port the change.
- **Official extractor only** — check whether the Stash YAML/script mirrors the
  parsing that changed. The Stash scraper is independent of yt-dlp.
- **Core helper change** — check local plugins for the affected helper and
  whether the signature or behaviour changed.
- **Unrelated site or removed extractor** — ignore, but note it in the audit if
  it is surprising.

## Step 4 — Update `docs/BACKLOG-ARCHIVE.md`

Audits are historical, so they go in the archive, not the open backlog. Both
backlog files are local-only working documents and are gitignored.

The archive already has an "Official yt-dlp extractor audit" section. Extend
it rather than starting a new top-level section.

- Add a dated subsection, or extend the existing audit bullet list, with the
  old → new versions and whether the version came from stable or nightly.
- Summarise each relevant change with the extractor name, the behavioural
  change, and the xscrape package/action it could affect.
- State explicitly when there are **no** xscrape-relevant extractor changes;
  that is a useful result, not an empty one.
- Record any action taken (re-vendored code, added a fallback, deferred reload)
  and anything still pending.
- If a local plugin is still pinned to an older official extractor, record the
  version gap and whether it matters.
- Do not invent a fix or claim a live test passed. Write "not yet retested" when
  that is the case.
- Keep existing history; do not replace the previous audit.

## Step 5 — Reload and verify

If Step 2 deferred the reload because downloads were running, reload once the
queue is idle (this is safe when `RUNNING` is 0):

```sh
curl -s --noproxy '*' -X POST "$DAEMON_URL/api/reload-plugins"
```

With confirmation only:

```sh
curl -s --noproxy '*' -X POST "$DAEMON_URL/api/reload-plugins?force=1"
```

A successful reload returns `202 {"result": "restarting"}`. Then verify:

```sh
"$YTDLP_BIN" --version
systemctl is-active "$DAEMON_UNIT"
curl -s --noproxy '*' "$DAEMON_URL/api/status" | head -c 400
docker logs --since 5m stash 2>&1 | grep -iE 'error|scraper|reload' | tail
```

If the HTTP reload fails, the daemon's supported fallback is a systemd restart:

```sh
sudo systemctl restart "$DAEMON_UNIT"
```

Ask before restarting if the queue is busy. Finally, run a small yt-dlp
simulate against a known target for any affected package, for example:

```sh
"$YTDLP_BIN" --simulate --no-warnings \
  --plugin-dirs <daemon-plugin-root> '<scene-url>'
```

The daemon plugin root is in `docs/LOCAL-ENVIRONMENT.md`. Never run this through
a stripped environment; keep the proxy variables set.

## Step 6 — Tooling check

The scripts are stdlib-only and target Python 3.9+. After editing them:

```sh
python3 -m py_compile \
  .opencode/skills/ytdlp-upgrade/scripts/upgrade_ytdlp.py \
  .opencode/skills/ytdlp-upgrade/scripts/extractor_diff.py
git diff --stat
git status --short .opencode/skills/ytdlp-upgrade docs/BACKLOG-ARCHIVE.md
```

Only the skill files and `docs/BACKLOG-ARCHIVE.md` should be modified in
the repository. The daemon changes are limited to the virtualenv installation.

## Final report to the user

Summarise:

- old → new version and channel (stable/nightly);
- whether the daemon was reloaded, deferred, or still needs a restart;
- counts and names of extractor changes;
- any xscrape package affected and the action taken;
- what was written to `docs/BACKLOG-ARCHIVE.md`;
- anything pending (live retest, re-vendoring, rollback to stable).
