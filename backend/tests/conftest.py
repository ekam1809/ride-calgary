import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ["RIDE_OPEN_DATA"] = os.path.join(ROOT, "tests", "fixtures", "no_open_data")  # tests stay offline

from tests.fixtures.make_sample_osm import LAT0, LON0, DLAT, DLON  # noqa: E402

FIXTURE = os.path.join(ROOT, "tests", "fixtures", "calgary_sample.osm")


def pt(r: float, c: float) -> tuple[float, float]:
    """Grid (row, col) of the synthetic fixture -> (lat, lon)."""
    return LAT0 + r * DLAT, LON0 + c * DLON


def pts(r, c) -> str:
    lat, lon = pt(r, c)
    return f"{lat},{lon}"


@pytest.fixture(scope="session")
def g():
    from app.osm_import import build_graph
    return build_graph(FIXTURE)


@pytest.fixture()
def graph_file(g, tmp_path, monkeypatch):
    from app import service
    path = str(tmp_path / "g.json.gz")
    g.save(path)
    monkeypatch.setenv("RIDE_GRAPH", path)
    monkeypatch.delenv("GOOGLE_MAPS_API_KEY", raising=False)
    service.graph.cache_clear()
    yield path
    service.graph.cache_clear()
