# Doors, Braces & Iron Work, and Burner Plumbing (Tracks 2–4 Summary)

**Branch:** `doors-steel-plumbing` (following PR #47 merge)  
**Date:** 2026-12-17

## Implemented Modules & Coverage

### Track 2 — Braces & Iron Work (`resolved/steel.py`, `resolved/ironwork.py`)
- Expanded `steel.py` structural profiles (`Channel`, `FlatBar`, `SquareTube`, `IBeam`, `TieRodSpec`, `SpringSpec`) and positioned CAD members (`ChannelMember`, `BarMember`, `TubeMember`, `IBeamMember`, `TieRod`, `HoopBand`, `TrackRail`) with section properties (`sx`, `area`) and BOM mass (`steel.weight`).
- Added `ironwork.py` implementing A36 high-temperature yield derating (`steel_yield_factor`), arch-thrust buckstay/tie-rod/spring checks (`check_buckstay_frame`), round-kiln hoop tension checks (`check_hoop_band`), damper slide guide rails (`damper_guide_rails`), and steel cut-list summaries (`steel_cut_list`, `cut_list_markdown`).
- Rolled out `frame_check` and CAD steelwork updates across `downdraft_fuel`, `box_gas` (+ `examples/resolved/kahler-salt.yaml`), `crossdraft`, `updraft_box` / `updraft_car` / `updraft_report` (including Olsen's 5 ft kit framing check), `round_fuel`, `round_downdraft`, and optional `TubeMember` stands in `round_electric`.

### Track 3 — Doors, Hinges, Jambs, Gaskets & Closures (`resolved/doors.py`)
- Added `doors.py` covering hinged doors (`check_hinged_door`, pin shear, frame moment, hinge weld length, single & double door CAD assemblies), overhead trolley doors (`check_trolley_door`, I-beam suspension & counterweight CAD), and masonry bricked doors (`check_bricked_door`, setback vs jamb thickness).
- Added seal gaskets (`"gasket"` part kind) and hinge/latch hardware across `box_electric` (`Door.hinged` / `Door.gasket`) and door engineering checks across `updraft_report`, `box_electric_report`, `box_gas_report`, `crossdraft_report`, `catenary_report`, and `fast_fire_report`.

### Track 4 — Burner Plumbing (`resolved/plumbing.py`)
- Added `plumbing.py` covering four topologies (`venturi`, `power-burner`, `forced-air-pipe`, `oil-drip`):
  - Olsen orifice drill sizing (`orifice_flow_cfh`, `size_orifice_drill`),
  - Dayton `1TDT8` P-Q blower curve, Air-in-RUN vs. Air-in-BRANCH tee warnings, surge (`<35%` peak) and motor-cooling (`<10%` free air) warnings, and ISO 5167 bleed-gate/plate helpers (`check_forced_air_blower`),
  - NFPA 54 pipe sizing across propane and natural gas at `11 in w.c.` and `10 psig` (`select_nfpa54_pipe`),
  - Ambient propane tank vaporization lookup (`tank_vaporization_btu_hr` backed by `data/gas.yaml`),
  - `pressure_in_wc` parsing supporting `inch_H2O`, `in WC`, and `in w.c.`,
  - 10 psig UL 569 hose/1st-stage notes, >787 °F galvanized zinc-fume hazard check, Tier-2 airflow proving switch + NC solenoid interlock check, and itemized plumbing BOM (`check_plumbing`),
  - Connected 3D CAD burner/manifold/valve/regulator/blower trains (`plumbing_parts`).
- Rolled out optional `PlumbingConfig`, CAD trains, and `plumbing_check` across `updraft_box`, `updraft_car`, `box_gas`, `crossdraft`, `catenary`, `chamber_kiln`, and `downdraft_fuel` and updated `updraft_report.NOT_BRICK` to exclude non-masonry hardware/plumbing kinds.

### Integration & Web 3D Layer Controls
- Updated `resolved/synthesize.py` to emit `hinged`/`gasket` door defaults for synthesized `box-electric` kilns and `venturi` `plumbing` defaults for synthesized `catenary` and `crossdraft` kilns.
- Updated `web/src/mesh3d.ts` and `web/src/components/KilnViewer3D.tsx` with `Show steel` (`steel`, `rail`, `hardware`, `gasket`) and `Show plumbing` (`plumbing`, `blower`, `burner`, `manifold`) checkboxes and distinct part colors.

## Follow-Up Opportunities (Out of Scope Here)
- Interactive BOM export rows in the Web sheet view specifically for hinged door hardware and plumbing trains.
- Additional YAML examples exercising `forced-air-pipe` and `overhead-trolley` door presets directly in `examples/resolved/`.
