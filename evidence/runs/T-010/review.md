# T-010 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/17. The review excluded the binary tech doc PDF by pathspec (the reviewer cannot read binaries).

Loop 1: 5 findings.

| Finding | Level | Outcome |
|---|---|---|
| QC extract could be committed to git | action required | Not reproducible: `.gitignore` line 24 holds `data/qc/raw/` since T-001; `git check-ignore -v data/qc/raw/qc_pub_fy2024.csv` prints `.gitignore:24:data/qc/raw/` |
| Tech doc PDF is absent from the repo | action required | Not reproducible: the PDF is committed (`git ls-files data/sources/usda/FY-2024-Tech-Doc.pdf`); the reviewer's snapshot omits binaries. Its Appendix F text is committed and tested against it |
| QC header check skips without download | remediation recommended | Fixed: the published file's header line is committed (`data/qc/qc_pub_fy2024.header.csv`) and the column test always runs; a second test checks it equals the downloaded file's header |
| FY2024 reference calculations crash | action required | Real. The fix is in `reference/`, and rule 4 forbids changing both engines in one PR, so it is a separate ticket and PR stacked directly on this one |
| A failed download can corrupt the CSV | remediation recommended | Fixed: unpacked to a temp file and swapped in; a test shows a failed unpack keeps the previous good copy |

No finding was dismissed.

## Data

- QC zip SHA-256 `b8b29b8593f78aa51c48332c47d2d92fa5bbecf5346570acb45e26f2d9ebd2b5` (5,634,728 bytes): 44,891 units, 1,177 columns. Unpacked CSV SHA-256 `e871a8e9caca0be72e2003b09bdf71e1d020984b52289d2b74c4c6b88c4f793b`.
- Tech doc SHA-256 `d222c7ae7762df5cd4935a9f0dbb303852728282ecac21debe08a94ef8acbb06`.
- FY2024 parameters match the tech doc and the CBPP cross-check in SPEC 4.3 ($198/$208/$244/$279 standard deductions, $672 cap, $766 maximum for 3, $23 minimum, $2,750/$4,250 assets, $179.66 homeless).
