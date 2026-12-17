"""Worker with stand-in AI providers, for UI smoke tests only (no network, no cost).

    uv run python scripts/fake_worker.py

Never use with real users: its "analysis" is a fixed formalwear example.
"""
import sys
import time

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1] / "tests"))
from capture_helpers import FakeAnalyzer, FakeGenerator, FakeImageEmbedder, FakeTextEmbedder
from mylo_api.db.session import SessionLocal
from mylo_api.intelligence.providers import Providers
from mylo_api.media.storage import get_storage
from mylo_api.worker import run_once
from mylo_api.stylist.pipeline import StylistProviders
from stylist_fakes import FakePlaces, FakeWeather, RuleStylistAgent

p = Providers(FakeAnalyzer(), FakeGenerator(colour=(232, 217, 196)), FakeTextEmbedder(), FakeImageEmbedder())
# Stylist: the rule-based stand-in, a small fake map and a cold, wet forecast.
p.stylist = StylistProviders(RuleStylistAgent(), FakePlaces(), FakeWeather(), None)
s = get_storage()
while True:
    with SessionLocal() as db:
        busy = run_once(db, p, s, "ui-smoke")
    if not busy:
        time.sleep(1)
