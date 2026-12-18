# US private cache preflight
The disposable research results in PR #16 do not grant storage or display
rights. Do not use those temporary Yahoo files as an input. This command
does not collect, install, redistribute, or publish market data.

After a reviewer confirms the provider's private cache rights, listing
identities, the completed exchange session and the reviewed symbols, they
can approve the SHA-256 of the exact manifest bytes over a separate trusted
channel. Do not calculate the approval digest yourself from a received
unreviewed bundle. The manifest and price CSVs must stay outside the
repository and outside the baseline directory, in an authorized workspace.

Manifest fields, all required:
- `schema_version`: 1
- `use`: `private-research-cache`
- `session`: confirmed US exchange session date in YYYY-MM-DD form
- `currency`: `USD`
- `price_basis`: `unadjusted-regular-session`
- `provider` and `authorization_reference`: reviewed nonempty identifiers
- `files`: object mapping each reviewed ticker to the SHA-256 of its CSV

Store this as `manifest.json` next to one `TICKER.csv` per ticker, with the
header `date,open,high,low,close,volume` and dates in YYYY-MM-DD.

```sh
python -m src.us_cache_preflight --root BASELINE_DATA_DIRECTORY \
  --bundle APPROVED_BUNDLE_DIRECTORY --approved-manifest-sha256 APPROVED_DIGEST \
  --session CONFIRMED_SESSION --reviewed-symbols TICKER1 TICKER2
```

A pass checks the approved bytes and local ranking eligibility without
writing any files. It does not authenticate the provider or determine
licensing, listing identity, completeness of the exchange calendar, or
rights to display prices. A download or display right is not a durable
storage right. Build and verify a separate atomic installer for an
authorized private cache before durable use; never target a live cache or
enable public display on the strength of this preflight.
