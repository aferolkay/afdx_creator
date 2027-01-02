"""PTP uses protocol-generated frames and reserved routes, never application sources."""
import pytest

from afdx_generator.codegen.context import assemble, GenerationError
from afdx_generator.codegen.render import render_all
from afdx_generator.codegen.document_exports import table_rows
from afdx_generator.models.project import Project
from afdx_generator.models.topology import TopologyNode
from afdx_generator.storage.project_store import save_project, load_project
from fixtures.simplenetwork_project import build_simplenetwork_project


def enabled_project():
    project = build_simplenetwork_project()
    project.general_settings.ptp_enabled = True
    project.general_settings.ptp_master_node_id = "es3"
    project.sync_ptp_links()
    return project


def test_reserved_links_routes_master_and_policing():
    project = enabled_project()
    links = [v for v in project.virtual_links if v.is_ptp]
    assert len(links) == 7
    for i, vl in enumerate(links):
        assert vl.numeric_id == 0x1400 + i
        assert vl.bag_s == .001
        assert vl.offset_s == 0
        assert vl.effective_period_s == .128
        assert vl.rho_bps == (64 + 20) * 8 / .001
        assert vl.sigma_bits == 2 * (64 + 20) * 8
        assert vl.destination_node_ids == ([f"es{j}" for j in range(7) if j != 3]
                                           if i == 3 else ["es3"])
    context = assemble(project)
    for vl in links:
        plan = next(p for p in context.vl_plans if p.vl_id == vl.id)
        assert len(plan.paths) == len(vl.destination_node_ids)
        assert plan.stream_index == -1
        assert any(vl.route_table_key in table.entries for table in context.route_tables.values())


def test_settings_saved_locked_fields_rebuilt_and_disabled(tmp_path, monkeypatch):
    monkeypatch.setenv("AFDX_GENERATOR_PROJECTS_DIR", str(tmp_path))
    project = enabled_project()
    vl = next(v for v in project.virtual_links if v.is_ptp)
    vl.offset_s, vl.period_s = .0002, .256
    vl.bag_s, vl.hex_vl_id, vl.destination_node_ids = .032, "0x42", ["es6"]
    save_project(project)
    restored = load_project(project.id)
    vl = next(v for v in restored.virtual_links if v.is_ptp)
    assert (vl.offset_s, vl.period_s, vl.bag_s, vl.hex_vl_id) == (.0002, .256, .001, "0x1400")
    assert vl.destination_node_ids == ["es3"]
    restored.general_settings.ptp_master_node_id = "es0"
    restored.sync_ptp_links()
    assert len(next(v for v in restored.virtual_links if v.id == vl.id).destination_node_ids) == 6
    restored.general_settings.ptp_enabled = False
    restored.sync_ptp_links()
    assert len(restored.virtual_links) == 11
    assert not any(v.is_ptp for v in restored.virtual_links)


def test_generated_ptp_ini_and_documentation(tmp_path):
    project = enabled_project()
    master = next(v for v in project.virtual_links if v.source_node_id == "es3" and v.is_ptp)
    master.offset_s, master.period_s = .002, .256
    context = assemble(project)
    ini = render_all(context, tmp_path).ini_file.read_text()
    assert ini.count(".ptp.enabled = true") == 7
    assert ini.count(".ptp.masterId = 3") == 7
    assert ini.count(".ptp.syncVirtualLinkId = 5123") == 7
    assert "ES[3].ptp.syncInterval = 256ms" in ini
    assert "ES[3].ptp.offset = 2ms" in ini
    assert "ES[3].ptp.bag = 1ms" in ini
    assert "ES[3].messageSource" not in ini
    assert sum(es.params["messageCount"] for es in context.wiring.end_systems) == 11
    rows = list(table_rows(project, {p.vl_id: p for p in context.vl_plans}))
    assert all(row[4] == "-" for row in rows if "PTP" in row[1])
    assert any("PTP master, syncInterval 256" in row[6] for row in rows)


def test_collisions_block_generation():
    project = enabled_project()
    project.virtual_links[0].hex_vl_id = "0x1400"
    with pytest.raises(GenerationError, match="ids must be unique"):
        assemble(project)


def test_missing_master_and_topology_changes_reconcile():
    project = enabled_project()
    project.nodes = [n for n in project.nodes if n.id != "es3"]
    project.sync_ptp_links()
    assert project.general_settings.ptp_master_node_id == "es0"
    links = [v for v in project.virtual_links if v.is_ptp]
    assert len(links) == 6
    assert all("es3" not in v.destination_node_ids for v in links)
    project.nodes.append(TopologyNode(id="es10", kind="end_system"))
    project.sync_ptp_links()
    assert next(v.numeric_id for v in project.virtual_links if v.is_ptp and v.source_node_id == "es10") == 0x1402
    restored = Project.model_validate_json(project.model_dump_json())
    assert restored.general_settings.ptp_enabled


@pytest.mark.parametrize("period,offset", [(.005, 0), (.128, .005)])
def test_invalid_protocol_timing_is_reported(period, offset):
    project = enabled_project()
    slave = next(v for v in project.virtual_links if v.is_ptp and v.source_node_id == "es0")
    slave.period_s, slave.offset_s = period, offset
    with pytest.raises(GenerationError, match="PTP"):
        assemble(project)
