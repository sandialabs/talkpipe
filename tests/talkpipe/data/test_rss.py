import pickle

import feedparser

from talkpipe.chatterlang.compiler import compile
from talkpipe.data import rss


def test_rss(monkeypatch):
    with open("tests/talkpipe/data/sample_feed.pkl", "rb") as f:
        sample_rss = pickle.load(f)

    monkeypatch.setattr(feedparser, "parse", lambda x: sample_rss)

    ans = list(
        rss.rss_monitor(
            "http://example.com/feed", db_path=":memory:", poll_interval_minutes=-1
        )
    )
    for item in ans:
        assert isinstance(item, dict)
        assert "title" in item
        assert "link" in item
        assert "published" in item
        assert "summary" in item
        assert "author" in item
    assert len(ans) == 8


def test_rss_segment(monkeypatch):
    with open("tests/talkpipe/data/sample_feed.pkl", "rb") as f:
        sample_rss = pickle.load(f)

    monkeypatch.setattr(feedparser, "parse", lambda x: sample_rss)

    code = """
    INPUT FROM rss[url="http://example.com/feed", db_path=":memory:", poll_interval_minutes=-1]
    """
    compiled = compile(code)
    f = compiled.as_function()
    ans = list(f())

    for item in ans:
        assert isinstance(item, dict)
        assert "title" in item
        assert "link" in item
        assert "published" in item
        assert "summary" in item
        assert "author" in item
    assert len(ans) == 8


def test_rss_closes_database_when_consumer_stops_early(monkeypatch, tmp_path):
    """The SQLite connection must be released even if the caller abandons the
    generator (e.g. via firstN); otherwise the file handle leaks for the
    process lifetime."""
    import sqlite3

    with open("tests/talkpipe/data/sample_feed.pkl", "rb") as f:
        sample_rss = pickle.load(f)
    monkeypatch.setattr(feedparser, "parse", lambda x: sample_rss)

    opened = []
    real_connect = sqlite3.connect

    class Tracking:
        def __init__(self, conn):
            self._conn = conn
            self.closed = False

        def close(self):
            self.closed = True
            self._conn.close()

        def __getattr__(self, name):
            return getattr(self._conn, name)

    def tracking_connect(*a, **k):
        conn = Tracking(real_connect(*a, **k))
        opened.append(conn)
        return conn

    monkeypatch.setattr(sqlite3, "connect", tracking_connect)
    gen = rss.rss_monitor("http://example.com/feed", db_path=str(tmp_path / "f.db"))
    next(gen)
    gen.close()
    assert opened
    assert opened[0].closed


def test_rss_warns_when_the_feed_cannot_be_read(monkeypatch, caplog):
    """A wrong address must not look like an empty feed: feedparser reports an
    HTTP error or a non-feed document without raising, so the source logs it."""
    import logging

    not_found = feedparser.FeedParserDict(
        status=404, bozo=True, bozo_exception=Exception("not XML"), entries=[]
    )
    monkeypatch.setattr(feedparser, "parse", lambda x: not_found)
    with caplog.at_level(logging.WARNING, logger="talkpipe.data.rss"):
        ans = list(
            rss.rss_monitor("http://example.com/missing", poll_interval_minutes=-1)
        )
    assert ans == []
    assert "HTTP status 404" in caplog.text
    assert "http://example.com/missing" in caplog.text

    caplog.clear()
    garbage = feedparser.FeedParserDict(
        bozo=True, bozo_exception=Exception("syntax error"), entries=[]
    )
    monkeypatch.setattr(feedparser, "parse", lambda x: garbage)
    with caplog.at_level(logging.WARNING, logger="talkpipe.data.rss"):
        list(rss.rss_monitor("http://example.com/page", poll_interval_minutes=-1))
    assert "syntax error" in caplog.text


def test_a_readable_feed_logs_no_warning(monkeypatch, caplog):
    import logging

    with open("tests/talkpipe/data/sample_feed.pkl", "rb") as f:
        sample_rss = pickle.load(f)
    monkeypatch.setattr(feedparser, "parse", lambda x: sample_rss)
    with caplog.at_level(logging.WARNING, logger="talkpipe.data.rss"):
        list(rss.rss_monitor("http://example.com/feed", poll_interval_minutes=-1))
    assert "Could not read" not in caplog.text
