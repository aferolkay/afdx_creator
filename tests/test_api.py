"""API tests. No OMNeT++ toolchain required -- validation is exercised with a fake binary."""

from __future__ import annotations

import os
import stat

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("AFDX_GENERATOR_PROJECTS_DIR", str(tmp_path / "projects"))
    monkeypatch.setenv("AFDX_GENERATOR_OUTPUT_DIR", str(tmp_path / "output"))
    monkeypatch.setenv("AFDX_GENERATOR_ENV_FILE", str(tmp_path / "env.json"))

    from afdx_generator.app import create_app

    return TestClient(create_app())


SMALL_NETWORK = {
    "nodes": [
        {"id": "es0", "kind": "end_system", "label": "E0"},
        {"id": "es1", "kind": "end_system", "label": "E1"},
        {"id": "sw1", "kind": "switch", "label": "S1"},
    ],
    "edges": [
        {"id": "e1", "node_a_id": "es0", "node_b_id": "sw1", "length_m": 10.0},
        {"id": "e2", "node_a_id": "sw1", "node_b_id": "es1", "length_m": 10.0},
    ],
    "virtual_links": [
        {
            "id": "vl1", "hex_vl_id": "0x1", "label": "V1", "frame_bytes": 256,
            "source_node_id": "es0", "destination_node_ids": ["es1"],
            "bag_s": 0.002, "offset_s": 0.0,
        }
    ],
}


def _make_project(client, body=SMALL_NETWORK, name="test net"):
    project_id = client.post("/api/projects", json={"name": name}).json()["id"]
    response = client.put(f"/api/projects/{project_id}", json=body)
    assert response.status_code == 200
    return project_id


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_constants_are_served_for_the_frontend(client):
    """The browser duplicates the rho/sigma formula; it must read these rather than hardcode them."""
    data = client.get("/api/constants").json()
    assert data["phy_overhead_bits"] == 160
    assert data["default_sigma_margin_factor"] == 4.0


def test_clocks_round_trip_and_generate_in_selected_directory(client, tmp_path):
    project_id = _make_project(client)
    project = client.get(f"/api/projects/{project_id}").json()
    settings = project["general_settings"]
    settings["output_directory"] = str(tmp_path / "chosen output")
    settings["end_system_clock"]["drift_ppm"] = 100
    nodes = project["nodes"]
    nodes[-1]["clock"] = {"oscillator": "random", "drift_ppm": -50}
    response = client.put(f"/api/projects/{project_id}", json={"nodes": nodes, "general_settings": settings})
    assert response.status_code == 200
    restored = client.get(f"/api/projects/{project_id}").json()
    assert restored["general_settings"]["end_system_clock"]["drift_ppm"] == 100
    assert restored["nodes"][-1]["clock"]["oscillator"] == "random"
    response = client.post(f"/api/projects/{project_id}/generate")
    assert response.status_code == 200
    assert response.json()["directory"] == str(tmp_path / "chosen output")
    ini = (tmp_path / "chosen output" / "test_net.ini").read_text()
    assert 'SwitchB[0].clock.oscillator.initialDriftRate = -50ppm' in ini


def test_invalid_clock_settings_do_not_replace_saved_project(client):
    project_id = _make_project(client)
    response = client.put(f"/api/projects/{project_id}", json={
        "general_settings": {"end_system_clock": {"oscillator": "random", "change_interval_s": 0}}})
    assert response.status_code == 422
    assert client.get(f"/api/projects/{project_id}").json()["general_settings"]["end_system_clock"]["oscillator"] == "constant"


def test_project_lifecycle(client):
    created = client.post("/api/projects", json={"name": "my net"}).json()
    project_id = created["id"]

    assert any(p["id"] == project_id for p in client.get("/api/projects").json())
    assert client.get(f"/api/projects/{project_id}").json()["name"] == "my net"

    assert client.delete(f"/api/projects/{project_id}").status_code == 204
    assert client.get(f"/api/projects/{project_id}").status_code == 404


def test_unknown_project_is_404(client):
    assert client.get("/api/projects/nope").status_code == 404


def test_problems_endpoint_reports_topology_faults(client):
    broken = dict(SMALL_NETWORK)
    broken = {
        **SMALL_NETWORK,
        "nodes": SMALL_NETWORK["nodes"] + [{"id": "sw9", "kind": "switch", "label": "S9"}],
    }
    project_id = _make_project(client, broken)
    problems = client.get(f"/api/projects/{project_id}/problems").json()["problems"]
    assert any("S9" in p for p in problems)


