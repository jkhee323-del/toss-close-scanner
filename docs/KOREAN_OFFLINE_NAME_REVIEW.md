# Korean name fallback: offline review
A cold start can display a Korean code instead of a name if listing providers
are unavailable and the symbol is absent from tracked local metadata.

The [OpenDART corporate code export](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019018)
contains formal company names and stock codes. The [government catalogue](https://www.data.go.kr/data/15060603/openapi.do)
lists no reuse restriction for that dataset. Obtaining the export still
requires approved access. Keep the key out of commands, source control, and logs.

With a separately reviewed extracted UTF-8 XML export and its approved
SHA-256, run:

```sh
python -m src.kr_dart_name_fallback --history data/history \
  --export /authorized/CORPCODE.xml --approved-sha256 REVIEWED_DIGEST
```

The default reports counts and missing/ambiguous codes only. Add
`--preview-csv` to print candidates for a separate review, never directly to
a live cache. A formal name can differ from an exchange display name.
Preferred and other classes absent from the export must stay unmapped;
this command does not trim codes or map a preferred share to its parent.
Use cross-checked names, manage the approved metadata separately from price
history, and keep it behind any verified listing names. This draft does
not change the app's name sources or install a fallback.
