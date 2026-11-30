#!/usr/bin/env python3
"""將檔名日期最新一天的 Excel 檔案透過 Gmail SMTP 寄出。"""
import argparse
import os
import re
import smtplib
from datetime import date, datetime
from email.message import EmailMessage
from pathlib import Path
from dotenv import load_dotenv
from openpyxl import load_workbook

PATTERN = re.compile(r"_(\d{8})\.xlsx$", re.IGNORECASE)
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465
EXPECTED_ROWS = 100     # 每份排行榜應有的排名 1～EXPECTED_ROWS

def parse_args():
    parser = argparse.ArgumentParser(description="寄出檔名日期最新的所有 Excel")
    parser.add_argument("directory", nargs="?", type=Path, default=Path("."))
    parser.add_argument("--dry-run", action="store_true", help="顯示附件但不寄信")
    parser.add_argument("--failed", action="append", default=[], metavar="名稱",
                        help="標記抓取失敗的來源（可重複），信件會改為失敗通知，且只附今天的檔案")
    parser.add_argument("--to", metavar="地址", help="覆寫 EMAIL_RECIPIENTS（逗號分隔），測試用")
    return parser.parse_args()

def extract_date(path):
    match = PATTERN.search(path.name)
    if not match:
        return None
    try:
        return datetime.strptime(match.group(1), "%Y%m%d").date()
    except ValueError:
        return None

def find_latest_excel_files(directory):
    if not directory.is_dir():
        raise RuntimeError(f"資料夾不存在：{directory}")
    dated = []
    for path in directory.iterdir():
        if path.is_file() and not path.name.startswith("~$"):
            file_date = extract_date(path)
            if file_date:
                dated.append((file_date, path.resolve()))
    if not dated:
        raise RuntimeError(f"找不到 *_YYYYMMDD.xlsx：{directory.resolve()}")
    latest = max(file_date for file_date, _ in dated)
    return latest, sorted(path for file_date, path in dated if file_date == latest)

def find_missing_ranks(path):
    """回傳 Excel 缺漏的排名清單；檔案無法讀取時回傳 None"""
    try:
        workbook = load_workbook(path, read_only=True)
        try:
            ranks = {row[0] for row in workbook.active.iter_rows(
                min_row=1, max_row=EXPECTED_ROWS, max_col=1, values_only=True) if row[0]}
        finally:
            workbook.close()
    except Exception:
        return None
    return sorted(set(range(1, EXPECTED_ROWS + 1)) - ranks)

def check_completeness(files):
    """檢查每個附件是否完整，回傳 {檔案: 缺漏排名清單或 None}"""
    return {path: find_missing_ranks(path) for path in files}

def format_ranks(ranks):
    """把 [79,80,81,83] 轉成 79–81、83"""
    groups, start = [], None
    for index, rank in enumerate(ranks):
        if start is None:
            start = rank
        if index + 1 == len(ranks) or ranks[index + 1] != rank + 1:
            groups.append(str(start) if start == rank else f"{start}–{rank}")
            start = None
    return "、".join(groups)

def describe_problems(problems):
    """problems: {檔案: 缺漏排名清單或 None}，只含有問題的檔案"""
    lines = []
    for path, missing in problems.items():
        if missing is None:
            lines.append(f"- {path.name}：無法讀取，內容未經檢查")
        else:
            lines.append(f"- {path.name}：缺 {len(missing)} 本，"
                         f"只有 {EXPECTED_ROWS - len(missing)}/{EXPECTED_ROWS} 本"
                         f"（缺漏排名：{format_ranks(missing)}）")
    return "\n".join(lines)

def require_env(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f".env 缺少必要設定：{name}")
    return value

def parse_recipients(value):
    recipients = [address.strip() for address in value.split(",") if address.strip()]
    if not recipients:
        raise RuntimeError("EMAIL_RECIPIENTS 至少需要一個收件地址")
    return recipients

def build_message(sender, recipients, report_date, files, completeness=None, failed=None):
    message = EmailMessage()
    message["From"], message["To"] = sender, ", ".join(recipients)
    if files:
        names = "\n".join(f"- {path.name}" for path in files)
        body = f"附件為 {report_date:%Y-%m-%d} 的暢銷書排行榜：\n\n{names}\n"
    else:
        body = "本次沒有可附上的排行榜 Excel。\n"
    problems = {path: missing for path, missing in (completeness or {}).items()
                if missing is None or missing}
    notices = []
    subject_tags = []
    if failed:
        sources = "、".join(failed)
        subject_tags.append(f"【抓取失敗】")
        notices.append(f"【抓取失敗】排程已執行，但以下來源抓取失敗：{sources}。\n"
                       f"這封信只附上抓取成功的來源，失敗的來源沒有今天的資料，"
                       f"請查看排程 log 後重新執行。")
    if problems:
        subject_tags.append("【缺件提醒】")
        notices.append(f"【缺件提醒】部分附件資料不完整：\n\n{describe_problems(problems)}\n\n"
                       f"缺漏的排名在 Excel 中是空白列，使用前請先確認。"
                       f"可能原因是網站暫時擋下部分商品頁，請查看排程 log 或重新執行。")
    title = f"暢銷書排行榜 {report_date:%Y-%m-%d}"
    if failed:
        title += f"（{'、'.join(failed)} 失敗）"
    elif problems:
        title += "（資料不完整）"
    message["Subject"] = "".join(subject_tags) + title
    if notices:
        body = "\n\n".join(notices) + "\n\n" + body
    elif completeness:
        body += f"\n資料檢查：所有附件皆完整（各 {EXPECTED_ROWS}/{EXPECTED_ROWS} 本）。\n"
    message.set_content(body)
    for path in files:
        message.add_attachment(
            path.read_bytes(), maintype="application",
            subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename=path.name,
        )
    return message

def send_message(message, sender, password, smtp_factory=smtplib.SMTP_SSL):
    with smtp_factory(SMTP_HOST, SMTP_PORT, timeout=30) as smtp:
        smtp.login(sender, password.replace(" ", ""))
        smtp.send_message(message)

def main():
    load_dotenv()
    args = parse_args()
    if args.failed:
        # 有來源失敗時，最新日期的檔案可能是上週的舊資料，只附今天的
        today = date.today()
        files = sorted(path.resolve() for path in args.directory.iterdir()
                       if path.is_file() and not path.name.startswith("~$")
                       and extract_date(path) == today)
        report_date = today
        print(f"【抓取失敗】{'、'.join(args.failed)}")
    else:
        report_date, files = find_latest_excel_files(args.directory)
    print(f"排行榜日期：{report_date:%Y-%m-%d}")
    for path in files:
        print(f"- {path.name}")
    completeness = check_completeness(files)
    problems = {path: missing for path, missing in completeness.items()
                if missing is None or missing}
    if problems:
        print("【缺件提醒】附件資料不完整：")
        print(describe_problems(problems))
    if args.dry_run:
        print("試跑完成，未寄出郵件。")
        return
    sender = require_env("GMAIL_ADDRESS")
    password = require_env("GMAIL_APP_PASSWORD")
    recipients = parse_recipients(args.to or require_env("EMAIL_RECIPIENTS"))
    message = build_message(sender, recipients, report_date, files, completeness, args.failed)
    send_message(message, sender, password)
    print(f"已寄送「{message['Subject']}」，{len(files)} 個 Excel 附件，{len(recipients)} 位收件者。")

if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, smtplib.SMTPException) as error:
        raise SystemExit(f"錯誤：{error}") from error
