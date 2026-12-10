"""Download JSON or text with a cache and a rate limit.

A reply enters the cache only if the status is 200 and the body is valid JSON (`get_json`) or
valid UTF-8 (`get_text`; it is stored compressed, as `.html.gz`).
A URL in the cache is never requested again. A run that stops can continue.
"""
import gzip
import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

USER_AGENT = "belgian-law-lean/0.1 (research)"
RETRY_WAITS = (5, 15, 45)
TIMEOUT = 120


class FetchError(Exception):
    """The URL gave no valid JSON."""


def cache_path(cache_dir: Path, url: str) -> Path:
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
    return Path(cache_dir) / digest[:2] / (digest[2:] + ".json")


def text_path(cache_dir: Path, url: str) -> Path:
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
    return Path(cache_dir) / digest[:2] / (digest[2:] + ".html.gz")


def cached_replies(cache_dir: Path) -> int:
    """The number of replies in the cache. Each one is exactly one successful request."""
    return sum(1 for _ in Path(cache_dir).glob("*/*.json"))


class Fetcher:
    def __init__(self, cache_dir: Path, min_interval: float = 1.0, opener=None,
                 sleep=time.sleep, clock=time.monotonic):
        self.cache_dir = Path(cache_dir)
        self.min_interval = min_interval
        self._open = opener or urllib.request.urlopen
        self._sleep = sleep
        self._clock = clock
        self._last = None
        self.requests_made = 0

    def cached(self, url: str) -> bool:
        return self._read(cache_path(self.cache_dir, url)) is not None

    def cached_text(self, url: str) -> bool:
        return self._read_text(text_path(self.cache_dir, url)) is not None

    def get_text(self, url: str) -> str:
        path = text_path(self.cache_dir, url)
        hit = self._read_text(path)
        if hit is not None:
            return hit
        body = self._download(url, accept="text/html")
        try:
            text = body.decode("utf-8")
        except UnicodeDecodeError as e:
            raise FetchError(f"{url}: the body is not UTF-8") from e
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(gzip.compress(body))
        os.replace(tmp, path)
        return text

    @staticmethod
    def _read_text(path: Path):
        try:
            return gzip.decompress(path.read_bytes()).decode("utf-8")
        except (OSError, ValueError, EOFError):
            return None

    def get_json(self, url: str):
        path = cache_path(self.cache_dir, url)
        hit = self._read(path)
        if hit is not None:
            return hit[0]
        body = self._download(url)
        try:
            data = json.loads(body)
        except ValueError as e:
            raise FetchError(f"{url}: the body is not JSON: {body[:60]!r}") from e
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(body)
        os.replace(tmp, path)
        return data

    @staticmethod
    def _read(path: Path):
        """The cached value in a one-element tuple, or None. A damaged file counts as absent."""
        try:
            return (json.loads(path.read_bytes()),)
        except (OSError, ValueError):
            return None

    def _wait(self):
        if self._last is not None:
            rest = self.min_interval - (self._clock() - self._last)
            if rest > 0:
                self._sleep(rest)
        self._last = self._clock()

    def _download(self, url: str, accept: str = "application/json") -> bytes:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
        error = None
        for attempt in range(len(RETRY_WAITS)):
            if attempt:
                self._sleep(RETRY_WAITS[attempt - 1])
            self._wait()
            self.requests_made += 1
            try:
                with self._open(request, timeout=TIMEOUT) as reply:
                    status = getattr(reply, "status", 200)
                    if status != 200:
                        raise FetchError(f"{url}: status {status}")
                    return reply.read()
            except urllib.error.HTTPError as e:
                if e.code < 500:
                    raise FetchError(f"{url}: status {e.code}") from e
                error = e
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                error = e
        raise FetchError(f"{url}: no reply after {len(RETRY_WAITS)} tries: {error}")
