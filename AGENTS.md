# Scraper Development Guidelines

## Network access

This machine is in Australia. Several adult sites geo-block, age-gate, or return
different content to Australian IPs.

- Use the configured proxy for external network calls and live scraper tests by
  default.
- Honour the standard proxy environment variables (`HTTPS_PROXY`, `HTTP_PROXY`,
  `ALL_PROXY`, and their lowercase forms) in scraper code.
- Support a site-specific override such as `<SITE>_PROXY` where practical.
- Do not hard-code proxy credentials or addresses in source files.
- If a site works only through the proxy, document that in the package README or
  manifest notes.
- When testing from the shell, set the proxy environment variables for the
  command rather than bypassing them.

### No-proxy hosts and networks

These must bypass the proxy:

- `localhost`, `127.0.0.1`, `::1`
- Anything on `10.10.x.x` (`10.10.0.0/16`)
- `flaresolverr`
- `jellyfin`

For example:

```sh
NO_PROXY="localhost,127.0.0.1,::1,10.10.0.0/16,flaresolverr,jellyfin"
no_proxy="$NO_PROXY"
```
