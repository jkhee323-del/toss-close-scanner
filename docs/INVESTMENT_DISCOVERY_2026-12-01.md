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
