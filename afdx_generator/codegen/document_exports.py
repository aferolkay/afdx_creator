"""Portable figures and spreadsheet data for the network report."""
import csv
from io import BytesIO, StringIO

from PIL import Image, ImageDraw, ImageFont

WIDTH = 3840
INK = "#17283b"
HEADERS = ("VL ID", "Label", "Source", "Destinations", "Payload (B)", "BAG (ms)",
           "Source timing (ms)", "Offset (ms)", "ρ (Mbps)", "σ (bits)")


def table_rows(project, plans):
    for vl in project.virtual_links:
        plan = plans[vl.id]
        payload = "-" if vl.is_ptp else str(vl.frame_bytes)
        if vl.has_variable_frame_size:
            payload += f"–{vl.frame_bytes_max}"
        if vl.is_ptp:
            role = "master" if vl.source_node_id == project.general_settings.ptp_master_node_id else "slave"
            timing = f"PTP {role}, syncInterval {vl.effective_period_s*1000:.12g}"
        elif vl.arrival_pattern == "uniform":
            low, high = vl.effective_arrival_bounds()
            timing = f"Uniform gap {low*1000:.12g}–{high*1000:.12g}"
        else:
            timing = f"Periodic {vl.effective_period_s*1000:.12g}"
        yield (plan.route_key, plan.label, plan.source_label, plan.destination_labels,
               payload, f"{vl.bag_s*1000:.12g}", timing,
               "Default (first arrival gap)" if vl.offset_s is None else f"{vl.offset_s*1000:.12g}",
               f"{plan.rho_bps/1e6:.12g}" + ("" if plan.rho_was_auto else "*"),
               f"{plan.sigma_bits:.12g}" + ("" if plan.sigma_was_auto else "*"))


def flat(row):
    return [", ".join(cell) if isinstance(cell, list) else cell for cell in row]


def table_csv(rows):
    out = StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(HEADERS)
    for row in rows:
        # Keep user-supplied names literal when opened by a spreadsheet.
        writer.writerow("'" + s if s.lstrip().startswith(("=", "+", "-", "@")) else s
                        for s in flat(row))
    return out.getvalue().encode("utf-8-sig")


def font(size, bold=False):
    try:
        return ImageFont.truetype("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf", size)
    except OSError:
        return ImageFont.load_default(size=size)


def figure(height, title, subtitle):
    if WIDTH * height > 100_000_000:
        raise ValueError("The figure exceeds 100 megapixels. Reduce its size before exporting.")
    image = Image.new("RGB", (WIDTH, height), "white")
    draw = ImageDraw.Draw(image)
    heading = font(60, True)
    if heading.getlength(title) > WIDTH-144:
        heading = font(max(1, int(60*(WIDTH-144)/heading.getlength(title))), True)
    draw.text((72, 42), title, INK, font=heading)
    draw.text((72, 132), subtitle, "#42617a", font=font(36))
    return image, draw


def png(image):
    out = BytesIO()
    image.save(out, "PNG", dpi=(300, 300))
    return out.getvalue()


def topology_png(name, diagram):
    scale = min((WIDTH-144)/diagram["width"], 4800/diagram["height"])
    height = round(diagram["height"]*scale)
    image, draw = figure(height+248, name + " · Network topology",
                         "Blue rounded boxes represent end systems. Green boxes represent switches. Both planes share this layout.")
    def point(x, y):
        return WIDTH/2 + (x-diagram["width"]/2)*scale, 200+y*scale

    for edge in diagram["edges"]:
        draw.line([point(*edge["start"]), point(*edge["end"])], "#71879e", max(1, round(2.5*scale)))
    w, h = diagram["box_width"]*scale/2, diagram["box_height"]*scale/2
    label = font(max(1, round(16*scale)), True)
    for item in diagram["nodes"]:
        x, y = point(item["x"], item["y"])
        es = item["node"].kind == "end_system"
        draw.rounded_rectangle((x-w, y-h, x+w, y+h), radius=(18 if es else 3)*scale,
                               fill="#e6f2ff" if es else "#e1f5ec",
                               outline="#2879af" if es else "#248061", width=max(1, round(2*scale)))
        for i, line in enumerate(item["lines"]):
            cy = y + (i-(len(item["lines"])-1)/2)*19*scale
            fit = min(1, (2*w-10*scale)/max(1, label.getlength(line)))
            face = label if fit == 1 else font(max(1, int(label.size*fit)), True)
            draw.text((x, cy), line, INK, font=face, anchor="mm")
    return png(image)


def table_png(name, rows):
    widths = (260, 390, 360, 510, 350, 302, 550, 340, 330, 304)
    body, header = font(38), font(36, True)

    def wrap(value, width, face):
        lines = []
        for word in value.split():
            if lines and face.getlength(lines[-1]+" "+word) <= width:
                lines[-1] += " "+word
                continue
            lines.append("")
            for char in word:
                if face.getlength(lines[-1]+char) > width:
                    lines.append("")
                lines[-1] += char
        return lines or [""]

    layout = []
    for i, row in enumerate([HEADERS, *rows]):
        face = header if i == 0 else body
        cells = [wrap(value, width-40, face) for value, width in zip(flat(row), widths)]
        layout.append((cells, max(map(len, cells))*52+38, face))
    image, draw = figure(248+sum(h for _, h, _ in layout), name + " · Virtual links",
                         f"{len(rows)} virtual links in editor order. An asterisk marks a manual policing override.")
    y = 200
    for i, (cells, height, face) in enumerate(layout):
        fill = "#16344e" if not i else ("#f0f5fa" if i % 2 == 0 else "white")
        draw.rectangle((72, y, WIDTH-72, y+height), fill)
        x = 72
        for lines, width in zip(cells, widths):
            for j, line in enumerate(lines):
                draw.text((x+20, y+44+j*52), line, INK if i else "white", font=face, anchor="lm")
            x += width
        y += height
        draw.line((72, y, WIDTH-72, y), "#c6d5e2", 2)
    return png(image)
