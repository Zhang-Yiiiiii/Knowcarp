"""Tests for CrawlManifest — no network required."""
import json
import tempfile
from pathlib import Path
from crawler.core.manifest import CrawlManifest, SourceState


class TestSourceState:
    def test_defaults(self):
        s = SourceState(name="test")
        assert s.name == "test"
        assert s.articles_count == 0
        assert s.last_crawl == ""
        assert s.urls_seen == set()

    def test_to_dict(self):
        s = SourceState(name="test", articles_count=5,
                        urls_seen={"a", "b"})
        d = s.to_dict()
        assert d["name"] == "test"
        assert d["articles_count"] == 5
        assert len(d["urls_seen"]) == 2

    def test_from_dict(self):
        d = {"name": "x", "articles_count": 3,
             "urls_seen": ["u1", "u2"], "last_crawl": "2026-01-01"}
        s = SourceState.from_dict(d)
        assert s.name == "x"
        assert s.articles_count == 3
        assert s.urls_seen == {"u1", "u2"}


class TestCrawlManifest:
    def test_new_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "manifest.json"
            m = CrawlManifest(path=str(p))
            assert len(m.sources) == 0
            m.save()
            assert p.exists()

    def test_add_and_retrieve(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "m.json"
            m = CrawlManifest(path=str(p))
            m.update("src1", ["url1", "url2"], newest_id="url1",
                     last_date="2026-05-01")
            assert m.get("src1").articles_count == 2
            assert m.is_new("src1", "url3") is True
            assert m.is_new("src1", "url1") is False

    def test_persistence(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "m.json"
            m1 = CrawlManifest(path=str(p))
            m1.update("s", ["u1", "u2"])
            m1.save()

            m2 = CrawlManifest(path=str(p))
            assert m2.get("s").articles_count == 2
            assert "u1" in m2.get("s").urls_seen
