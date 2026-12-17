from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from afdx_generator.app import app
from afdx_generator.models.project import Project
from afdx_generator.trafficmath.timeline import Scenario, timeline


@pytest.fixture
def network():
    path = Path(__file__).parents[1] / "projects" / "ThreeEndsystems.json"
    return Project.model_validate_json(path.read_text())


def test_three_end_systems(network):
    client = TestClient(app)
    body = dict(project=network.model_dump(mode="json"), sources={"es1": {}, "es2": {}})
    result = client.post("/api/timeline", json=body).json()
    assert result["hyperperiod_us"] == 4000
    assert result["overlaps"] == []
    e0, e1 = result["rows"]
    assert [len(row["packets"]) for row in (e0, e1)] == [12, 14]
    assert e0["packets"][0]["end"] == 46.32
    assert e0["packets"][1]["start"] == 500
    assert e0["packets"][1]["end"] == 623.04
    body["sources"]["es2"] = {"lead_us": 200}
    shifted = client.post("/api/timeline", json=body).json()
    assert len(shifted["overlaps"]) == 12
    assert shifted["overlaps"][:2] == [[0, 25.84], [500, 623.04]]
    assert shifted["rows"][0] == e0


def test_drift_and_link_override(network):
    network.edges[1].datarate_bps = 50e6
    result = timeline(network, {"es2": Scenario(lead_us=-20, drift_ppm=100)})
    packets = result["rows"][0]["packets"]
    assert packets[0]["start"] == pytest.approx(220 / 1.0001)
    assert packets[-1]["start"] == pytest.approx(7220 / 1.0001)
    assert packets[0]["end"] - packets[0]["start"] == pytest.approx(51.68)
    assert result["overlaps"] == []


def test_period_and_sporadic_preview(network):
    a, b = network.virtual_links[:2]
    a.period_s = .003
    a.offset_s = None
    b.arrival_pattern = "uniform"
    b.arrival_max_s = .003
    sources = {"es1": Scenario()}
    result = timeline(network, sources)
    assert result["hyperperiod_us"] == 3000
    assert [p["start"] for p in result["rows"][0]["packets"]] == [3000]
    assert timeline(network, sources, mean_gaps=True)["hyperperiod_us"] == 6000


def test_touching_frames_and_partial_first_packet(network):
    network.virtual_links = [network.virtual_links[1], network.virtual_links[4]]
    sources = {"es1": Scenario(), "es2": Scenario(lead_us=153.68)}
    assert timeline(network, sources)["overlaps"] == []
    sources["es2"] = Scenario(lead_us=210)
    assert timeline(network, sources)["overlaps"][0] == [0, 15.84]