def test_generate_writes_files_and_reports_routes(client):
    project_id = _make_project(client)
    result = client.post(f"/api/projects/{project_id}/generate").json()

    names = set(result["files"])
    assert "test_net.ned" in names        # note the space in "test net" became an underscore
    assert "test_net.ini" in names
    assert "S1.txt" in names
    assert result["virtual_links"][0]["route"] == "es0->sw1->es1"


def test_generate_rejects_an_invalid_topology(client):
    broken = {**SMALL_NETWORK, "edges": []}
    project_id = _make_project(client, broken)
    response = client.post(f"/api/projects/{project_id}/generate")
    assert response.status_code == 400
    assert response.json()["detail"]["problems"]


def test_documentation_embeds_exports_in_selected_output(client, tmp_path):
    from base64 import b64encode
    from PIL import Image
    from xml.etree import ElementTree

    project_id = _make_project(client)
    client.put(f"/api/projects/{project_id}", json={"general_settings": {
        "output_directory": str(tmp_path / "documentation output"),
        "switch_fabric_delay_s": 0.00014,
        "switch_clock": {"oscillator": "random", "drift_ppm": 25},
    }})
    result = client.post(f"/api/projects/{project_id}/documentation")
    assert result.status_code == 200
    payload = result.json()
    directory = tmp_path / "documentation output" / "docs"
    assert payload["directory"] == str(directory)
    assert list(directory.parent.iterdir()) == [directory]
    assert {p.name for p in directory.iterdir()} == {
        "test_net_documentation.html", "test_net_topology.png",
        "test_net_virtual_links.png", "test_net_virtual_links.csv",
    }
    response = client.get(payload["url"])
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["content-disposition"].startswith("inline")
    html = response.text
    for file in directory.iterdir():
        if file.suffix == ".html":
            continue
        assert f'download="{file.name}"' in html
        assert b64encode(file.read_bytes()).decode() in html
        if file.suffix == ".png":
            with Image.open(file) as image:
                assert image.width == 3840 and image.format == "PNG"
                image.verify()
    assert html == (directory / payload["filename"]).read_text()
    assert html.index('id="topology"') < html.index('id="virtual-links"') < html.index('id="appendix"')
    assert "140us" in html and "random" in html and "25 ppm" in html
    assert "E0 → S1 → E1" in html
    assert '<script src=' not in html and '<link ' not in html and '<img ' not in html
    svg = ElementTree.fromstring(html[html.index('<svg '):html.index('</svg>') + 6])
    ns = {"svg": "http://www.w3.org/2000/svg"}
    assert len(svg.findall("svg:g", ns)) == 3
    assert len(svg.findall("svg:line", ns)) == 2
    # All nodes default to (0, 0) in this fixture; exported boxes must be distinct.
    rectangles = svg.findall("svg:g/svg:rect", ns)
    assert len({(r.attrib["x"], r.attrib["y"]) for r in rectangles}) == 3
    download = client.get(payload["url"] + "?download=true")
    assert download.headers["content-disposition"].startswith("attachment")
    assert download.text == html


def test_documentation_preserves_multicast_timing_and_escapes_labels(client):
    import csv
    from pathlib import Path
    from copy import deepcopy

    network = deepcopy(SMALL_NETWORK)
    network["nodes"].append({"id": "es2", "kind": "end_system", "label": "E2"})
    network["edges"].append({"id": "e3", "node_a_id": "sw1", "node_b_id": "es2"})
    network["nodes"][0]["label"] = '<script>alert("node")</script>'
    network["virtual_links"][0].update({
        "label": "<img src=x onerror=alert(1)>",
        "destination_node_ids": ["es1", "es2"], "frame_bytes_max": 512,
        "arrival_pattern": "uniform", "arrival_min_s": 0.003, "arrival_max_s": 0.008,
        "rho_bps": 9000000, "sigma_bits": 30000,
    })
    project_id = _make_project(client, network, name="<script>project</script>")
    payload = client.post(f"/api/projects/{project_id}/documentation").json()
    html = client.get(payload["url"]).text
    with (Path(payload["directory"]) / payload["filename"].replace("_documentation.html", "_virtual_links.csv")).open(encoding="utf-8-sig", newline="") as stream:
        headers, row = csv.reader(stream)
    assert len(headers) == len(row) == 10
    assert row[3:] == ["E1, E2", "256–512", "2", "Uniform gap 3–8", "0", "9*", "30000*"]
    assert "&lt;script&gt;project&lt;/script&gt;" in html
    assert "<script>project</script>" not in html and '<script>alert' not in html
    assert "<img src=x" not in html
    assert "256–512" in html and "Uniform gap 3–8" in html
    assert "<div>E1</div><div>E2</div>" in html
    assert "Manual" in html and "30000" in html
    assert "E1" in html and "E2" in html


