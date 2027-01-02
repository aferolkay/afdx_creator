# afdx_generator

Draw an AFDX network, fill in a table of virtual links, get working OMNeT++ files — then run the
real simulator against them to check the result actually behaves.

Built because constructing these networks by hand is mechanical but unforgiving: the routing tables
must list every link that passes through a switch (a missing entry aborts the run), port numbers
must agree between the `.ned` wiring and the routing tables (a mismatch silently misdelivers
frames), and the token-bucket policing parameters have a non-obvious correct value.

![the editor](docs/screenshot.png)

> **New here, or not a Python/JavaScript person?** Read
> **[docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md)** — it explains the whole program in plain terms,
> follows your data from a mouse drag to a generated `.ned`, and has a "I want to change X, where do
> I look?" table.

## Running it

```sh
cd afdx_generator
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m afdx_generator.main
```

Opens at <http://127.0.0.1:8000/>. Everything runs locally; nothing is fetched from the internet.

## Using it

1. **Topology** — add end systems and switches, drag from a node's handle to draw a link. You draw
   *one* network; the redundant A/B planes AFDX requires are generated automatically.
2. **Virtual links** — one row per traffic stream: payload size, source, destination(s), BAG,
   offset. `rho`/`sigma` fill in automatically; type over either to override.
   Several destinations on one link means multicast.
3. **Settings** — network-wide defaults. Two carry warnings; read them.
4. **Environment** — paths to your compiled simulator and the AFDX libraries. Needed only for
   validation. Stored outside the project file, so projects stay portable between machines.
5. **Generate** writes the files. **Generate & Validate** also runs the simulator and reports what
   it found.
6. **Create documentation** saves current edits and opens a single, self-contained HTML document.
   The topology diagram and complete virtual-links table come first. Resolved routes, policing,
   cable properties, technological delays, and oscillator/clock settings are in the appendix.
   Zoom the topology for inspection; use **Print / Save as PDF** for a landscape printout.
   **Output** also provides open/download links if the browser blocks the new tab.

**Create documentation** creates a `docs/` folder inside the network output directory.
It saves `<network>_documentation.html`, `<network>_topology.png`,
`<network>_virtual_links.png` and `<network>_virtual_links.csv` there.
Both figures are 3840 pixels wide. The standalone HTML embeds these downloads so they
remain available offline. Install updated requirements for Pillow, the local PNG renderer.
Creating it needs no simulator environment and does not generate or run simulation files.
The same topology and route validation used for generation applies. Recreating documentation
replaces all four files with a snapshot of the current project.

Generated networks land in `output/<network name>/`: a `.ned`, a `.ini`, and one routing table per
switch. Set **Settings > Generated files > Output directory** to choose an exact destination.
Absolute paths are accepted; relative paths start at the creator tool's directory. The path is
on the machine running the tool, not a browser download destination. Generation replaces the
generated files with the same names there. The generated NED remains in the default package;
placing it under an existing NED package still requires updating its package declaration and
the INI's network name.

## Packet timeline

Open **Topology → Packet timeline** and select one or more senders. Each sender has a row
with separate lanes for its virtual links. The shared time axis covers two nominal
hyperperiods. H is the least common multiple of the source periods, using BAG where the
period is blank. The first release uses the VL offset or one period if blank.

**Lead (µs)** advances releases for positive values and delays them for negative values.
It shifts the schedule after the configured initial clock time has been applied.
**Drift (ppm)** sets the preview clock speed. Positive values shorten the gaps.
Reset clocks restores the project defaults and device overrides. The preview never saves edits.

Try **ThreeEndsystems** with E0 and E1 selected. Set E1 lead to 200 µs and click
**Next overlap** to inspect each red interval. Click the chart to zoom, pan with the
slider, and use **Fit 2H** to return to the full schedule.

**Copy image** and **Download PNG** export the visible time range at 3840 pixels wide,
including the clock settings for each sender. Use **Fit 2H** before exporting for the
full schedule. Download works even when the browser disallows clipboard access.

Each bar lasts `((maximum payload bytes + header bytes) × 8 + physical overhead bits) / link rate`
seconds. The preview uses constant drift, ignores clock tick rounding and excludes sporadic
links unless you opt into fixed mean gaps. Red bands indicate concurrent source windows.
Actual contention also depends on scheduling, regulation, routing and queueing.
The preview supports up to 50,000 packets.

## Statistics and device clocks

Every generated network includes one top-level `statistics: NetworkStatistics` collector.
Scalar and vector recording are enabled, so the existing AFDX statistics report can analyze the
simulation's result directory. The generated INI uses femtosecond simulation resolution for
clock drift calculations. Run it with either `-c <network name>` or the default `General` config.

**Settings > Free-running clocks** provides separate end-system and switch defaults:

- Constant drift, or a bounded random walk with an update interval, random step and drift limits.
- Drift in ppm (positive runs faster), initial local time, and nominal tick length.
- Clock recording interval in ms: zero disables periodic clock samples. This logging interval
  does not set the oscillator tick length. Samples appear as the device clock's `timeChanged`
  vector, separate from the network statistics collector.

The defaults preserve nominal clocks: zero drift, zero initial time, 10 ns ticks and periodic
clock recording disabled. Select a device under **Device overrides** to replace its role default.
For a logical switch, one override configures both corresponding A and B switches. They keep
separate clocks; random drift samples are independent, even with matching settings. Initial time
must be a multiple of the tick length. A source whose absolute release time has already passed
starts immediately, as specified by the AFDX source module.

