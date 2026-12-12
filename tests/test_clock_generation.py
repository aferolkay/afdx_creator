"""Clock configuration, current library compatibility and portable generation."""

import pytest

from afdx_generator.codegen.context import assemble
from afdx_generator.codegen.render import render_all
from afdx_generator.models.clock import ClockSettings
from afdx_generator.models.project import Project
from afdx_generator.models.settings import EnvironmentConfig
from afdx_generator.storage.paths import generation_directory, REPO_ROOT
from afdx_generator.validation.command_builder import build_invocation
from fixtures.simplenetwork_project import build_simplenetwork_project


def test_old_projects_load_with_nominal_clocks():
    project = Project(id="old", name="old")
    restored = Project.model_validate_json(project.model_dump_json())
    assert restored.general_settings.end_system_clock == ClockSettings()
    assert restored.general_settings.switch_clock.drift_ppm == 0
    assert restored.general_settings.end_system_clock.tick_length_s == 10e-9
    assert restored.general_settings.switch_clock.recording_interval_s == 0


def test_clock_grid_accepts_browser_unit_conversion_noise():
    ClockSettings(initial_time_s=0.0001 / 1000, tick_length_s=1e-9)


@pytest.mark.parametrize("values", [
    {"tick_length_s": 0}, {"tick_length_s": float("nan")},
    {"drift_ppm": float("inf")}, {"drift_ppm": -1_000_000},
    {"recording_interval_s": -1}, {"initial_time_s": 1e-9},
    {"oscillator": "random", "lower_limit_ppm": 20, "upper_limit_ppm": 10},
    {"oscillator": "random", "drift_ppm": 300},
    {"oscillator": "random", "change_interval_s": 0},
])
def test_invalid_clocks_are_rejected(values):
    with pytest.raises(ValueError):
        ClockSettings(**values)


def test_current_types_statistics_and_portable_routes_are_generated(tmp_path):
    result = render_all(assemble(build_simplenetwork_project()), tmp_path)
    ned, ini = result.ned_file.read_text(), result.ini_file.read_text()
    for typename in ("afdx.end_system.EndSystem", "afdx.switching.Switch", "afdx.topology.Cable"):
        assert typename in ned
    assert ned.count("statistics: afdx.statistics.NetworkStatistics;") == 1
    assert 'configTableName = absFilePath("S1.txt")' in ini
    assert "simtime-resolution = fs" in ini
    assert "**.vector-recording = true" in ini
    # General is usable without -c, while validation can use the named alias.
    assert ini.index("network = simpleNetwork") < ini.index("[Config simpleNetwork]")


def test_per_device_overrides_and_switch_pair_mirroring(tmp_path):
    project = build_simplenetwork_project()
    project.general_settings.end_system_clock = ClockSettings(drift_ppm=100)
    project.general_settings.switch_clock = ClockSettings(drift_ppm=-100)
    es = next(n for n in project.nodes if n.kind == "end_system")
    sw = next(n for n in project.nodes if n.kind == "switch")
    es.clock = ClockSettings(drift_ppm=75, initial_time_s=1e-3, recording_interval_s=1e-3)
    sw.clock = ClockSettings(oscillator="random", drift_ppm=50,
                             lower_limit_ppm=-80, upper_limit_ppm=90)
    context = assemble(project)
    result = render_all(context, tmp_path)
    ini = result.ini_file.read_text()
    e = context.wiring.end_system_index[es.id]
    assert f"ES[{e}].clock.oscillator.driftRate = 75ppm" in ini
    assert f"ES[{e}].clock.initialClockTime = 1ms" in ini
    index = context.wiring.switch_index[sw.id]
    def clock_lines(plane):
        prefix = f"simpleNetwork.Switch{plane}[{index}].clock."
        return [line.removeprefix(prefix) for line in ini.splitlines() if line.startswith(prefix)]
    assert clock_lines("A") == clock_lines("B")
    assert 'oscillator.typename = "RandomDriftOscillator"' in clock_lines("A")
    assert 'oscillator.initialDriftRate = 50ppm' in clock_lines("A")
    assert 'oscillator.driftRateChange = uniform(-10ppm, 10ppm)' in clock_lines("A")
    restored = Project.model_validate_json(project.model_dump_json())
    assert restored.node_by_id(sw.id).clock == sw.clock


def test_selected_output_directory(tmp_path, monkeypatch):
    project = build_simplenetwork_project()
    monkeypatch.setenv("AFDX_GENERATOR_OUTPUT_DIR", str(tmp_path))
    assert generation_directory(project) == tmp_path / project.output_dir_name
    project.general_settings.output_directory = str(tmp_path / 'chosen folder')
    assert generation_directory(project) == tmp_path / 'chosen folder'
    project.general_settings.output_directory = 'output/chosen'
    assert generation_directory(project) == REPO_ROOT / 'output/chosen'


def test_connection_parameters_reach_both_planes(tmp_path):
    project = build_simplenetwork_project()
    project.edges[0].length_m = 23.0
    project.edges[0].datarate_bps = 10e6
    ned = render_all(assemble(project), tmp_path).ned_file.read_text()
    assert ned.count("length = 23.0m; datarate = 10Mbps;") == 2


def test_retired_header_override_uses_global_header(tmp_path):
    data = build_simplenetwork_project().model_dump()
    data["virtual_links"][0]["frame_header_length_override"] = 55
    project = Project.model_validate(data)
    assert "frame_header_length_override" not in project.virtual_links[0].model_dump()
    context = assemble(project)
    ini = render_all(context, tmp_path).ini_file.read_text()
    assert "frameHeaderLength = 47" in ini
    assert context.vl_plans[0].lmax_bits == 10000


def test_validation_includes_inet_ned_path(tmp_path):
    executable = tmp_path / "simulator"
    executable.write_text("#!/bin/sh\nexit 0\n")
    executable.chmod(0o755)
    (tmp_path / "test.ini").touch()
    config = EnvironmentConfig(binary_path=str(executable), inet_src_dir="/example/inet/src")
    invocation = build_invocation(config, tmp_path, "test.ini", "test", .1)
    assert "/example/inet/src" in invocation.argv[invocation.argv.index("-n")+1].split(":")
