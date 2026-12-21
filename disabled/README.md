# Disabled scraper packages

Packages here are deliberately not installed by `install.sh`: the installer
only reads packages under `scrapers/`, so directories in `disabled/` are
skipped.

Currently disabled:

| Package | Reason |
| --- | --- |
| `porn300` | Slow on fragment/name tests; site not used much. |
| `pornzog` | Domain is offline (NXDOMAIN, no resolver response) as of 2026-12-21. |
| `spankbang` | Cloudflare/TLS challenge and repeated 45-60s timeouts; site not used much. |

## Re-enable

```sh
mv disabled/pornzog .
mv disabled/porn300 .
mv disabled/spankbang .
./install.sh --stash-container stash
```

