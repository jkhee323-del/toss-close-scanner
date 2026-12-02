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


## Deployment-price verification increment
- Starting revision ef9c75d28d7274e953d13d8bd3844124406b50ac. Compare against main at that time reported diverged: 309 ahead, 177 behind. Do not merge the entire lab branch blindly; review code-only changes against current production, preserve main's newest price data and operational workflows.
- Added src/lab_refresh_validation.py: conservative 24-symbol current-price coverage check. For missing Korean 247540 only, attempt NAVER and Yahoo 247540.KQ in an isolated checkout; require >=241 valid bars per source, current expected weekday, positive recent volume, matching last 60 session dates and <=1% close discrepancy. Two-source agreement is not exchange certification. No existing file replaced by the bootstrap. No new real prices obtained in the current execution environment.
- Added read-only GitHub Actions lab-deployment-price-verification.yml. Full suite first, then existing global refresh on disposable checkout, missing KR bootstrap and strict pilot gate, then production and Streamlit smoke if both refresh and coverage succeeded. Upload only coverage report, not raw provider data. No production or remote price update, and weekday holidays may conservatively hold the gate. Workflow execution not yet observed; direct GitHub clone still fails DNS and local environment lacks Streamlit, yfinance, FinanceDataReader and pykrx.
- Executed six new synthetic tests locally with the exact new source and test Git blob hashes c93ad0a1e833bd892b9f462fb9f52055cc6a9c30 and 646567c428618844aeef3cdadff815f640f6785c. Used reconstructed relevant existing OHLCV, calendar and basket dependency functions/constants in isolated package, not full checkout. Result: 6 passed in 0.65s. No live provider or full suite claim.
- Remaining deployment HOLD: actual refreshed price coverage, provider access/configuration, latest full suite and UI smoke, safe integration with main, and performance validation. Prior live-source blockers and 1/3/6/12-month performance gates unchanged. Safe software preview without validated predictions is distinct from a validated recommendation product.


## Actual live diagnostic run and corrective work (Dec 2 evening KST)
- PR #3, run 46862193837, job 143394097740, revision 63017713902490fa0988dc7c03da40c52eba0394: **329 passed, 3 warnings** in 127.56s on full lab suite. Live GDELT queries timed out for all 3 KR companies; DART RSS parser obtained 76 Samsung + 5 SK Hynix + 6 Hyundai (87 rows); NVIDIA official RSS obtained 8 entries; Samsung RSS unavailable. SEC contact and OpenDART key were deliberately not configured. Counts are parser-returned live rows, not independent validation of every filing or permission to republish.
- Isolated global updater completed, 81/85 succeeded; NVDA and AMZN failed with yfinance SQLite "database is locked", 7203.T and NOVN.SW rejected invalid OHLCV numbers. Four missing US theme names GM, F, BAC, WFC and seven other pilot histories were refreshed to 2026-12-01. NVDA remained 2026-11-30; KR 11/12 through 2026-12-02, 247540 bootstrap failed ValueError. Strict pilot gate 22/24, HOLD. No raw data committed or published.
- Corrected global downloader to serialize requests (no added retries or relaxed data checks); introduced sanitized Korean bootstrap failure-stage categories; added one regression case for each. Lab code through a4ecf5b49ba51fa36d1fcc4198889bbac072f8a7. Re-run via PR #3 head daa9398d17a088df7b35c848eaf75efc6dfea680, run 46863201432. Do not claim this run passed until confirmed. Do not repeat the failed news queries in the corrective run.
- Restricted release candidate PR #2 head 4dad0b7b0574ba2a515f002bab11d982315ab25a: disabled preview now also ignores old session evidence and reviewed valuation file path. Actual CI run 46862800689, job 143396357892: 158 passed, 2 warnings, 5 preview tests rerun successfully, production smoke and desktop/mobile Chromium browser checks passed; screenshot artifact 15595270575. Browser is localhost on a disposable runner, not actual hosted site. Existing main unchanged.
- Full operational release still HOLD. Provider licensing/credentials, latest actual data persistence, price completeness, actual hosted verification and prediction/portfolio performance not certified. Restricted preview safety is separate from fully operational investment recommendations.


## Live overseas refresh correction verified
- Run 46863201432, job 143397617389: **331 passed, 3 warnings** in 73.89s. Global refresh: 85/85 succeeded, 56 candidates. All 12 US pilot names current to 2026-12-01. KR remained 11/12 current to 2026-12-02. Strict coverage gate failed only on 247540: two sources disagree on price basis. Do not adjust or replace price values merely to pass. All refreshed prices were confined to the disposable runner.
- Ported the exact verified global updater blob 0ea6f5aab14c2bb66b97c83cf5beabdc2454f4a8 and search universe blob a177303986e6a98de57c44036286ef3a3dadc790 to release-candidate-20261202 along with dependency and regression coverage. Main still feb15239ef47b05be818b58e0abbc6974c74f9d5. Candidate adds main-only guard to existing write-enabled global update workflow. No committed price files changed. Candidate head a565028959e7fb001d94766a1c12cd306c2a822b; run 46863992497 now includes refreshed global production smoke and complete US basket check. Pending final verification, prior 158-pass preview result applies only to previous head.
- Targeted lab Korean basis diagnostic, head 8c55e5b7ac68f0b61480953b4228b5e9d8b31167, run 46864115375: compares common session counts and close-price ratios over 1/20/60/241 observations, no price modification, no repeat news or global requests. Pending final result.
- Full operational HOLD remains. Public deployment, authenticated financial source access, independent valuation input verification, rights to publish data, persistent refresh, hosted URL verification and prospective model performance still unresolved. Do not conflate 85/85 successful refresh with confirmed exchange prices or production data persistence.