The **Environment** panel is only needed by **Generate & Validate**, which launches the compiled
simulation. Supply the AFDX source, queueing library and **INET src (NED files)** directories so
OMNeT++ can find the module and clock types. Generating files alone needs no simulator environment.
Routing tables use `absFilePath(...)` relative to their INI, so changing the simulation's working
directory does not break their lookup.

Frame header size is configured once for the whole network. The unused per-VL header override
has been removed; older JSON files containing it still load, and the global header size is used
consistently in traffic calculations and the generated INI. Stored per-link lengths and rate
overrides are emitted on both redundant planes; a missing rate inherits the global link rate.

## What it works out for you

| Inferred | From |
|---|---|
| Switch port counts | how many links touch that switch |
| Per-end-system stream counts | how many virtual links it sources |
| Port numbers | a single canonical link ordering, shared by the `.ned` and the routing tables |
| Routing tables | each link's resolved path, including switches it only passes through |
| `rho` / `sigma` | payload size, BAG, and the sigma margin |
| Redundant B plane | mirrored from the topology you drew |

Routing defaults to the shortest path but is **overridable per link** — fewest hops is not always
lowest latency once several links share a congested port, and the tool should not overrule that
judgement.

## Two numbers worth understanding

**`sigma` margin (default 4.0).** The textbook AFDX burst allowance is exactly one maximum frame
(`sigma = Lmax`). That does not work: measured on a real 5-switch network it dropped roughly 90% of
frames from the second hop onward. Policing happens at *every* hop, and traffic from other links
sharing a port perturbs a link's spacing along the way, so a one-frame allowance underruns. 4.0 was
the smallest margin that ran clean there — it is a property of that topology, not a universal
constant. If validation reports dropped frames, raise it.

**Technological latencies (default 50 µs).** The defaults are conventional placeholders, *not*
derived from any published model, and simulated latency is sensitive to them — so set them to
whatever your reference assumes before quoting absolute figures. For the realistic-avionics
literature that means 40 µs per end system and 140 µs per switch; with those, this tool's output
lands inside the published bounds (see below).

## When the AFDX library changes

It is unversioned and can change underneath you. Everything borrowed from it — type names, gate
names, parameter names, the routing-table format — lives in `afdx_generator/libraryprofile/`.

Read `libraryprofile/README.md` first: that file isolates **renames**, not **restructures**.
Renaming `ethPortA` is a one-line edit there; adding a third redundancy plane means editing the
templates in `codegen/templates/`. The README spells out which is which.

## Layout

```
afdx_generator/
  models/          the saved document: topology, virtual links, settings
  domain/          graph adjacency, validation, NED-safe naming
  routing/         path resolution and port numbering
  trafficmath/     rho/sigma sizing
  libraryprofile/  >>> every AFDX-library-specific name lives here <<<
  codegen/         A/B mirroring, context assembly, Jinja templates
  validation/      build the command, run it, interpret the output
  api/             REST endpoints
static/            frontend; vendored libraries, no build step
tests/             72 tests, no OMNeT++ required
```

The pipeline is a chain of pure functions — validate → resolve routes → number ports → size traffic
→ assemble → render — with filesystem access only in the final step. Nothing before
`codegen/context.py` knows any AFDX-specific name.

## Tests

```sh
.venv/bin/python -m pytest
```

Runs without OMNeT++ installed: the simulator is stubbed with a fake binary, and code generation is
checked against a golden fixture — a hand-built 7-end-system / 5-switch / 11-virtual-link network
that was verified against the real simulator. If the generator reproduces its routing tables and
traffic parameters, the pipeline is correct.

Verified end to end against the real toolchain: the reference network was rebuilt through the API,
generated, and run — zero dropped frames, zero errors. A deliberately bad configuration
(`sigma` margin 1.0) was also run, and validation correctly caught it.

## Does it produce a faithful model?

The `realisticNetwork` project reproduces a published 30-link avionics message set. Using that
source's own constants, **28 of its 30 links land inside the published worst-case delay bounds**
(0.69–1.02× of them); the two that don't are sporadic links the published analysis explicitly does
not cover. See [docs/validation_vs_published.md](docs/validation_vs_published.md).

## Known limits

- Both redundancy planes are mirrors of one topology; an intentionally asymmetric A/B network
  cannot be expressed.
- Explicit route overrides apply to single-destination links only — with several destinations
  there is no unambiguous way to read a flat edge list.
- Projects are JSON files with no locking; two browser tabs editing one project will overwrite
  each other.
- `phy_overhead_bits` (160) is hard-coded in the AFDX library's C++ with no way to read it at
  generation time. If that constant ever changes, nothing here will notice.

### Optional PTP synchronization

Enable **PTP sync** above the virtual-link table. The creator adds one reserved link per end
system, with ID `0x1400 + ES index` (the index in the generated `ES[]` vector). Tick **Master**
beside a PTP link to select the single master. Its link multicasts Sync/DelayResp to every slave;
each slave's link returns DelayReq to the master. IDs, endpoints, 1 ms BAG, and protocol policing
values are automatic. Bytes display as `-`; PTP frames come from the protocol module, so these
links do not create application sources.

Edit **Gap / syncInterval (ms)** to set `ptp.syncInterval` (default 128 ms; must exceed the
protocol's 5 ms response timeout). The master's interval controls sync rounds. **Offset (us)**
defaults to zero: the master waits that long before its first Sync, and slaves wait that long
after receiving Sync before queuing DelayReq. Slave offsets must be below 5000 us so requests
can reach the master before its response deadline. Generated PTP settings enable clock correction.
Disabling PTP removes its generated links and preserves ordinary traffic. The nominal traffic
timeline excludes PTP because its requests and responses depend on protocol events.
