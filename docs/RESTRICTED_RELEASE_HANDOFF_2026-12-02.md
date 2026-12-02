# Restricted preview release handoff — 2026-12-02

## Last fully verified revision

Candidate a565028959e7fb001d94766a1c12cd306c2a822b, main base feb15239ef47b05be818b58e0abbc6974c74f9d5.
[CI run 46863992497](https://github.com/jkhee323-del/toss-close-scanner/actions/runs/46863992497): 162 tests, desktop/mobile Chromium, actual overseas refresh 85/85, and refreshed-cache production smoke passed. These checks ran in an isolated checkout. They do not certify actual hosted deployment, predictive performance or data publication rights.

Subsequent candidate hardening: Korean primary and backup write-enabled jobs now have the same main-only guard as the global job. Three regression cases check guard, shared concurrency, and validation-before-push. Latest CI must pass before release.

## Owner actions — do not send secrets in chat or commit them

1. Open https://share.streamlit.io/ in the hosting owner's account. Identify the actual current production app URL and repository, branch, entrypoint and Python runtime. Prior guessed/historical endpoints returned HTTP 303; this does not prove the app is healthy or down.
2. Create or select a separate private staging app pointing to release-candidate-20261202, entrypoint app.py, Python 3.11 where supported. Set ENABLE_RESEARCH_LIVE_PROVIDERS=0 in the runtime environment (the default also disables it). Do not modify the production app to point to the candidate. Check actual app logs, main page, the three research pages, market switches, stale-price notices and disabled provider buttons on desktop/mobile.
3. Review permission to store and display market and external source data, and approve a persistent data location. Actual runner refresh succeeded; no downloaded price files were published to Git. Do not upload unlicensed data.
4. Before enabling live financial lookup, configure OPENDART_API_KEY and SEC_USER_AGENT with the real authorized contact in private runtime settings. GitHub Actions secrets and hosted environment variables are different. Verify both sources and reviewed valuation inputs separately. Do not activate a single global live flag until all relevant feeds are approved and verified.
5. For full operation, resolve the independently observed 247540 price discrepancies; verify GDELT and Samsung official RSS; establish durable authorized prospective storage and independent performance on all required horizons. Do not loosen the release criteria, fabricate missing values, or retrain on the final holdout.

## Release procedure
- Confirm the candidate is still based on the current main and CI is green. Review the code-only diff and latest main price files; do not merge accuracy-lab wholesale.
- A restricted preview may be tested in private staging. A complete operational investment service remains blocked. No merge or deployment has been performed.
- After actual hosted verification and explicit release decision, retain the prior working main revision, verify the deployed branch and runtime, check the first scheduled updates and post-refresh smoke. If there is a regression, revert the code changes through a reviewed PR while preserving independently verified newer price commits. Never force-push main or overwrite newer prices with lab history.
- The earlier successful archive check used temporary files; durable forward outcomes are not yet available. Software test counts cannot establish model accuracy or investment returns.