### Korean bootstrap diagnostic outcome
Run 46864115375, job 143400814757: targeted safety tests 19 passed, 1 warning. NAVER/Yahoo returned 487/486 rows respectively, both last dated 2026-12-02. On matched sessions, absolute close ratio deviation >1% occurred on 0/1, 9/20, 16/60 and 189/241 observations. Recent 60-session ratio range 0.962670–1.016847; median 1.000000. This is not evidence of a single constant adjustment factor. Existing gate correctly held; no data written. Obtain an independently verified compatible official series and corporate-action history; do not relax threshold, select a different basket merely to pass, or splice prices. Latest candidate full regression stage passed, but final browser and real refreshed-cache gate are not yet confirmed.


## Final verified candidate and remaining external dependencies
- Candidate PR #2 head a565028959e7fb001d94766a1c12cd306c2a822b, run 46863992497 job 143400539744: **162 passed, 2 warnings** in 25.25s; five preview cases rerun; desktop/mobile Chromium localhost browser checks passed; actual global refresh 85/85 and post-refresh production smoke passed; all four US baskets fully covered as of 2026-12-01. Browser artifact 15594708135. No data changes published to Git, no main merge.
- Archive diagnostic run 46864888109 job 143403519794: 12 archive regression tests passed. Actual snapshot serialization, input/code SHA-256 verification, and duplicate write rejection passed for both markets. Current checked-in observations KR 11/12, US 0/12 (stale committed US files). Snapshots were temporary and not retained as a future outcome archive; no prospective results yet. Do not count disposable-runner refresh as persisted data.
- Historical hosted-address diagnostic run 46865450735 job 143405498271: both the previously recorded production URL and inferred historical test slug returned HTTP 303 for root and health endpoint without redirect following. This confirms a responding endpoint, not a healthy running app, authentication cause, ownership or running revision. Direct web access also unavailable. Actual hosted smoke remains unverified; owner must check active app URLs and deployment settings in Streamlit account. No deploy attempted.
- Do not repeatedly alter passing candidate or rerun the old final holdout to optimize scores. User's prior release criteria require independent walk-forward/backtest, superior Brier relative to constant probability, AUC/hit rate, after-cost returns and all four horizons validated before predictive release. No change to criteria.
- Full release remains BLOCKED by external prerequisites: authorized persistent market data, independently resolved 247540 data discrepancy, source usage rights and valid runtime credentials (OPENDART_API_KEY, SEC_USER_AGENT; no secrets in Git/chat), verified valuation inputs, actual hosting access and independent prospective performance. Restricted price-only preview passed software/refresh checks; verify staging hosting before any production merge. No additional feature expansion recommended. Main remains unchanged at feb15239ef47b05be818b58e0abbc6974c74f9d5.


## Recomputed existing walk-forward metrics and candidate dependency correction
- Recomputed the supplied `long_term_walkforward_dec01.csv` (192 rows, 150 evaluated and 42 pending) locally; no new model fit, no selection or tuning against final holdout. For the preexisting long-feature validated-blend variant:
  - 20 sessions: matured-row-weighted fold AUC 0.5226; Brier improvement over constant +0.0001292; paired-day-weighted net excess +0.053%; 1174 paired fold-days.
  - 60 sessions: AUC 0.5312; Brier improvement +0.0009203; net excess -1.364%; 791 paired fold-days.
  - 120 sessions: AUC 0.5311; Brier improvement +0.0004507; net excess -6.593%; 430 paired fold-days.
  - 240 sessions: AUC 0.5115; Brier improvement +0.0004899; net excess -4.685%; 42 paired fold-days; ranking abstained in 9 of 12 evaluated fold-quarters.
  Brier improvement = constant Brier minus model Brier, weighted by matured rows; AUC is weighted mean of fold AUCs, not pooled AUC. Excess is the reported paired top-ten minus universe net return weighted by paired days, not a realized portfolio CAGR; fold-days and overlapping positions are not independent. Short-feature variant had negative paired excess at all four horizons. Existing evidence is insufficient for predictive release; keep performance gates unchanged.
- Candidate run 46866022992 failed during test collection because the newly introduced workflow safety test imports PyYAML, absent from requirements. Corrected candidate requirements explicitly in 14d9de68ad411acf8f03c4a0a54657722f7bf8f1. New run 46866335076 started; do not claim it passed without evidence. No runtime failure inferred from collection failure. Main not modified.
