# Book Bestseller Ranking Scraper

[繁體中文](README.md) | English

A Python scraper for the 7-day and 30-day bestseller charts of Tenlong and books.com.tw. It extracts these fields:

1. Rank
2. Title
3. Author
4. Publisher
5. List price
6. Discount
7. Sale price
8. Publication date

## Tools

| File | Description |
|------|-------------|
| `books_selenium.py` | Main scraper; drives a browser with Selenium to fetch the Tenlong and books.com.tw charts |
| `best_seller.py` | Legacy scraper using pyquery directly; Tenlong only |
| `send_excel_email.py` | Emails the newest-dated ranking Excel files to multiple recipients via Gmail |

## Requirements

This project uses [uv](https://docs.astral.sh/uv/) to manage the Python environment.

On Windows, run `pre_process.bat` to install a missing uv or git through [Scoop](https://scoop.sh/). On Linux and macOS, `pre_process.sh` does the same, preferring [Homebrew](https://brew.sh/).

On Linux ARM64 the system Chromium and ChromeDriver are preferred; the Ubuntu Snap `chromium.chromedriver` is also supported.

## books_selenium.py

Controls Edge or Chrome with Selenium to scrape the charts. Supports books.com.tw and Tenlong.

### Usage

```
uv run books_selenium.py [-h] [-c] [-x] [-b] [-l] [-u {edge,chrome}] site period

site        Site ID: books (books.com.tw), tenlong (Tenlong)
period      Chart period: 7 (weekly), 30 (monthly)
            books also supports: 100_comp (annual top 100 computer books), 100_art (annual top 100 art books)

-h, --help              Show help
-c, --csv               Save to .csv, named {site}_{period}_YYYYMMDD.csv
-x, --xlsx              Save to .xlsx, named {site}_{period}_YYYYMMDD.xlsx
-b, --browser           Show the browser window (default: hidden)
-l, --log               Show browser logs (default: hidden)
-u, --use {edge,chrome} Browser to use (default: edge)
```

At the end of a run it prints a summary line (`[摘要] …`) with the number of books fetched and the ranks that are missing.

### Examples

```bash
# Scrape the books.com.tw 7-day chart to Excel
uv run books_selenium.py books 7 -x

# Scrape the Tenlong 30-day chart with Chrome
uv run books_selenium.py tenlong 30 -x -u chrome

# Show the browser window for debugging
uv run books_selenium.py books 7 -b
```

### Adding a new site

Scraping logic for each site lives in the `sites/` folder. Each `.py` file must provide:

- A `sites` dict with the site name, each chart's URL, CSS selector, page count, per-page wait (`wait_min`/`wait_max`), and a `digger` function
- A `digger` function with the signature `digger(book, driver)`; it receives the book element from the chart page and a WebDriver, and returns `(rank, title, author, pub, price, discount, street_price, pub_date)`

After adding `sites/new_site.py`, no change to the main program is needed; `build_site_info()` loads it automatically.

## best_seller.py

Legacy tool using pyquery directly; Tenlong chart only.

```
uv run best_seller.py [-h] [-c] [-x] site period

site    tenlong
period  7 or 30
```

Requests to Tenlong are spaced 3–5 seconds apart by default. On HTTP 429, 5xx or transient connection errors, it honors `Retry-After` or retries with exponential backoff. With `-x`, a checkpoint is saved for the day after each book; rerunning after a failure resumes automatically. The final Excel file is written atomically only once all 100 rows are complete, and the checkpoint is then deleted.

## Sending Excel by Gmail

Copy `.env.example` to `.env` and fill in the Gmail account, Google app password and recipients:

```dotenv
GMAIL_ADDRESS=sender@gmail.com
GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx
EMAIL_RECIPIENTS=recipient1@example.com,recipient2@example.com
```

Separate recipients with commas; one email goes to all listed addresses.

Use an app password created after enabling 2-step verification, not your normal Gmail password.

Dry run to check the attachments:

```bash
uv run send_excel_email.py --dry-run
```

Send for real:

```bash
uv run send_excel_email.py
```

You can also pass another folder. The program parses `*_YYYYMMDD.xlsx` and attaches every Excel file of the newest date to a single email.

To run the Tenlong 7-day and books.com.tw 7-day charts and email the newest Excel files:

```bash
./排行榜7.sh
```

The script runs Tenlong first, then books.com.tw. If one source fails, the other still runs and a failure notice is emailed (the script still exits non-zero).

Before sending, each Excel file is checked for ranks 1–100. The email is always sent (even on failure) and states the data status:

| Situation | Subject | Body |
|-----------|---------|------|
| All complete | `暢銷書排行榜 YYYY-MM-DD` | Notes that all attachments are complete (100/100) |
| Gaps found | `【缺件提醒】暢銷書排行榜 YYYY-MM-DD（資料不完整）` | Opens with the missing count and missing ranks |
| A whole source failed | `【抓取失敗】暢銷書排行榜 YYYY-MM-DD（天瓏 失敗）` | Names the failed source; attaches only today's successful files |

When you receive a gaps or failure notice, see [Checking logs](docs/checking-logs.en.md) ([繁體中文](docs/查看排程log.md)). See [Gap detection and notification](docs/cloudflare-challenge.en.md#gap-detection-and-notification) ([繁體中文](docs/博客來驗證頁問題.md#缺漏偵測與通知)).

## Shortcuts

On Windows, double-click a batch file in Explorer to fetch a chart and save it as Excel:

| Batch file | Function |
|------------|----------|
| `天瓏7.bat` | Tenlong 7-day chart |
| `天瓏30.bat` | Tenlong 30-day chart |
| `博客來7.bat` | books.com.tw 7-day chart |
| `博客來30.bat` | books.com.tw 30-day chart |

The batch files call `pre_process.bat` first to check uv and git.

On Linux and macOS use the matching shell scripts:

| Shell script | Function |
|--------------|----------|
| `天瓏7.sh` | Tenlong 7-day chart |
| `天瓏30.sh` | Tenlong 30-day chart |
| `博客來7.sh` | books.com.tw 7-day chart |
| `博客來30.sh` | books.com.tw 30-day chart |
| `排行榜7.sh` | Generates the Tenlong and books.com.tw 7-day charts in turn, then emails them via Gmail |

The shell scripts call `pre_process.sh` first to check uv and git, installing missing tools with Homebrew when possible.

## Implementation notes

### books.com.tw anti-bot measures

1. Non-browser access (curl or requests) is blocked with timeouts after about two consecutive requests; waiting about 20 seconds recovers.
2. Sustained access locks the IP: responses are 200 but the page content is an error page.
3. In headless mode the user-agent contains `HeadlessChrome`, which is detected as a bot and stopped at a challenge page, so a user-agent that looks like a real browser must be set.
4. It occasionally returns a Cloudflare challenge page (title `Just a moment...`) instead of the product page. The program detects this and retries after waiting, up to 3 times. After the full run, it waits 5 minutes and refetches any failed books, up to 2 passes. See the [technical notes](docs/cloudflare-challenge.en.md) ([繁體中文](docs/博客來驗證頁問題.md)).

For these reasons the scraper uses Selenium with a real browser and waits a random 15–30 seconds before loading each product page (`wait_min`/`wait_max` in `sites/books.py`).

Each chart page is loaded with its own driver, and each book then gets a separate driver for its product page, closed once the data is read. This avoids instability from holding one browser instance for a long time.

### Tenlong

`best_seller.py` uses a shared HTTP session and limits requests to one every 3–5 seconds to avoid HTTP 429. If still rate-limited, it retries up to 5 times, waiting 30, 60, 120, 240 and 480 seconds by default; a `Retry-After` from the server takes precedence.

In Excel mode the checkpoint file is named `.tenlong_{period}_YYYYMMDD.checkpoint.json`. It is deleted only after the Excel file is fully written, so after a network failure or temporary rate limiting you can resume with the same command.
