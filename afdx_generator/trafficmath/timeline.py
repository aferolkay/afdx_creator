"""Nominal source releases and their wire occupancy, before queuing or regulation."""

from collections import Counter, defaultdict
from fractions import Fraction
from math import lcm

from pydantic import BaseModel, Field, FiniteFloat

from ..models.project import Project
from .rho_sigma import wire_frame_bits

FS = 10**15
MAX_PACKETS = 50000


class Scenario(BaseModel):
    lead_us: FiniteFloat = 0
    drift_ppm: FiniteFloat | None = Field(default=None, gt=-1_000_000)


def _overlaps(rows, end):
    """Sweep half-open intervals, counting distinct sources even with concurrent VLs."""
    changes = defaultdict(Counter)
    for index, row in enumerate(rows):
        for packet in row["packets"]:
            changes[max(0, packet["start"])][index] += 1
            changes[min(end, packet["end"])][index] -= 1
    active = Counter()
    spans = []
    for time in sorted(changes):
        before = len(active)
        for index, delta in changes[time].items():
            active[index] += delta
            if not active[index]:
                del active[index]
        if before < 2 <= len(active):
            spans.append([time])
        elif before >= 2 > len(active):
            spans[-1].append(time)
    return spans


def timeline(project: Project, sources: dict[str, Scenario], mean_gaps: bool = False):
    settings = project.general_settings
    period_fs = {}
    notices = []
    hyperperiod = 1
    for vl in project.virtual_links:
        if vl.is_ptp:
            notices.append(f"{vl.hex_vl_id} excluded (PTP protocol traffic)")
            continue
        if vl.source_node_id not in sources:
            continue
        if vl.arrival_pattern == "uniform":
            if not mean_gaps:
                notices.append(f"{vl.hex_vl_id} excluded (sporadic)")
                continue
            notices.append(f"{vl.hex_vl_id} uses a fixed mean gap")
        period = round(vl.mean_interarrival_s * FS)
        if period <= 0:
            raise ValueError("Periods must be at least one femtosecond.")
        period_fs[vl.id] = period
        hyperperiod = lcm(hyperperiod, period)
        if hyperperiod > min(period_fs.values()) * MAX_PACKETS:
            raise ValueError("The mutual hyperperiod is too large. Select fewer sources or check periods.")
    if not period_fs:
        raise ValueError("No periodic traffic selected. Include mean gaps to preview sporadic traffic.")

    horizon = 2 * hyperperiod
    rows = []
    remaining = MAX_PACKETS
    for node_id, scenario in sources.items():
        node = project.node_by_id(node_id)
        if not node or node.kind != "end_system":
            raise ValueError("Select existing end systems.")
        name = node.label or node.id
        links = [edge for edge in project.edges if node_id in edge.endpoints()]
        if len(links) != 1:
            raise ValueError(f"{name} needs exactly one physical link.")
        rate = links[0].datarate_bps or settings.channel_datarate_bps
        clock = node.clock or settings.end_system_clock
        ppm = clock.drift_ppm if scenario.drift_ppm is None else scenario.drift_ppm
        speed = 1 + Fraction(str(ppm)) / 10**6
        if clock.oscillator == "random":
            notices.append(f"{name} uses constant drift for this preview")
        packets = []
        for vl in project.virtual_links:
            if vl.source_node_id != node_id or vl.id not in period_fs:
                continue
            period = period_fs[vl.id]
            offset = period if vl.offset_s is None else round(vl.offset_s * FS)
            # Source_ext starts immediately if the configured clock has passed startTime.
            # Apply the exploratory phase shift afterwards so zero-offset streams move too.
            first = max(0, offset - round(clock.initial_time_s * FS)) - round(scenario.lead_us * 1e9)
            bits = wire_frame_bits(vl.max_frame_bytes, settings.frame_header_length_bytes,
                                   settings.phy_overhead_bits)
            duration = Fraction(bits * FS) / Fraction(str(rate))
            # Skip packets entirely before the window, retaining partially visible frames.
            index = max(0, (-duration * speed - first) // period + 1)
            while (start := (first + index * period) / speed) < horizon:
                if remaining == 0:
                    raise ValueError("More than 50,000 packets. Select fewer sources or check periods and drift.")
                remaining -= 1
                packets.append(dict(start=start, end=start + duration, vl=vl.hex_vl_id,
                                    label=vl.label, bits=bits))
                index += 1
        packets.sort(key=lambda p: p["start"])
        rows.append(dict(name=name, rate=rate, packets=packets))
    spans = _overlaps(rows, horizon)
    for row in rows:
        for packet in row["packets"]:
            for key in ("start", "end"):
                packet[key] = float(packet[key] / 10**9)
    return dict(hyperperiod_us=hyperperiod / 10**9, rows=rows, notices=notices,
                overlaps=[[float(t / 10**9) for t in span] for span in spans])
