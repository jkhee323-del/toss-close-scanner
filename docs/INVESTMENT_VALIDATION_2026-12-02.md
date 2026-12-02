# Verification checkpoint — 2026-12-02

Pinned input revision: 7f4ba62310215041f909870ba0405068a785f00c. News error handling updated at 2d7960c2417333745a2e553a8e1c0ccd4d1aadc6, its test at 011f29dcb4d138ae10daae9d8c30ace3255e0607 and UI at afe5ab7da7bc21e218e36bc91653d1c410dc197c.

## Executed checks (not estimates)
The full repository clone still fails DNS. Selected exact source and test files were reconstructed in a temporary isolated Python package and their Git blob hashes matched the connector results. No external provider requests were made during these tests. Local pytest result: **59 passed in 0.13s** across six test files, after the GDELT change:
- Korean fundamentals: 14
- SEC fundamentals: 7
- Valuation: 15
- News discovery: 10
- Disclosure and access-limit handling: 7
- Issuer RSS: 6

These are unit tests, not live connection certification. Do not add 59 to the earlier full-suite result (overlap). Earlier whole-suite record: 292 passed at 64c9858 as reported in prior validation. Latest whole-suite and Streamlit smoke results not available. No new pass count claimed for the full project.

## Actual checked-in daily-price file audit
Read all 24 configured basket paths at the pinned revision. Checked header, ordered ISO dates, finite positive OHLC, nonnegative volume and OHLC consistency (one-unit roundoff tolerance, additionally cent check for US). Verified minimum 241 clean trailing observations; this is a direct CSV inspection, not execution of the entire technical-analysis pipeline or confirmation against an exchange.
- KR: 11/12 files through 2026-12-02. All 11 have >=241 valid trailing rows. 042700 has 3 invalid historical rows but 1140 clean trailing rows. 006400 has one minor <=1-won OHLC roundoff. Missing 247540. Three complete baskets (semiconductor, automobile, finance); battery incomplete.
- US: 8/12 files through 2026-11-30. All 8 have 251 rows passing the inspected OHLCV conditions including cent tolerance. Missing GM, F, BAC, WFC. As of the Dec 2 Korean evening, the expected last completed US weekday is Dec 1, so these eight files are not current. All US themes remain excluded from current ranks.
- Do not delete invalid historical rows or substitute missing prices. Current audit is on committed bytes, not source-provider confirmation or exchange calendar validation.

## Corrective work
- GDELT: stop further requests on HTTP 403 as well as 429, distinguish access denial/rate limit/cooldown/timeouts/transport and invalid responses, retain existing unavailable status and no-data gate. Nonfinite numeric Retry-After cannot create an infinite cooldown. New 403 regression case passed; previous 429 case strengthened.
- Show these sanitized failure categories in the news page. UI rendering itself was not executed here (Streamlit dependency and full repository unavailable).
- OpenDART request and output fields checked against official full financial statements documentation: https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS003&apiId=2019020. Live API key not configured or tested.

## Remaining blockers, in priority order
1. Real price refresh: acquire missing files from permitted, verified providers and refresh US latest completed sessions. Four US names already added in lab, but main scheduled updater does not yet use the lab universe. KR updater only iterates existing files, so 247540 needs independently validated bootstrap. No new prices invented.
2. Live independent news and issuer RSS access; live DART/SEC data with proper configuration. Code-level tests passed, not provider-level certification.
3. Real compatible market capitalization / common equity inputs for valuation. No verified input dataset.
4. Latest full regression/Streamlit smoke, actual automated snapshot execution and durable retention, and prospectively observed benchmark-relative after-cost performance. Existing 1/3/6/12-month predictive model has not passed its performance gate.
5. Deployment inspection after gates pass. Main untouched. Release HOLD.

No further feature scope expansion is recommended until these blockers are resolved.
