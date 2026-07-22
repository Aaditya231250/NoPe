"""Side-effect-free source admission and local-fixture loading."""

from nope.discovery.sources.fixture import load_fixture_snapshot
from nope.discovery.sources.manual import ingest_manual_content, manual_url_seeds

__all__ = ["ingest_manual_content", "load_fixture_snapshot", "manual_url_seeds"]
