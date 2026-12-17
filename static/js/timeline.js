/* Read-only clock scenarios. All chart coordinates and viewport limits are in µs. */
(() => {
  const el = id => document.getElementById("timeline-" + id);
  const dialog = document.getElementById("timeline");
  const chart = el("chart");
  const colors = ["#62b6ff", "#46dfbb", "#ffc86a", "#c1a2ff", "#74d6eb"];
  const fmt = t => Number(t.toPrecision(10)).toString();
  let controls, data, revision = 0, timer, left, span, overlap, plotWidth;
  const margin = 136;

  document.getElementById("btn-timeline").onclick = () => {
    const project = Store.get();
    if (!project) return;
    el("sources").replaceChildren();
    el("mean").checked = false;
    controls = project.nodes.filter(n => n.kind === "end_system").map(node => {
      const clock = node.clock || project.general_settings.end_system_clock;
      const count = project.virtual_links.filter(v => v.source_node_id === node.id).length;
      const box = document.createElement("fieldset");
      box.innerHTML = '<legend><label><input type="checkbox"> <strong></strong></label></legend>' +
        '<label>Lead (µs)<input type="number" step="any" required value="0"></label>' +
        '<label>Drift (ppm)<input type="number" step="any" required></label>';
      const name = node.label || node.id;
      box.querySelector("strong").textContent = name + (count ? " · " + count + " VL" + (count > 1 ? "s" : "") : " · Receive only");
      const [check, lead, drift] = box.querySelectorAll("input");
      check.checked = count > 0;
      check.disabled = !count;
      lead.disabled = drift.disabled = !count;
      drift.defaultValue = clock.drift_ppm;
      lead.setAttribute("aria-label", name + " lead (µs)");
      drift.setAttribute("aria-label", name + " drift (ppm)");
      el("sources").append(box);
      return {id: node.id, check, lead, drift};
    });
    dialog.showModal();
    refresh(true);
  };

  dialog.oninput = event => {
    if (event.target !== el("pan")) refresh(event.target.type === "checkbox");
  };
  el("reset").onclick = () => {
    for (const {lead, drift} of controls) {
      lead.value = 0;
      drift.value = drift.defaultValue;
    }
    refresh(true);
  };
  el("close").onclick = () => dialog.close();
  dialog.onclose = () => { clearTimeout(timer); revision++; };
  dialog.onkeydown = event => event.stopPropagation();

  function refresh(fit) {
    el("copy").disabled = el("download").disabled = true;
    el("export").textContent = "";
    clearTimeout(timer);
    const current = ++revision;
    const selected = controls.filter(c => c.check.checked);
    for (const c of controls) c.lead.disabled = c.drift.disabled = !c.check.checked;
    function clear(message) {
      data = null;
      el("summary").textContent = message;
      el("notes").textContent = el("info").textContent = "";
      chart.hidden = true;
      el("pan").disabled = el("next").disabled = true;
    }
    if (!selected.length) return clear("Select an end system with outgoing virtual links.");
    if (selected.some(c => !c.lead.validity.valid || !c.drift.validity.valid || c.drift.valueAsNumber <= -1e6))
      return clear("Enter a lead and a drift greater than −1,000,000 ppm.");
    const sources = Object.fromEntries(selected.map(c => [c.id, {
      lead_us: c.lead.valueAsNumber, drift_ppm: c.drift.valueAsNumber
    }]));
    el("summary").textContent = "Calculating…";
    timer = setTimeout(async () => {
      try {
        const result = await API.timeline(Store.get(), sources, el("mean").checked);
        if (current !== revision) return;
        if (fit || data?.hyperperiod_us !== result.hyperperiod_us) {
          left = 0;
          span = 2 * result.hyperperiod_us;
        }
        data = result;
        data.rows.forEach((row, i) => { row.clock = sources[selected[i].id]; });
        el("copy").disabled = el("download").disabled = false;
        overlap = -1;
        chart.hidden = false;
        el("summary").textContent = 'H = ' + fmt(data.hyperperiod_us) + ' µs  ·  Window 0–' +
          fmt(2 * data.hyperperiod_us) + ' µs  ·  ' + data.overlaps.length + ' overlap intervals';
        el("notes").textContent = data.notices.join(" · ");
        el("next").disabled = !data.overlaps.length;
        el("info").textContent = "";
        draw();
      } catch (error) {
        if (current === revision) clear(error.message);
      }
    }, 100);
  }

  function view(center, width) {
    if (!data) return;
    const end = 2 * data.hyperperiod_us;
    span = Math.min(end, Math.max(end / 1e9, width));
    left = Math.max(0, Math.min(end - span, center - span / 2));
    draw();
  }
  el("fit").onclick = () => data && view(0, 2 * data.hyperperiod_us);
  el("plus").onclick = () => view(left + span / 2, span / 2);
  el("minus").onclick = () => view(left + span / 2, span * 2);
  el("pan").oninput = () => {
    left = (2 * data.hyperperiod_us - span) * el("pan").valueAsNumber / 10000;
    draw();
  };
  el("next").onclick = () => {
    overlap = (overlap + 1) % data.overlaps.length;
    const [a,b] = data.overlaps[overlap];
    view((a+b)/2, (b-a)*5);
    el("info").textContent = 'Overlap ' + (overlap+1) + ' · ' + fmt(a) + '–' + fmt(b) +
      ' µs · ' + fmt(b-a) + ' µs together';
  };

  function draw() {
    if (!data || !dialog.open) return;
    const room = 2 * data.hyperperiod_us - span;
    el("pan").disabled = !room;
    el("pan").value = room ? 10000 * left / room : 0;
    plotWidth = chart.clientWidth - margin - 30;
    render(chart, chart.clientWidth, window.devicePixelRatio || 1, margin);
  }

  function render(canvas, width, ratio, margin) {
    const exporting = canvas !== chart;
    const plotWidth = width - margin - 30;
    if (plotWidth <= 0) return;
    let bottom = 28;
    for (const row of data.rows) {
      row.lanes = [...new Set(row.packets.map(p => p.vl))].sort((a,b) => parseInt(a,16)-parseInt(b,16));
      row.top = bottom;
      bottom += Math.max(1, row.lanes.length) * 26 + 22;
    }
    const header = exporting ? 68 : 0;
    canvas.width = width * ratio;
    canvas.height = (header + bottom + 48) * ratio;
    if (!exporting) canvas.style.height = (bottom + 48) + 'px';
    const ctx = canvas.getContext("2d");
    ctx.scale(ratio,ratio);
    if (exporting) {
      ctx.fillStyle = '#0d131e';
      ctx.fillRect(0,0,width,canvas.height / ratio);
      ctx.fillStyle = '#eef5ff';
      ctx.font = 'bold 20px system-ui';
      ctx.fillText(Store.get().name + ' · Packet timeline', 12, 28, width-24);
      ctx.font = '14px system-ui';
      ctx.fillStyle = '#bdcadd';
      ctx.fillText('H = ' + fmt(data.hyperperiod_us) + ' µs   ·   View ' + fmt(left) + '–' +
        fmt(left+span) + ' µs   ·   Red bands indicate overlapping source transmissions', 12, 54, width-24);
      ctx.translate(0,header);
    }
    ctx.font = '12px system-ui';
    const x = t => margin + (t-left) * plotWidth / span;
    const ideal = span * 82 / plotWidth;
    const unit = 10 ** Math.floor(Math.log10(ideal));
    const step = [1,2,5,10].find(n => n * unit >= ideal) * unit;
    const first = Math.ceil(left / step);
    ctx.textAlign = 'center';
    for (let i=first; i*step <= left+span; i++) {
      const t = i*step;
      ctx.fillStyle = '#344052';
      ctx.fillRect(x(t), 28, 1, bottom-28);
      ctx.fillStyle = '#bdcadd';
      ctx.fillText(fmt(t), x(t), bottom+18, Math.min(78,2*(width-x(t)-1)));
    }
    ctx.fillText('Time (µs)', margin+plotWidth/2, bottom+38);
    ctx.textAlign = 'left';
    for (const row of data.rows) {
      ctx.fillStyle = '#344052';
      ctx.fillRect(0,row.top,width,1);
      ctx.fillStyle = '#eef5ff';
      ctx.fillText(row.name, 8, row.top+19, 77);
      ctx.fillStyle = '#a6b8ce';
      ctx.fillText(fmt(row.rate/1e6)+' Mbps', 8, row.top+37, 77);
      if (exporting) {
        ctx.fillText('Lead ' + row.clock.lead_us + ' µs', 94, row.top+19, 120);
        ctx.fillText('Drift ' + row.clock.drift_ppm + ' ppm', 94, row.top+37, 120);
      }
      if (!row.lanes.length) ctx.fillText('No packets in 2H', margin+8,row.top+28);
      row.lanes.forEach((id,i) => {
        const y = row.top+10+i*26;
        ctx.fillStyle = '#223043';
        ctx.fillRect(margin,y,plotWidth,20);
        ctx.fillStyle = colors[i%colors.length];
        ctx.fillText(id, margin-46, y+14, 42);
      });
      for (const p of row.packets) {
        if (p.end <= left || p.start >= left+span) continue;
        const lane = row.lanes.indexOf(p.vl);
        const start = x(Math.max(left,p.start)), stop = x(Math.min(left+span,p.end));
        const y = row.top+10+26*lane;
        ctx.fillStyle = colors[lane%colors.length];
        ctx.fillRect(start,y,Math.max(1,stop-start),20);
        if (stop-start > 42) {
          ctx.fillStyle = '#091622';
          ctx.fillText(p.vl,start+4,y+14,stop-start-6);
        }
      }
    }
    for (const [a,b] of data.overlaps) {
      if (b <= left || a >= left+span) continue;
      const start = x(Math.max(left,a)), size = Math.max(1,x(Math.min(left+span,b))-start);
      ctx.fillStyle = '#ff475d66';
      ctx.fillRect(start,28,size,bottom-28);
      ctx.fillStyle = '#ff6677';
      ctx.fillRect(start,23,size,5);
    }
    const h = x(data.hyperperiod_us);
    if (h>=margin && h<=width-30) {
      ctx.fillStyle = '#f5d486';
      ctx.fillRect(h,20,1,bottom-20);
      ctx.fillText('H',h-4,15);
    }
  }
  async function exportImage(copy) {
    const status = el("export");
    const current = revision;
    try {
      const image = document.createElement("canvas");
      render(image, 1280, 3, 264);
      const png = new Promise((resolve, reject) => {
        image.toBlob(blob => blob ? resolve(blob) : reject(new Error("PNG encoding failed")), "image/png");
      });
      if (copy) {
        // Initiate the clipboard write during the click, before encoding finishes.
        await navigator.clipboard.write([new ClipboardItem({"image/png": png})]);
      } else {
        const link = document.createElement("a");
        link.download = Store.get().id + "-packet-timeline.png";
        link.href = URL.createObjectURL(await png);
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 30000);
      }
      if (current === revision) status.textContent = (copy ? "Copied" : "Download started") +
        " · " + image.width + " × " + image.height + " px";
    } catch {
      if (current === revision) status.textContent = copy
        ? "Clipboard unavailable. Use Download PNG instead."
        : "Could not export the image. Try selecting fewer senders.";
    }
  }
  el("copy").onclick = () => exportImage(true);
  el("download").onclick = () => exportImage(false);

  chart.onpointermove = e => {
    const t = left + (e.offsetX-margin)*span/plotWidth;
    const hits = [];
    for (const row of data.rows) {
      for (const p of row.packets) {
        if (p.start > t) break;
        if (p.end > t) hits.push(row.name+' '+p.vl+' '+p.label+' · '+fmt(p.start)+'–'+fmt(p.end)+
          ' µs · '+p.bits+' bits · '+fmt(p.end-p.start)+' µs');
      }
    }
    el("info").textContent = t < left || t > left+span ? "" : [fmt(t)+' µs', ...hits].join('  |  ');
  };
  chart.onclick = e => {
    const f = (e.offsetX-margin)/plotWidth;
    if (f>=0 && f<=1) view(left+f*span, span/4);
  };
  new ResizeObserver(draw).observe(chart.parentElement);
})();
