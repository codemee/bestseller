# books.com.tw Cloudflare Challenge: Root Cause and Fix

English | [繁體中文](博客來驗證頁問題.md)

> This document holds the technical details. For usage, see the [README](../README.md).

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

## History: anti-bot countermeasures for books.com.tw

| Date | Commit | Countermeasure |
|------|--------|----------------|
| 2023-11-22 | `9c4cac2` | Added a referer header in `best_seller.py` |
| 2024-12-05 | `087f4b4` | Fixed the books.com.tw login problem |
| 2026-03-23 | `f8191ab` | One driver per book page; set a user-agent in headless mode to avoid bot detection |
| 2026-03-26 | `5d448be` | Added error handling: parse failures return `None` and are skipped |
| 2026-11-30 | this change | Detect the Cloudflare challenge and retry |

## Known gaps (not addressed yet)

`5d448be` stopped one bad book from aborting the run, but it also allows silent gaps:

| Gap | Impact | Possible improvement |
|-----|--------|----------------------|
| `博客來7.sh` only checks the exit code; per-book failures still exit 0 | `排行榜7.sh` sends the email anyway, so recipients get an incomplete Excel unnoticed | Exit non-zero above a missing-row threshold, or verify 100 rows before sending |
| Books that still fail after all retries are not summarized | You must dig through the log to see which ranks are missing | Print a summary of missing ranks at the end |

## Checking a run

```bash
LOG=~/.local/state/bestseller/ranking7.log
grep -a '\[警告\]' "$LOG" | tail   # challenge-page retries
grep -a '\[錯誤\]' "$LOG" | tail   # still failed after retries
```
