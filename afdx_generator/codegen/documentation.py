"""A portable, offline network document using the same resolved plans as generation."""

from __future__ import annotations

from base64 import b64encode
from collections import deque
import math
from pathlib import Path
import textwrap

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from .context import RenderContext
from .render import format_time
from .document_exports import HEADERS, table_rows, table_csv, table_png, topology_png


def _diagram(context: RenderContext) -> dict:
    nodes = context.project.nodes
    labels = {n.id: textwrap.wrap(n.label or n.id, width=26) for n in nodes}
    box_width = max(72, max((len(line) for lines in labels.values() for line in lines), default=1) * 10 + 28)
    box_height = max(44, max((len(lines) for lines in labels.values()), default=1) * 19 + 24)
    positions = {n.id: (n.x, n.y) for n in nodes}
    # Imported projects often have no canvas layout. Give them a deterministic BFS layout.
    if (not all(math.isfinite(v) for xy in positions.values() for v in xy)
            or len(set(positions.values())) != len(nodes)):
        levels = {nodes[0].id: 0}
        queue = deque([nodes[0].id])
        while queue:
            current = queue.popleft()
            for neighbour, _ in sorted(context.graph.neighbours(current), key=lambda item: item[0]):
                if neighbour not in levels:
                    levels[neighbour] = levels[current] + 1
                    queue.append(neighbour)
        rows: dict[int, list[str]] = {}
        for node in nodes:
            rows.setdefault(levels[node.id], []).append(node.id)
        positions = {
            node_id: (level * (box_width + 100), (i - (len(ids) - 1) / 2) * (box_height + 55))
            for level, ids in rows.items() for i, node_id in enumerate(ids)
        }

    # Preserve the drawn layout, expanding it uniformly enough to keep labels apart.
    scale = 1.0
    for i, node in enumerate(nodes):
        x, y = positions[node.id]
        for other in nodes[i + 1:]:
            ox, oy = positions[other.id]
            dx, dy = abs(x - ox), abs(y - oy)
            scale = max(scale, min((box_width + 35) / dx if dx else math.inf,
                                   (box_height + 35) / dy if dy else math.inf))
    min_x = min(x for x, _ in positions.values())
    min_y = min(y for _, y in positions.values())
    points = {key: ((x - min_x) * scale + box_width / 2 + 30,
                    (y - min_y) * scale + box_height / 2 + 30)
              for key, (x, y) in positions.items()}
    return {
        "width": max(x for x, _ in points.values()) + box_width / 2 + 30,
        "height": max(y for _, y in points.values()) + box_height / 2 + 30,
        "box_width": box_width, "box_height": box_height,
        "nodes": [{"node": n, "x": points[n.id][0], "y": points[n.id][1],
                   "lines": labels[n.id]} for n in nodes],
        "edges": [{"edge": e, "start": points[e.node_a_id], "end": points[e.node_b_id]}
                  for e in context.project.edges],
    }


def render_documentation(context: RenderContext) -> dict[str, bytes]:
    env = Environment(
        loader=FileSystemLoader(Path(__file__).parent / "templates"),
        autoescape=True, undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True,
    )
    project = context.project
    plans = {plan.vl_id: plan for plan in context.vl_plans}

    def node_name(node_id: str) -> str:
        node = context.graph.node(node_id)
        return node.label or node.id

    def setting_value(key, value):
        if key.endswith("_s"):
            return format_time(value)
        if key.endswith("_bps"):
            return f"{value / 1e6:g} Mbps"
        if isinstance(value, bool):
            return "Yes" if value else "No"
        if isinstance(value, float):
            return f"{value:.12g}"
        return str(value) if value != "" else "Default"

    settings = project.general_settings.model_dump(exclude={"end_system_clock", "switch_clock"})
    clocks = [("End-system default", project.general_settings.end_system_clock),
              ("Switch default (A and B)", project.general_settings.switch_clock)]
    clocks += [(f"{node_name(n.id)} ({n.id}) override", n.clock) for n in project.nodes if n.clock]
    diagram = _diagram(context)
    rows = list(table_rows(project, plans))
    stem = project.ned_network_name
    files = {
        f"{stem}_topology.png": topology_png(project.name, diagram),
        f"{stem}_virtual_links.png": table_png(project.name, rows),
        f"{stem}_virtual_links.csv": table_csv(rows),
    }
    downloads = {}
    for filename, content in files.items():
        mime = "image/png" if filename.endswith(".png") else "text/csv"
        downloads[filename] = f"data:{mime};base64," + b64encode(content).decode("ascii")
    html = env.get_template("documentation.html.j2").render(
        project=project, context=context, diagram=diagram, plans=plans,
        downloads=downloads, stem=stem, headers=HEADERS, rows=rows,
        node_name=node_name, fmt_time=format_time, setting_value=setting_value,
        settings=settings, clocks=clocks,
    )
    files[f"{stem}_documentation.html"] = html.encode("utf-8")
    return files