def test_documentation_rejects_invalid_topology_and_missing_projects(client):
    assert client.post("/api/projects/missing/documentation").status_code == 404
    project_id = _make_project(client, {**SMALL_NETWORK, "edges": []})
    assert client.get(f"/api/projects/{project_id}/documentation").status_code == 404
    response = client.post(f"/api/projects/{project_id}/documentation")
    assert response.status_code == 400
    assert response.json()["detail"]["problems"]


def test_traffic_suggestion_matches_the_python_formula(client):
    response = client.post("/api/suggest-traffic", json={"payload_bytes": 1183, "bag_s": 0.001})
    data = response.json()
    assert data["lmax_bits"] == 10000
    assert data["rho_bps"] == pytest.approx(10e6)
    assert data["sigma_bits"] == pytest.approx(40000)


def test_validation_without_a_configured_binary_fails_clearly(client):
    project_id = _make_project(client)
    result = client.post(f"/api/projects/{project_id}/validate").json()
    assert result["passed"] is False
    assert result["issues"][0]["kind"] == "launch_failure"
    assert "binary" in result["issues"][0]["message"].lower()


def _write_fake_binary(path, output, exit_code=0):
    path.write_text(f"#!/bin/sh\ncat <<'EOF'\n{output}\nEOF\nexit {exit_code}\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    return path


def test_validation_passes_against_a_clean_fake_run(client, tmp_path):
    binary = _write_fake_binary(
        tmp_path / "fake_sim.sh",
        "Running simulation...\n<!> Simulation time limit reached -- at t=1s\nEnd.",
    )
    client.put("/api/environment", json={"binary_path": str(binary)})

    project_id = _make_project(client)
    result = client.post(f"/api/projects/{project_id}/validate").json()
    assert result["passed"] is True
    assert result["issues"] == []


def test_validation_surfaces_policer_drops_from_a_failing_run(client, tmp_path):
    binary = _write_fake_binary(
        tmp_path / "fake_sim.sh",
        "Running simulation...\n"
        "TOKEN_INSUFFICIENT (VL:1) SW:0\n"
        "TOKEN_INSUFFICIENT (VL:1) SW:0\n"
        "End.",
    )
    client.put("/api/environment", json={"binary_path": str(binary)})

    project_id = _make_project(client)
    result = client.post(f"/api/projects/{project_id}/validate").json()

    assert result["passed"] is False
    drop = next(i for i in result["issues"] if i["kind"] == "policer_drop")
    assert drop["count"] == 2 and drop["virtual_link"] == "1"
    assert "sigma" in drop["hint"]


def test_environment_config_round_trips(client):
    payload = {"binary_path": "/tmp/x", "afdx_src_dir": "/tmp/afdx"}
    client.put("/api/environment", json=payload)
    stored = client.get("/api/environment").json()
    assert stored["binary_path"] == "/tmp/x"
    assert stored["afdx_src_dir"] == "/tmp/afdx"


def test_ptp_enable_edit_generate_and_disable(client, tmp_path):
    project_id = _make_project(client, name="ptp test")
    response = client.put(f"/api/projects/{project_id}", json={
        "general_settings": {"ptp_enabled": True, "ptp_master_node_id": "es1"}})
    assert response.status_code == 200
    project = response.json()
    links = project["virtual_links"]
    ptp = [v for v in links if v["is_ptp"]]
    assert [v["hex_vl_id"] for v in ptp] == ["0x1400", "0x1401"]
    assert ptp[0]["destination_node_ids"] == ["es1"]
    ptp[1]["period_s"], ptp[1]["offset_s"] = .256, .002
    ptp[1]["bag_s"] = .032
    client.put(f"/api/projects/{project_id}", json={"virtual_links": links})
    project = client.get(f"/api/projects/{project_id}").json()
    assert project["virtual_links"][-1]["bag_s"] == .001
    assert project["virtual_links"][-1]["period_s"] == .256
    assert client.post(f"/api/projects/{project_id}/generate").status_code == 200
    ini = (tmp_path / "output" / "ptp_test" / "ptp_test.ini").read_text()
    assert "ES[1].ptp.syncInterval = 256ms" in ini
    assert "ES[1].ptp.offset = 2ms" in ini
    response = client.put(f"/api/projects/{project_id}", json={
        "general_settings": {"ptp_enabled": False}})
    assert len(response.json()["virtual_links"]) == 1
