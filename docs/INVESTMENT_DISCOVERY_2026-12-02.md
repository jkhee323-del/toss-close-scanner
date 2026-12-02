# Investment lab continuation — 2026-12-02

Starting head: a587cac636444d33c5e78af59be0dd4b8acb2ade (Korean daily price sync). The prior project-validation conversation reported 292 tests and five automated checks passing at 64c9858; subsequent changes and this increment are not certified by that result.

## Domestic financial research
- Added optional OpenDART full-statement adapter for the three existing pilot issuers, using prior calendar-year annual consolidated statements only (11011/CFS).
- Requires OPENDART_API_KEY in the runtime environment. Without it, no request occurs and all existing price/news research still functions. No key or account was created or stored.
- Exact issuer, report year/code, single receipt, filing-date cutoff, KRW, adjacent annual term and unambiguous standard account checks. Ambiguous/missing data remain missing. Reported revenue, operating income, net income and operating margin are in KRW with an official report link.
- The three pilot issuers are treated as calendar-year issuers; no general fiscal-year inference for other issuers. Live report schema, currency, fiscal dates and term names still need confirmation. Current endpoint may contain amended figures; do not use it to reconstruct historical point-in-time returns.
- Fourteen synthetic regression cases written. Full checkout from this environment failed DNS resolution; no new test pass count established and no live request made. Combined commit status endpoint returned no statuses.
- Remaining: verify latest price coverage for all pilot issuers, actual news availability/permissions, actual financial source access (including SEC contact), compatible valuation inputs, out-of-sample model performance, snapshot outcomes, and deployment inspection. KRX/KIS work remains deferred per revised scope. Main unchanged; release HOLD.

Official API documentation: https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS003&apiId=2019020
