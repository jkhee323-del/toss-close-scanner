# Investment discovery lab — 2026-12-01

Branch: accuracy-lab. Do not deploy or merge to main based on this note.

## Implemented
- Separate headline research, official filing links, saved-price technical research and annual SEC companyfacts comparisons.
- Six pilot issuers (three KR and three US); no arbitrary investment scores when evidence is missing.
- Annual facts: comparable USD tags, adjacent annual fiscal intervals, cutoff on filed date, no growth percentage on nonpositive base, margin only from same period and accession.
- GDELT minimum 6-second post-request delay in process, stop for at least 30 minutes on 429 and honor longer Retry-After.
- Branch-only regression workflow; no deployments, no broker secrets.

## External dependencies and limitations
- GDELT returned HTTP 429 in the user's real test. Live access is not established; do not use repeated requests or attempt circumvention.
- DART company RSS covers recent five business days, and live XML has not been verified here. OpenDART structured financial APIs require an API key; do not request a new account solely to unblock this prototype.
- SEC public Companyfacts and submissions require an honest contact-identifying SEC_USER_AGENT environment variable for automated requests. Do not invent the contact or embed a private address in a public commit. Live retrieval not yet verified.
- Source terms and redistribution rights must be checked before public hosting.
- The annual metrics are research inputs, not validated investment returns, price targets, or fair value. Do not backtest using the current news snapshot or future annual filings.
- Existing 218 tests passed on user's local machine before the later changes. Six subsequent rate-limit/disclosure tests and seven annual-data tests were authored; full new suite results not yet observed.
- GitHub Actions workflow added to accuracy-lab; no deployment step. Connector does not confirm completed check runs.
- Next acceptance gates: real source availability, coverage / duplicate audit, no-lookahead archived snapshots, benchmark-relative and after-cost tests, then review and deployment.

Sources:
- https://www.sec.gov/search-filings/edgar-application-programming-interfaces
- https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data
- https://dart.fss.or.kr/introduction/content6.do
- https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS003&apiId=2019020


## Theme discovery increment
- Added offline theme page with 24 explicitly curated issuers across 8 market-specific baskets. No news sentiment is inferred from price changes.
- Existing validated daily-history analyzer is reused at the estimated completed weekday cutoff. Only equal-date, finite observations enter research tables; incomplete baskets do not receive a theme return or rank.
- Median 20-session price return and positive constituent count describe these small baskets, not a market index or future return. Static current membership is unsuitable for unbiased historical performance testing.
- Eleven additional synthetic tests authored. Expected suite size: 242, not a verified pass count.
- Full repository checkout from this execution environment failed DNS resolution. Connector reported no combined commit statuses; workflow completion remains unverified.
- Before release: confirm live providers, inspect actual basket coverage and official exchange holidays, add point-in-time evidence storage and outcome evaluation, and validate valuation data. Keep main unchanged.


## Combined research board and official announcements
- Added 24-issuer research board with separate filters for positive trailing price return, comparable profitable annual revenue and operating-income growth, positive headline clues, risk/uncertainty clues, and recent official filings. No aggregate buy ranking or probability is computed.
- Sources from the existing Streamlit session expire; news requires at least a three-day request, filings seven days, and event times must not be later than the research instant. Annual facts use a prior local filing-date cutoff. Missing evidence stays missing.
- Added advertised RSS endpoints for Samsung Global Newsroom and NVIDIA Newsroom. These are issuer statements, not independent news or guaranteed catalysts; keep separate. RSS transport has byte limits, host allowlist, timestamp checks, deduplication and process-local cooldown. Feed URLs were verified via official pages but XML response parsing in live operation remains untested.
- The scanner header links to the new Streamlit board. Static/public site deployment is not changed.
- Ten board and six RSS tests authored: estimated suite size 258. Latest full suite actually observed remains 218 passed; do not claim 258 passed. The current container cannot resolve github.com for a full checkout.
- Remaining gates: independent news access/rights, live RSS and SEC/DART verification, Korean structured fundamentals, split-consistent valuation inputs, point-in-time archived inputs, outcome/benchmark validation, automation and deployment. Do not publish or merge to main before these gates.

Official RSS references:
- https://investor.nvidia.com/investor-resources/rss/default.aspx
- https://nvidianews.nvidia.com/cats/press_release.xml
- https://news.samsung.com/global/latest
- https://news.samsung.com/global/feed/rss


## End-of-day handoff: prospective research evaluation
- Implemented `src/research_archive.py`: capture the current 12-issuer offline board for a chosen market, save an exclusive timestamped JSON file, and evaluate fixed price-trend cohorts over 20/60/120/240 subsequent benchmark sessions.
- Evaluation enters on the first benchmark session strictly after the capture's local calendar date, exits at the horizon close, requires a valid capture-date benchmark bar and a valid stock bar for every matched session. Results preserve pending, invalid, and missing status. Roundtrip cost defaults to 20 bps as a configurable modeling assumption, not observed brokerage costs.
- Only price returns, no dividends, FX, market impact, tax, or inferred news/fundamental performance. Benchmark completeness/exchange calendar and compatible corporate-action adjustment basis must be independently checked. The CLI requires explicit confirmation of compatible price basis.
- No historical news reconstructed or fabricated; no snapshot actually captured with live source data. Archive is local, non-overwriting by this writer, not signed, and not automatically scheduled. No deployment or production branch changes.
- Ten additional regression cases authored. Estimated suite size 268; last confirmed full run 218 passed. New tests and live feeds remain unverified.
- Example for a private checkout with real price caches:
  `python -m src.research_archive capture --market KR --directory private_research_archive`
  Evaluate later using the actual snapshot path and a separately verified benchmark OHLCV CSV. Do not commit private snapshots or credentials.
- Release decision: HOLD. Remaining critical gates are actual source availability and permissions, Korean structured fundamentals, defensible valuation inputs, verified automatic data refresh, full regression suite, complete prospective performance comparison and UI inspection. Existing long-horizon model has not met performance acceptance criteria. Do not merge to main.

