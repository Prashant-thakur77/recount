# Day 20: Monitor output

Status: **INCOMPLETE**. Missing: the Checkly checks, a scheduled passing run, the controlled-failure alert email, the restored green state, the first-response note, and a monitor box in the factory diagram. These need a Checkly account and an alert inbox. What exists: the live deployment and a smoke test that checks exact cents. The text below is a skeleton with the parts that already exist filled in.

---

**Recount, day 20: watching one household's dollars on the live deploy**

Recount runs on AWS Lambda at https://wtj22yx2vawpnirdv65en7apim0nxqiy.lambda-url.us-east-1.on.aws/. The deploy record has a smoke test that checks a known household's exact allotment rather than an HTTP 200: on the latest deploy (image from commit `4ec46a9`) it passed 4 of 4 checks, with the demo allotment at exactly $673.00 and the published lookback matching its hashes and totals ([`evidence/runs/T-009/smoke-live-4ec46a9.txt`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-009/smoke-live-4ec46a9.txt), [`deploy.md`](https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-009/deploy.md)).

The monitor: [a Checkly API check every 10 minutes on `/api/demo/allotment`, asserting status 200, `allotment_cents` 67300, `fiscal_year` 2027 and the `SNAP.NET_30PCT` line; a browser check of the calculator. Link the check definitions.]

Scheduled pass: [link or screenshot].

Controlled failure: [a temporary check expecting a wrong `allotment_cents`; the alert email (screenshot, with the inbox details hidden); the check switched off; the scheduled check green again].

First response, written down: [which logs, which recent deploy, the fiscal-year rollover, and the parameters diff you would look at first].

Lesson: [one sentence].

Evidence:
- Live smoke test: https://github.com/Prashant-thakur77/recount/blob/60f65bb9ff10290cd7c5ff57bf3d712d8950f6fb/evidence/runs/T-009/smoke-live-4ec46a9.txt
- Checks: [link]
- Alert: [screenshot]
- Diagram with the monitor: [link]

---

## Before posting, you need to:

1. Create a free Checkly account, an API key for `npx checkly deploy`, and an email alert channel to an inbox you read.
2. Add the API check and the browser check described above (for example under `monitoring/__checks__/`), deploy them, and wait for a scheduled pass.
3. Add a separate, temporary controlled-failure check that expects a wrong `allotment_cents` on the same alert channel. Capture the alert email, then switch that check off and confirm the scheduled check is green.
4. Write your first-response note.
5. Add the monitor to `docs/factory.mmd` after the live smoke test, and fill the skeleton.
