# Long-term development-only walk-forward
Use the same fixed model and 20/60/120/240-bar outcomes on the development
side of the existing January 1, 2025 holdout boundary. Example:

```sh
python -m src.long_term_walkforward --development-start 2024-01-01 \
  --max-symbols 80 --output /tmp/long-term-dev.csv
```

The CLI demands a new output file outside the price-history directory
and tags every report row `development_only`. Features and forward outcomes
are computed only from dated bars before the boundary. Missing outcomes
remain missing, especially for signals late in the development period.
Each quarterly fit also excludes labels that mature on or after its cutoff.
Existing evaluation defaults, 0.20% round-trip cost, and gates are unchanged.

This is retrospective development evidence from a frozen sample of existing
histories, not a point-in-time listing universe, a portfolio CAGR, a fresh
holdout, or an authorization to release. It does not add disclosures or
claim that the surviving bars fully cover exchange sessions. Do not use the
previously inspected holdout to choose another candidate.
