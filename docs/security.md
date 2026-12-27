# Security and privacy

## Outbound requests

Every provider request and relayed image goes through `atlas_core/net.py`:

- HTTPS on port 443 only, with no credentials in the URL.
- The host must be on that source's exact allowlist. Shared hosts such as S3 also need a path prefix. Redirects are checked again.
- All resolved addresses must be public, and the connection goes to the address that was checked, which defeats DNS rebinding.
- Size and time limits, including on decompressed data. XML is parsed with entity expansion refused.

With `OUTBOUND_HTTPS_PROXY`, the proxy resolves names. The allowlist still applies; the address check becomes the proxy's job.

The media endpoint accepts an observation id, never a URL. The image type is decided from the bytes, so HTML or SVG cannot pass as an image.

## Inbound requests

- Parameterized SQL throughout; every input has a type and a bound.
- Limits per client in the API, with a backstop in nginx. Client addresses are stored only as short-lived hashes.
- A nonce-based Content Security Policy, and no cross-origin access unless `CORS_ORIGINS` is set.
- Containers run as non-root with a read-only filesystem where possible. The database network has no route to the internet.

## Administration

There is one shared token, `ADMIN_TOKEN`. Without one of at least 24 characters, the admin API stays closed. Guessing is throttled. The audit log therefore records "admin", not a person: put single sign-on in front of `/admin` and `/api/v1/admin` if several people need separate identities.

An administrator can add feed hosts. Host names that are IP addresses or internal names are refused, and the address check above applies when the feed is fetched.

## Privacy

- No accounts, cookies or analytics. Saved places and settings stay in the browser.
- Search terms and coordinates are left out of the logs. An `/observations/{id}` path does show which record was opened.
- Map tiles come from third parties, who see the visitor's address and the area viewed.
- Camera images are never stored beyond a cache of at most two minutes.
- Aircraft and ship identities appear as broadcast. To hide one, add its id to the blocklist, for example `adsb_lol:407f8d`.

## Removal

Anyone can use "Report or request removal" on a record. Accepting the request in `/admin` hides the record, deletes its history and stops later runs from bringing it back. Removing a source deletes all its data and blocks its return. Both are logged in a table that the database refuses to edit.

## Dependencies

`orjson` was replaced with `msgspec` during development, because every release of it carried unpatched memory-safety advisories. CI runs `pip-audit` and `npm audit`.
