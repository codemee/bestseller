# Checking Logs When a Run Fails or Has Gaps

English | [繁體中文](查看排程log.md)

> Use this when you receive a `【缺件提醒】` (gaps) or `【抓取失敗】` (failure) email, or when an expected email never arrives. For usage see the [README](../README.en.md) ([繁體中文](../README.md)); for root-cause analysis see [Cloudflare challenge](cloudflare-challenge.en.md).

## Start from the email subject

| Subject | Meaning | Go to |
|---------|---------|-------|
| `暢銷書排行榜 YYYY-MM-DD` | Data complete | Nothing to do |
| `【缺件提醒】…（資料不完整）` | Sent, but some ranks are blank rows | [Gaps](#gaps-some-books-missing) |
| `【抓取失敗】…（天瓏 失敗）` | A whole source failed; only successful files attached | [Whole source failed](#whole-source-failed) |
| No email at all | The job did not run, or the failure notice could not be sent either | [No email received](#no-email-received) |

## Where the logs are

| Item | Location |
|------|----------|
| Cron log | `~/.local/state/bestseller/ranking7.log` (cron appends with `>>`, every week accumulates in one file) |
| Schedule | `crontab -l`; runs `排行榜7.sh` every Monday 08:00 (Taipei) |
| Checkpoint (Tenlong) | `.tenlong_7_YYYYMMDD.checkpoint.json` in the project folder; left behind only if Tenlong failed midway |

The log can reach several MB because the books.com.tw countdown (`Waiting for N seconds...`) is written into it, so filter before searching.

## Extract the latest run first

```bash
LOG=~/.local/state/bestseller/ranking7.log
START=$(grep -an '\[1/3\]' "$LOG" | tail -1 | cut -d: -f1)
tail -n +"$START" "$LOG" | tr '\r' '\n' | grep -av '^Waiting for' > /tmp/last_run.txt
```

The commands below all query `/tmp/last_run.txt`.

## Reading the log markers

| Marker | From | Meaning |
|--------|------|---------|
| `[time] [1/3] 正在抓取天瓏…` | `排行榜7.sh` | Step started; timestamps give each step's duration |
| `[time] [2/3] 正在抓取博客來…` | same | same |
| `[time] [3/3] 正在寄送…` | same | Both scrapes succeeded; sending email |
| `[time] 天瓏排行榜失敗。` / `博客來排行榜失敗。` | same | That source exited non-zero |
| `[time] 至少一個排行榜失敗，寄送失敗通知。` | same | Failure-notice path taken |
| `[time] 失敗通知寄送失敗。` | same | The notice itself could not be sent |
| `[警告] 遇到驗證頁，第 n/3 次嘗試` | books.com.tw | Hit the Cloudflare challenge page; retrying |
| `[錯誤] 無法通過驗證頁（排名…）` | books.com.tw | Still blocked after 3 attempts; book skipped |
| `[錯誤] 解析網頁失敗（排名…）` | books.com.tw | Page loaded but parsing failed; book skipped |
| `[摘要] 共 N 本，成功 X 本，缺漏 Y 本，排名：…` | books.com.tw | Run summary (appears only with the updated code) |
| `從 checkpoint 繼續，已完成 N 筆` | Tenlong | Resuming earlier progress |
| `Traceback …` / `RuntimeError: 天瓏資料不完整…` | Tenlong | Tenlong failed midway; the error is in the last lines |
| `已寄送「…」，N 個 Excel 附件，N 位收件者。` | email | Email sent; the quoted text is the actual subject |

## Gaps (some books missing)

The email body already lists the missing ranks. Confirm the cause in the log:

```bash
grep -a '\[摘要\]' /tmp/last_run.txt                # summary (new code only)
grep -ac '\[警告\]' /tmp/last_run.txt               # number of retries
grep -a '\[錯誤\]' /tmp/last_run.txt | cut -c1-120  # failed books and reasons
```

Interpretation:

| What you see | Likely cause | Action |
|--------------|--------------|--------|
| `[警告]` but no `[錯誤]` | Challenge page appeared but the retry worked | Data is complete; nothing to do |
| `[錯誤] 無法通過驗證頁` | Challenge blocked all 3 attempts | Rerun later; if it persists, raise `MAX_ATTEMPTS` or the waits in `sites/books.py` |
| `[錯誤] 解析網頁失敗 … list index out of range` with no matching `[警告]` | The page layout may have changed | Open that URL with `-b` and inspect, then fix the selectors in `sites/books.py` |
| `[錯誤]` clustered on consecutive ranks | Temporarily rate-limited or IP locked | Rerun after a while |

There is no "refetch only the missing books" feature; a rerun refetches everything (see [Rerunning](#rerunning)).

## Whole source failed

1. Find which source failed:

   ```bash
   grep -a '排行榜失敗\|寄送失敗通知\|失敗通知寄送失敗' /tmp/last_run.txt
   ```

2. Tenlong failed: read the final error.

   ```bash
   grep -an 'Traceback\|Error\|錯誤' /tmp/last_run.txt | head
   ls -la ~/code/bestseller/.tenlong_7_*.checkpoint.json 2>/dev/null
   ```

   | What you see | Cause | Action |
   |--------------|-------|--------|
   | `HTTP 429`, or still failing after retries | Rate-limited by Tenlong | Rerun later; it resumes from the checkpoint |
   | `RuntimeError: 天瓏資料不完整` | Some ranks were not fetched | Same; a rerun fills them in |
   | Other exception | Site change or network problem | Read the last lines of the Traceback |

3. books.com.tw failed: usually a browser or driver problem.

   | What you see | Action |
   |--------------|--------|
   | `找不到 ChromeDriver` / `session not created` | Make sure `chromium.chromedriver` matches the Chromium version |
   | Stuck on the challenge page from the start | Rerun later; use `-b` to watch if needed |
   | Interrupted midway (e.g. reboot) | books.com.tw has no checkpoint; rerun the whole thing, about 45 minutes |

## No email received

Check in order:

| Step | Command | What to look for |
|------|---------|------------------|
| 1. Is cron running? | `systemctl is-active cron` | Should print `active` |
| 2. Is it scheduled? | `crontab -l \| grep ranking7` | The Monday line should be present |
| 3. Did it run that day? | `grep -a '^\[20.*\] \[1/3\]' "$LOG" \| tail -3` | Should show that day's date; if not, the job did not run |
| 4. Was it sent? | `grep -a '已寄送\|寄送失敗' /tmp/last_run.txt` | If not, look for an SMTP error (`錯誤：…`) |
| 5. Filtered as spam? | Check the recipient's spam folder | |

| Message starting with `錯誤：` | Cause |
|--------------------------------|-------|
| `.env 缺少必要設定` | `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD` or `EMAIL_RECIPIENTS` is missing |
| `錯誤：(535, …Username and Password not accepted)` | The app password is invalid; create a new one |

## Rerunning

| Goal | Command |
|------|---------|
| Rerun everything and send email | `cd ~/code/bestseller && ./排行榜7.sh` |
| Refetch books.com.tw only | `./博客來7.sh` (about 45 minutes) |
| Refetch Tenlong only | `./天瓏7.sh` (resumes from a checkpoint if present) |
| Send email only, after fetching | `uv run send_excel_email.py` |
| See what would be sent without sending | `uv run send_excel_email.py --dry-run` |

> Resending gives recipients a second email. To check for yourself, use `--to your-address`.

A rerun overwrites the same-day Excel file with the same name; back up the old one first if you need it.
