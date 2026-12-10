"""The download: cache, rate limit, and error handling. No test calls the network."""
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path

from tools.fetch import USER_AGENT, FetchError, Fetcher, cache_path


class FakeReply(io.BytesIO):
    def __init__(self, body: bytes, status: int = 200):
        super().__init__(body)
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class FakeOpener:
    """Replies from a script: each entry is (status, body) or an exception."""

    def __init__(self, script):
        self.script = list(script)
        self.requests = []

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        status, body = item
        if status >= 400:
            raise urllib.error.HTTPError(request.full_url, status, "error", {}, io.BytesIO(body))
        return FakeReply(body, status)


class FakeClock:
    def __init__(self):
        self.now = 0.0
        self.slept = []

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


def make(tmp, script, min_interval=1.0):
    opener, clock = FakeOpener(script), FakeClock()
    f = Fetcher(Path(tmp), min_interval=min_interval, opener=opener, sleep=clock.sleep, clock=clock.clock)
    return f, opener, clock


OK = (200, b'{"a": 1}')


class FetchTests(unittest.TestCase):
    def test_second_get_uses_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            f, opener, _ = make(tmp, [OK])
            self.assertEqual(f.get_json("https://x/a"), {"a": 1})
            self.assertEqual(f.get_json("https://x/a"), {"a": 1})
            self.assertEqual(len(opener.requests), 1)
            self.assertEqual(f.requests_made, 1)

    def test_rate_limit_waits(self):
        with tempfile.TemporaryDirectory() as tmp:
            f, _, clock = make(tmp, [OK, OK], min_interval=1.0)
            f.get_json("https://x/a")
            f.get_json("https://x/b")
            self.assertGreaterEqual(sum(clock.slept), 1.0)

    def test_html_error_body_is_not_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            f, _, _ = make(tmp, [(200, b"<!DOCTYPE html><html>404</html>")])
            with self.assertRaises(FetchError):
                f.get_json("https://x/a")
            self.assertFalse(cache_path(Path(tmp), "https://x/a").exists())
            self.assertEqual(list(Path(tmp).rglob("*.json")), [])

    def test_404_raises_and_caches_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            f, opener, _ = make(tmp, [(404, b"<html>not found</html>")])
            with self.assertRaises(FetchError):
                f.get_json("https://x/a")
            self.assertEqual(len(opener.requests), 1, "a 404 is not tried again")
            self.assertEqual(list(Path(tmp).rglob("*")), [])

    def test_retries_on_500_then_succeeds(self):
        with tempfile.TemporaryDirectory() as tmp:
            f, opener, clock = make(tmp, [(500, b"x"), TimeoutError("slow"), OK])
            self.assertEqual(f.get_json("https://x/a"), {"a": 1})
            self.assertEqual(len(opener.requests), 3)
            self.assertIn(5, clock.slept)
            self.assertIn(15, clock.slept)

    def test_gives_up_after_three_tries(self):
        with tempfile.TemporaryDirectory() as tmp:
            f, opener, _ = make(tmp, [(500, b"x")] * 3)
            with self.assertRaises(FetchError):
                f.get_json("https://x/a")
            self.assertEqual(len(opener.requests), 3)

    def test_resume_after_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            f, _, _ = make(tmp, [OK])
            f.get_json("https://x/a")
            g, opener, _ = make(tmp, [])
            self.assertEqual(g.get_json("https://x/a"), {"a": 1})
            self.assertEqual(len(opener.requests), 0)
            self.assertEqual(g.requests_made, 0)

    def test_damaged_cache_file_is_fetched_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = cache_path(Path(tmp), "https://x/a")
            p.parent.mkdir(parents=True)
            p.write_text('{"a": ')
            f, opener, _ = make(tmp, [OK])
            self.assertEqual(f.get_json("https://x/a"), {"a": 1})
            self.assertEqual(len(opener.requests), 1)
            self.assertEqual(json.loads(p.read_text()), {"a": 1})

    def test_cached_replies_counts_one_for_each_url(self):
        from tools.fetch import cached_replies
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(cached_replies(Path(tmp)), 0)
            f, _, _ = make(tmp, [OK, OK])
            f.get_json("https://x/a")
            f.get_json("https://x/b")
            f.get_json("https://x/a")
            self.assertEqual(cached_replies(Path(tmp)), 2)
            self.assertEqual(cached_replies(Path(tmp) / "absent"), 0)

    def test_user_agent_has_no_personal_data(self):
        self.assertEqual(USER_AGENT, "belgian-law-lean/0.1 (research)")
        with tempfile.TemporaryDirectory() as tmp:
            f, opener, _ = make(tmp, [OK])
            f.get_json("https://x/a")
            self.assertEqual(opener.requests[0].get_header("User-agent"), USER_AGENT)

    def test_different_urls_have_different_paths(self):
        a = cache_path(Path("c"), "https://x/a?take=1")
        b = cache_path(Path("c"), "https://x/a?take=2")
        self.assertNotEqual(a, b)
        self.assertEqual(a.suffix, ".json")
        self.assertEqual(len(a.relative_to("c").parts), 2)


if __name__ == "__main__":
    unittest.main()


class TextTests(unittest.TestCase):
    PAGE = (200, "<html>Arrêté é</html>".encode("utf-8"))

    def test_text_is_cached_compressed_and_read_back(self):
        import gzip
        with tempfile.TemporaryDirectory() as tmp:
            f, opener, _ = make(tmp, [self.PAGE])
            self.assertEqual(f.get_text("https://x/t/1"), "<html>Arrêté é</html>")
            self.assertEqual(f.get_text("https://x/t/1"), "<html>Arrêté é</html>")
            self.assertEqual(len(opener.requests), 1)
            files = list(Path(tmp).glob("*/*.html.gz"))
            self.assertEqual(len(files), 1)
            self.assertEqual(gzip.decompress(files[0].read_bytes()).decode("utf-8"), "<html>Arrêté é</html>")
            self.assertTrue(f.cached_text("https://x/t/1"))
            self.assertEqual(opener.requests[0].get_header("Accept"), "text/html")

    def test_body_that_is_not_utf8_is_not_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            f, _, _ = make(tmp, [(200, b"\xff\xfe bad")])
            with self.assertRaises(FetchError):
                f.get_text("https://x/t/2")
            self.assertFalse(f.cached_text("https://x/t/2"))

    def test_text_and_json_caches_are_apart(self):
        with tempfile.TemporaryDirectory() as tmp:
            f, _, _ = make(tmp, [self.PAGE])
            f.get_text("https://x/t/3")
            from tools.fetch import cached_replies
            self.assertEqual(cached_replies(Path(tmp)), 0, "cached_replies counts JSON replies only")
