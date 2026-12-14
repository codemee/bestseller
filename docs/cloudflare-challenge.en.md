# books.com.tw Cloudflare Challenge: Root Cause and Fix

English | [繁體中文](博客來驗證頁問題.md)

> This document holds the technical details. For usage, see the [README](../README.en.md) ([繁體中文](../README.md)).

## Summary

| Item | Detail |
|------|--------|
| Found | 2026-11-30, while reviewing the latest cron run |
| Symptom | 12 books missing from the books.com.tw 7-day chart; log shows `list index out of range` |
| Root cause | books.com.tw intermittently returns a Cloudflare challenge page (title `Just a moment...`) instead of the product page |
| Fix | `sites/books.py` detects the challenge page, waits and retries, up to 3 attempts |
| Verification | 12 missing → full 100 rows, 0 `[錯誤]`, 2 `[警告]` (retries), both recovered |

## How it failed

```mermaid
flowchart TD
    A[Load product page] --> B{What came back?}
    B -->|Product page| C[Parse meta and price]
    B -->|Cloudflare challenge| D["Only 5 meta tags, no .price"]
    D --> E["IndexError: list index out of range"]
    E --> F["go_books returns None"]
    F --> G["Main loop continues, book skipped"]
    G --> H["Row missing in Excel, script still reports success"]
```

## Diagnosis

| Step | Action | Result |
|------|--------|--------|
| 1 | Read `~/.local/state/bestseller/ranking7.log` | 12 failures in that run, all `list index out of range`; 58 in the log overall, so it happened before |
| 2 | Read `sites/books.py` | Candidates: `head meta` index `[3]` and the `[0]` on the price selectors |
| 3 | Reload failing URLs with the same headless Chromium setup | Rank 83 loaded fine; rank 95 returned the challenge page (5 meta tags, no price) |
| 4 | Reload the same page | Usually recovered, so intermittent, not a layout change |

## The fix

`sites/books.py`:

| Function | Purpose |
|----------|---------|
| `is_challenge_page(driver)` | Title contains `Just a moment` or `請稍候`, or the page has no `.price` and fewer than 10 `head meta` tags |
| `load_product_page(driver, url)` | Waits 3 s after load; on a challenge page, waits `(15–30 s) × attempt` and retries, up to `MAX_ATTEMPTS = 3` |
| `go_books` | After 3 failures, prints `[錯誤] 無法通過驗證頁` and returns `None` (same as before) |

Each retry prints `[警告] 遇到驗證頁，第 n/3 次嘗試` so retries can be counted afterwards.

### Retry pass at the end (added 2026-12-14)

In the 2026-12-14 cron run, ranks 9 and 10 hit the challenge page on all 3 attempts, while rank 11 onward loaded fine: the block lasted longer than the per-book retry wait (about 1.5–3 minutes). `books_selenium.py` now runs whole retry passes at the end:

```mermaid
flowchart LR
    A[Fetch all 100 books] --> B{Any failed?}
    B -->|No| E[Save]
    B -->|Yes| C[Wait 300 s]
    C --> D[Reopen the ranking page<br/>fetch only failed books]
    D --> F{Still failing and fewer than 2 passes?}
    F -->|Yes| C
    F -->|No| E
```

| Setting (`books_selenium.py`) | Default | Meaning |
|------|------|------|
| `RETRY_ROUNDS` | 2 | Number of retry passes |
| `RETRY_DELAY` | 300 | Seconds to wait before each pass |

The log shows:

```
[補抓] 第 1/2 輪：2 本失敗，等待 300 秒後重新抓取
[補抓] 第 1/2 輪結束：補回 2 本
```

## History: anti-bot countermeasures for books.com.tw

| Date | Commit | Countermeasure |
|------|--------|----------------|
| 2023-11-22 | `9c4cac2` | Added a referer header in `best_seller.py` |
| 2024-12-05 | `087f4b4` | Fixed the books.com.tw login problem |
| 2026-03-23 | `f8191ab` | One driver per book page; set a user-agent in headless mode to avoid bot detection |
| 2026-03-26 | `5d448be` | Added error handling: parse failures return `None` and are skipped |
| 2026-11-30 | `16dde86` | Detect the Cloudflare challenge and retry |
| 2026-12-14 | this change | Retry pass for failed books after the full run |

## Gap detection and notification

`5d448be` stopped one bad book from aborting the run, but it also allowed silent gaps: the script exited 0, the email went out, and recipients only noticed missing books after opening the attachment. Two layers now guard against that:

| Layer | Where | Behavior |
|-------|-------|----------|
| Scrape summary | `books_selenium.py` | Prints `[摘要] 共 N 本，成功 X 本，缺漏 Y 本，排名：…` at the end, easy to find in the log |
| Pre-send check | `send_excel_email.py` | Opens each attachment and checks that ranks 1–100 are all present |

Email behavior (the email is always sent, so recipients never wonder whether the cron job ran):

| Situation | Subject | Body |
|-----------|---------|------|
| All complete | `暢銷書排行榜 2026-11-30` | Notes that all attachments are complete (100/100 each) |
| Gaps found | `【缺件提醒】暢銷書排行榜 2026-11-30（資料不完整）` | Opens with each file's missing count and ranks, and says the missing rows are blank |
| Attachment unreadable | Same as above | States the file could not be read and was not checked |
| A whole source failed | `【抓取失敗】暢銷書排行榜 2026-11-30（天瓏 失敗）` | Names the failed source; attaches only today's successful files (none if both failed) so last week's stale files are never sent |
| Failed and gaps | `【抓取失敗】【缺件提醒】…` | Both notices appear |

`--dry-run` also prints the completeness result.

## Still open

| Gap | Impact |
|-----|--------|
| The failure notice relies on `uv` and SMTP working | If the network or Gmail itself is down, the notice cannot be sent either; only the log shows it (`排行榜7.sh` still exits non-zero) |
| The check only verifies that ranks 1–100 have a value, not the field contents | Bad field values (e.g. a price of 0) go unnoticed |

## Checking a run

For the full troubleshooting flow see [Checking logs](checking-logs.en.md) ([繁體中文](查看排程log.md)).

```bash
LOG=~/.local/state/bestseller/ranking7.log
grep -a '\[警告\]' "$LOG" | tail   # challenge-page retries
grep -a '\[錯誤\]' "$LOG" | tail   # still failed after retries
```
