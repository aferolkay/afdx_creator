// Exercise the real Store and table callbacks without requiring a browser dependency.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const elements = new Map();
let options, callbacks = {}, rows;
const alerts = [];
const context = vm.createContext({
  window: {addEventListener() {}},
  API: {saveProject: async () => ({}), getProblems: async () => ({problems: []})}, console, structuredClone, setTimeout: () => 1, clearTimeout() {},
  alert: message => alerts.push(message),
  document: {
    addEventListener() {},
    getElementById(id) {
      if (!elements.has(id)) elements.set(id, {style: {}, classList: {toggle() {}, add() {}, remove() {}}, querySelector() { return null; }});
      return elements.get(id);
    },
  },
  Tabulator: class {
    constructor(selector, opts) { options = opts; }
    on(name, callback) { callbacks[name] = callback; }
    setData(data) { rows = data; return Promise.resolve(); }
    redraw() {}
    getSelectedData() { return rows; }
  },
});
function script(name) {
  vm.runInContext(fs.readFileSync(path.join(__dirname, '../static/js', name), 'utf8'), context);
}
script('state.js');
context.Store = context.window.Store;
script('vl_table.js');
context.window.VLTable.init();
context.Store.set({general_settings: {}, nodes: [
  {id: 'es2', kind: 'end_system', label: 'E2'},
  {id: 'es1', kind: 'end_system', label: 'E1'},
], virtual_links: []});
context.window.VLTable.refresh();
assert.equal(rows.length, 0);
elements.get('ptp-enabled').onchange({target: {checked: true}});
assert.equal(rows.length, 2);
assert.equal(rows[0].hex_vl_id, '0x1400');
assert.equal(rows[0].ptp_master, true);
const column = field => options.columns.find(c => c.field === field);
const cell = (row, field, value = row[field]) => ({
  getRow: () => ({getData: () => row, update(data) { Object.assign(row, data); }}),
  getValue: () => value, getField: () => field,
});
for (const field of ['hex_vl_id', 'label', 'bytes_text', 'source_node_id', 'bag_ms',
                      'arrival_pattern', 'rho_bps', 'sigma_bits']) {
  assert.equal(column(field).editable(cell(rows[0], field)), false, field);
}
assert.equal(column('bytes_text').formatter(cell(rows[0], 'bytes_text')), '-');
assert.equal(column('arrival_pattern').formatter(cell(rows[0], 'arrival_pattern')), 'syncInterval');
column('ptp_master').cellClick({}, cell(rows[1], 'ptp_master'));
assert.equal(context.Store.get().general_settings.ptp_master_node_id, 'es2');
assert.equal(rows[0].destination_node_ids.join(), 'es2');
rows[1].gap_text = '256';
rows[1].offset_us = 250;
callbacks.cellEdited(cell(rows[1], 'offset_us'));
let link = context.Store.get().virtual_links[1];
assert.equal(link.period_s, .256);
assert.equal(link.offset_s, .00025);
rows[1].gap_text = '0';
callbacks.cellEdited(cell(rows[1], 'gap_text'));
assert.equal(alerts.length, 1);
assert.equal(context.Store.get().virtual_links[1].period_s, .256);
context.Store.get().nodes.push({id: 'es0', kind: 'end_system'});
context.Store.touch();
assert.equal(rows.length, 3);
assert.equal(rows[2].hex_vl_id, '0x1402');
assert.equal(rows[2].ptp_master, true);
context.Store.undo();
assert.equal(rows.length, 2);
elements.get('ptp-enabled').onchange({target: {checked: false}});
assert.equal(rows.length, 0);
assert.equal(context.Store.get().virtual_links.length, 0);
console.log('PTP UI interactions passed');
