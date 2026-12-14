import argparse
import unittest
from unittest import mock

import books_selenium as bs


class FakeBook:
    def __init__(self, rank):
        self.rank = rank


class FakeDriver:
    def __init__(self, num_books):
        self.num_books = num_books

    def get(self, url):
        pass

    def find_elements(self, by, selector):
        return [FakeBook(i + 1) for i in range(self.num_books)]

    def close(self):
        pass


def make_site(fail_times):
    """fail_times: {排名: 前幾次呼叫要失敗}"""
    calls = {}

    def digger(book, driver):
        calls[book.rank] = calls.get(book.rank, 0) + 1
        if calls[book.rank] <= fail_times.get(book.rank, 0):
            return None
        return (book.rank, f"書{book.rank}", "作者", "出版社", "500", "79", "395", "2026/12/01")

    site = {'pages': 1, 'wait_min': 0, 'wait_max': 0, 'digger': digger}
    chart = {'url': 'https://example.test/{}', 'cssselector': 'a'}
    return site, chart, calls


class ScrapeChartTests(unittest.TestCase):
    def setUp(self):
        bs.args = argparse.Namespace(csv=False, xlsx=False)
        for p in (mock.patch.object(bs, 'get_driver', lambda: FakeDriver(5)),
                  mock.patch.object(bs, 'wait_for_seconds', lambda s: None),
                  mock.patch('builtins.print')):
            p.start()
            self.addCleanup(p.stop)
        sleep_patch = mock.patch.object(bs.time, 'sleep')
        self.sleep = sleep_patch.start()
        self.addCleanup(sleep_patch.stop)

    def test_all_success_does_not_retry(self):
        site, chart, calls = make_site({})
        collected, total = bs.scrape_chart(site, chart, retry_rounds=2, retry_delay=300)
        self.assertEqual((collected, total), ({1, 2, 3, 4, 5}, 5))
        self.assertEqual(set(calls.values()), {1})
        self.sleep.assert_not_called()

    def test_retry_round_recovers_failed_books_only(self):
        site, chart, calls = make_site({2: 1, 4: 1})
        collected, total = bs.scrape_chart(site, chart, retry_rounds=2, retry_delay=300)
        self.assertEqual((collected, total), ({1, 2, 3, 4, 5}, 5))
        self.assertEqual(calls, {1: 1, 2: 2, 3: 1, 4: 2, 5: 1})
        self.sleep.assert_called_once_with(300)

    def test_gives_up_after_retry_rounds(self):
        site, chart, calls = make_site({3: 99})
        collected, total = bs.scrape_chart(site, chart, retry_rounds=2, retry_delay=10)
        self.assertEqual((collected, total), ({1, 2, 4, 5}, 5))
        self.assertEqual(calls[3], 3)
        self.assertEqual(self.sleep.call_count, 2)


if __name__ == '__main__':
    unittest.main()
