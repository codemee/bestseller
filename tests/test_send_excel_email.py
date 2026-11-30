import tempfile
import unittest
from datetime import date
from pathlib import Path
from openpyxl import Workbook
from send_excel_email import (build_message, check_completeness, find_latest_excel_files,
                              format_ranks, parse_recipients, send_message)

class FakeSMTP:
    instances = []
    def __init__(self, host, port, timeout):
        self.host, self.port, self.login_args, self.message = host, port, None, None
        self.__class__.instances.append(self)
    def __enter__(self): return self
    def __exit__(self, *_args): return False
    def login(self, sender, password): self.login_args = (sender, password)
    def send_message(self, message): self.message = message

class EmailTests(unittest.TestCase):
    def test_selects_latest_date_group(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ("old_20260713.xlsx", "a_20260714.xlsx", "b_20260714.XLSX",
                         "skip_20260715.xls", "bad_20261301.xlsx", "~$tmp_20260715.xlsx"):
                (root / name).write_bytes(b"data")
            report_date, files = find_latest_excel_files(root)
            self.assertEqual(report_date, date(2026, 7, 14))
            self.assertEqual([p.name for p in files], ["a_20260714.xlsx", "b_20260714.XLSX"])

    def test_missing_and_empty_directories_fail(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaises(RuntimeError): find_latest_excel_files(root)
            with self.assertRaises(RuntimeError): find_latest_excel_files(root / "missing")

    def test_message_attachments_and_smtp(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            files = [root / "a_20260714.xlsx", root / "b_20260714.xlsx"]
            for path in files: path.write_bytes(path.name.encode())
            recipients = parse_recipients("one@example.com, two@example.com, ")
            message = build_message("sender@gmail.com", recipients, date(2026, 7, 14), files)
            send_message(message, "sender@gmail.com", "abcd efgh ijkl mnop", FakeSMTP)
            smtp = FakeSMTP.instances[-1]
            self.assertEqual((smtp.host, smtp.port), ("smtp.gmail.com", 465))
            self.assertEqual(smtp.login_args, ("sender@gmail.com", "abcdefghijklmnop"))
            self.assertEqual([p.get_filename() for p in message.iter_attachments()], [p.name for p in files])

    def test_empty_recipient_list_fails(self):
        with self.assertRaises(RuntimeError):
            parse_recipients(" , ")

def write_xlsx(path, ranks):
    workbook = Workbook()
    for rank in ranks: workbook.active[f"A{rank}"].value = rank
    workbook.save(path)

class CompletenessTests(unittest.TestCase):
    def test_format_ranks_groups_consecutive(self):
        self.assertEqual(format_ranks([79, 80, 81, 83, 90, 91]), "79–81、83、90–91")
        self.assertEqual(format_ranks([5]), "5")

    def test_reports_missing_ranks_and_unreadable_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            full, partial, broken = root / "a_20260714.xlsx", root / "b_20260714.xlsx", root / "c_20260714.xlsx"
            write_xlsx(full, range(1, 101))
            write_xlsx(partial, [r for r in range(1, 101) if r not in (3, 4, 50)])
            broken.write_bytes(b"not an xlsx")
            result = check_completeness([full, partial, broken])
            self.assertEqual(result[full], [])
            self.assertEqual(result[partial], [3, 4, 50])
            self.assertIsNone(result[broken])

    def test_complete_message_keeps_plain_subject_and_says_checked(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "a_20260714.xlsx"
            write_xlsx(path, range(1, 101))
            message = build_message("s@gmail.com", ["r@example.com"], date(2026, 7, 14),
                                    [path], check_completeness([path]))
            self.assertEqual(message["Subject"], "暢銷書排行榜 2026-07-14")
            self.assertIn("所有附件皆完整", message.get_body().get_content())

    def test_incomplete_message_flags_subject_and_lists_ranks(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "a_20260714.xlsx"
            write_xlsx(path, [r for r in range(1, 101) if r not in (79, 80, 83)])
            message = build_message("s@gmail.com", ["r@example.com"], date(2026, 7, 14),
                                    [path], check_completeness([path]))
            self.assertIn("缺件提醒", message["Subject"])
            body = message.get_body().get_content()
            self.assertIn("缺 3 本", body)
            self.assertIn("79–80、83", body)

class FailedSourceTests(unittest.TestCase):
    def test_failed_source_flags_subject_and_names_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "books_20260714.xlsx"
            write_xlsx(path, range(1, 101))
            message = build_message("s@gmail.com", ["r@example.com"], date(2026, 7, 14),
                                    [path], check_completeness([path]), ["天瓏"])
            self.assertEqual(message["Subject"], "【抓取失敗】暢銷書排行榜 2026-07-14（天瓏 失敗）")
            self.assertIn("天瓏", message.get_body().get_content())
            self.assertEqual(len(list(message.iter_attachments())), 1)

    def test_failure_with_no_files_still_builds_message(self):
        message = build_message("s@gmail.com", ["r@example.com"], date(2026, 7, 14),
                                [], {}, ["天瓏", "博客來"])
        self.assertIn("天瓏、博客來 失敗", message["Subject"])
        self.assertIn("沒有可附上", message.get_body().get_content())
        self.assertEqual(list(message.iter_attachments()), [])

    def test_failed_and_incomplete_show_both_tags(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "books_20260714.xlsx"
            write_xlsx(path, range(1, 90))
            message = build_message("s@gmail.com", ["r@example.com"], date(2026, 7, 14),
                                    [path], check_completeness([path]), ["天瓏"])
            self.assertTrue(message["Subject"].startswith("【抓取失敗】【缺件提醒】"))

if __name__ == "__main__": unittest.main()
