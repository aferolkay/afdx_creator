/* Device clocks: role defaults and optional complete overrides per logical node. */
window.ClockPanel = (function () {
  let selectedNodeId = "";
  const FIELDS = [
    { key: "drift_ppm", label: "Drift / initial drift (ppm)", scale: 1,
      note: "Positive runs faster; negative runs slower." },
    { key: "initial_time_s", label: "Initial local time (ms)", scale: 1e3, min: 0,
      note: "Must be a multiple of the tick length. Sources with an earlier release time start immediately." },
    { key: "tick_length_s", label: "Nominal tick length (ns)", scale: 1e9, min: 0.001 },
    { key: "recording_interval_s", label: "Clock recording interval (ms)", scale: 1e3, min: 0,
      note: "0 disables periodic samples. This controls logging, not clock ticks." },
    { key: "change_interval_s", label: "Drift update interval (ms)", scale: 1e3, min: 1e-9, random: true },
    { key: "drift_change_ppm", label: "Random drift step +/- (ppm)", scale: 1, min: 0, random: true,
      note: "Each update adds a uniform random step within this range." },
    { key: "lower_limit_ppm", label: "Minimum drift (ppm)", scale: 1, random: true },
    { key: "upper_limit_ppm", label: "Maximum drift (ppm)", scale: 1, random: true },
  ];

  function defaultClock() {
    return { ...Store.getConstants().default_clock };
  }

  function clockForm(clock) {
    return `<div class="field"><label>Oscillator</label>
      <select data-clock-key="oscillator" aria-label="Oscillator">
        <option value="constant" ${clock.oscillator === "constant" ? "selected" : ""}>Constant drift</option>
        <option value="random" ${clock.oscillator === "random" ? "selected" : ""}>Random drift (bounded walk)</option>
      </select></div>` + FIELDS.filter(f => !f.random || clock.oscillator === "random").map(f => `
      <div class="field"><label>${f.label}${f.note ? `<span class="sub">${f.note}</span>` : ""}</label>
        <input type="number" data-clock-key="${f.key}" aria-label="${f.label}" value="${clock[f.key] * f.scale}"
          step="any" ${f.min !== undefined ? `min="${f.min}"` : ""} required>
      </div>`).join("");
  }

  function bindForm(container, clock, refresh) {
    container.querySelectorAll("[data-clock-key]").forEach(input => {
      input.onchange = () => {
        const key = input.dataset.clockKey;
        if (key === "oscillator") clock[key] = input.value;
        else {
          if (!input.reportValidity()) return;
          const value = Number(input.value);
          if (!Number.isFinite(value)) return;
          clock[key] = value / FIELDS.find(f => f.key === key).scale;
        }
        Store.touch();
        if (key === "oscillator") refresh();
      };
    });
  }

  function render(container) {
    const project = Store.get();
    const settings = project.general_settings;
    // Server responses include these defaults, including for older project files.
    settings.end_system_clock ||= defaultClock();
    settings.switch_clock ||= defaultClock();
    container.innerHTML = `<div class="form-section">
      <h3>Free-running clocks</h3>
      <p class="section-note">Each end system and physical switch has its own local clock.
        Switch B copies its corresponding A switch's configuration. Random clocks draw their
        own drift steps, so matching settings do not synchronize them.</p>
      <details open><summary>End-system defaults</summary><div data-clock-role="end_system_clock"></div></details>
      <details open><summary>Switch defaults (A and B)</summary><div data-clock-role="switch_clock"></div></details>
      <h3>Device overrides</h3>
      <p class="section-note">Devices inherit their role defaults unless an override is enabled.</p>
      <select id="clock-device" aria-label="Clock device">${project.nodes.map((node, index) => `
        <option value="${index}">${Store.escapeHtml(node.label || node.id)}
        (${node.kind === "switch" ? "switch A + B" : "end system"})</option>`).join("")}</select>
      <div id="clock-device-form"></div>
    </div>`;
    for (const key of ["end_system_clock", "switch_clock"]) {
      const form = container.querySelector(`[data-clock-role="${key}"]`);
      const refresh = () => {
        form.innerHTML = clockForm(settings[key]);
        bindForm(form, settings[key], refresh);
      };
      refresh();
    }
    const select = container.querySelector("#clock-device");
    const current = project.nodes.findIndex(n => n.id === selectedNodeId);
    if (current >= 0) select.value = String(current);
    function renderDevice() {
      const form = container.querySelector("#clock-device-form");
      const node = project.nodes[Number(select.value)];
      if (!node) { form.innerHTML = '<p class="hint">Add devices in the topology first.</p>'; return; }
      selectedNodeId = node.id;
      form.innerHTML = `<div class="field"><label>Override defaults</label>
        <input type="checkbox" id="clock-override" ${node.clock ? "checked" : ""}></div>
        <div id="clock-override-fields">${node.clock ? clockForm(node.clock) : ""}</div>`;
      form.querySelector("#clock-override").onchange = event => {
        const role = node.kind === "end_system" ? "end_system_clock" : "switch_clock";
        node.clock = event.target.checked ? { ...settings[role] } : null;
        Store.touch();
        renderDevice();
      };
      if (node.clock) bindForm(form.querySelector("#clock-override-fields"), node.clock, renderDevice);
    }
    select.onchange = renderDevice;
    renderDevice();
  }

  return { render };
})();
