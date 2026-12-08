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

The reviewer must also provide a separately pinned regular-session calendar
for the selected listings, outside the vendor bundle: one ascending
YYYY-MM-DD date per line, at least 241 dates, ending on the confirmed
session. Do not use a weekday approximation or a vendor-supplied list.
A missing price on an expected date, including a suspension or late listing,
blocks this common-window check; investigate rather than filling the date.
Prices before the approved window are not calendar-verified.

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
  --session CONFIRMED_SESSION --reviewed-symbols TICKER1 TICKER2 \
  --session-calendar APPROVED_CALENDAR --approved-calendar-sha256 APPROVED_CALENDAR_DIGEST
```

A pass checks the approved bytes, exact calendar coverage in the supplied
window, and local ranking eligibility, without writing any files. It does not authenticate the provider or determine
licensing, listing identity, completeness of the exchange calendar, or
rights to display prices. A download or display right is not a durable
storage right. Build and verify a separate atomic installer for an
authorized private cache before durable use; never target a live cache or
enable public display on the strength of this preflight.
