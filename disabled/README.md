# Disabled scraper packages

Packages here are deliberately not installed by `install-scrapers.sh`:
the installer only looks one level below the repository root, so directories in
`disabled/` are skipped.

Currently disabled:

| Package | Reason |
| --- | --- |
| `porn300` | Slow on fragment/name tests; site not used much. |
| `spankbang` | Cloudflare/TLS challenge and repeated 45-60s timeouts; site not used much. |

## Re-enable

```sh
mv disabled/porn300 .
mv disabled/spankbang .
./install-scrapers.sh
```

