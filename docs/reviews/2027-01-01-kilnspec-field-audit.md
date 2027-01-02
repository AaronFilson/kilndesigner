# `KilnSpec` Field Wiring Contract Audit (2027-01-01)

Generated from `C:/Users/bellows/.local/bin/uv.exe run python scripts/check_v2_contract.py --json`.

## Summary

| Metric | Count | Notes |
| --- | ---: | --- |
| Remaining legacy imports / `examples/olsen` refs in `v2` | **0** | Clean separation between `v2` and legacy modules |
| `v2/heat` & `v2/statics` modules importing `v2.spec` | **6** | `heat/{burners,fem25d,from_spec,setting,stacked}.py`, `statics/from_spec.py` |
| `v2/root` modules importing `v2.spec` | **18** | `benchmarks`, `bom`, `bricks`, `builder`, `castables`, `check_sheets`, `checks`, `dxf`, `foundation`, `geometry`, `hardware`, `openings_hybrid`, `plans`, `reference_cohort`, `report`, `resolve`, `schedule`, `synthesize` |
| Total `*Spec` fields in `core/src/kilndesigner/v2/spec.py` | **423** | Across all `*Spec` dataclasses |
| Wired in `v2/heat` or `v2/statics` spec importers | **317** | `74.9%` of total fields |
| AST attribute-name hits in any `v2.spec` importer (`all_v2_wired_fields`) | **357** | Includes 8 verified attribute-name collisions (see below) |
| Genuinely wired in `v2/root` only (`wired_in_v2_root`) | **32** | Bringing true `v2`-wide wired count to **349 / 423** (`82.5%`) |
| `future_candidate` | **53** | Schema fields preserved for future geometry/solver/BOM wiring |
| `metadata_or_provenance` | **20** | Qualifiers, source annotations, and documentary tags |
| `deprecated_or_unused` | **1** | `FireboxSpec.roof_z_crown` (folded into `z_top` in `from_design()`) |
| Unclassified fields | **0** | Every non-heat/statics field has an entry in `DOCUMENTED_UNWIRED_FIELDS` |

> **Note on AST attribute-name collisions (8 fields):** `check_v2_contract.py` matches `obj.<field>` attribute loads by name, matching the script's original `v2/heat`/`v2/statics` scan. Eight fields not read on their own `*Spec` class match unrelated attribute names in `v2/root`:
> - `FloorStretchSpec.surface` (`castables.py`, `report.py` — thermal surface objects)
> - `PatternSpec.axis` (`geometry.py`, `plans.py`, `resolve.py` — `fb.axis` / dimension lines)
> - `PatternSpec.follows` (`builder.py` — `draft.follows` design lineage)
> - `MemberSpec.bearing` (`geometry.py`, `openings_hybrid.py` — reads `OpeningSpec.bearing`)
> - `FlueSpec.axis` (`geometry.py`, `plans.py`, `resolve.py` — `fb.axis` / dimension lines)
> - `SettingSpec.shelves_per_layer` (`schedule.py` — its own schedule dataclass)
> - `SettingSpec.shelf_layers` (`geometry.py`, `schedule.py` — their own dataclasses)
> - `FuelUseSpec.unit` (`benchmarks.py`, `reference_cohort.py`, `resolve.py` — unrelated `.unit` fields)
>
> Excluding these 8 collisions, true unique `*Spec` field reads at snapshot time are **317** (`heat`/`statics`) + **32** (`v2/root` only) = **349 / 423**.
>
> **Concurrent parallel-worker update:** A subsequent run of `check_v2_contract.py` observed `all_v2_wired_fields = 361` (+4) after parallel edits to `core/src/kilndesigner/v2/openings_hybrid.py` (`OpeningSpec.behaviour`, `OpeningSpec.closure`, `OpeningSpec.leaf`) and `core/src/kilndesigner/v2/hardware.py` (`ShellSpec.casing`). Their original snapshot classifications remain below so this report matches the initial `357` baseline cleanly.

## Wired in `v2/root` Only (`32` fields)

| Field | `v2/root` consumer(s) & rationale |
| --- | --- |
| `LayerSpec.construction` | `builder.py` — preserves layer construction mode (brick/cast/fiber). |
| `LiningSpec.total_thickness` | `bom.py`, `bricks.py`, `builder.py`, `geometry.py`, `reference_cohort.py`, `resolve.py`. |
| `ChamberSpec.across` | `geometry.py` — orients regular-polygon cross-sections. |
| `ChamberSpec.written_length` | `geometry.py`, `resolve.py` — stated nominal length fallback. |
| `ChamberSpec.written_width` | `geometry.py`, `resolve.py` — stated nominal width fallback. |
| `ChamberSpec.written_diameter` | `geometry.py`, `resolve.py` — stated nominal diameter fallback. |
| `WallSpec.runs` | `bom.py`, `bricks.py`, `geometry.py` — wall orientation (along/across). |
| `WallSpec.x_face` | `geometry.py` — positions wall inner/outer X plane. |
| `WallSpec.y_face` | `geometry.py` — positions wall inner/outer Y plane. |
| `FireboxSpec.axis` | `geometry.py`, `resolve.py` — orients firebox along/across axes. |
| `FireboxSpec.roof_z_springing` | `geometry.py` — sets arched firebox wall top elevation. |
| `PostSpec.in_part` | `geometry.py`, `resolve.py` — binds support posts to host chamber. |
| `MovingSpec.moves` | `geometry.py` — associates moving cars/doors with their chambers. |
| `PatternSpec.phase` | `geometry.py` — rotates ring opening arrays (`op.pattern.phase`). |
| `OpeningSpec.z_point` | `openings_hybrid.py` — interprets `z` as sill vs head datum. |
| `OpeningSpec.bearing` | `geometry.py`, `openings_hybrid.py` — lintel bearing length. |
| `BagWallSpec.in_part` | `geometry.py`, `resolve.py` — anchors bag wall to host chamber. |
| `BagWallSpec.runs` | `bom.py`, `bricks.py`, `geometry.py` — bag wall orientation. |
| `ChimneySpec.cap` | `geometry.py` — flags chimney rain-cap presence. |
| `BurnersSpec.burner_type` | `builder.py`, `hardware.py`, `plans.py` — burner selection and display. |
| `OilDripSpec.rate` | `reference_cohort.py`, `report.py` — oil-drip input power calculation. |
| `FiringSpec.atmosphere` | `builder.py`, `checks.py`, `synthesize.py` — redox/salt atmosphere rules. |
| `MixIngredientSpec.price` | `builder.py`, `castables.py` — castable batch costing. |
| `MixMeasuredSpec.shrinkage` | `builder.py`, `castables.py` — overrides predicted linear shrinkage. |
| `MixMeasuredSpec.fired_to` | `builder.py`, `castables.py` — records test-bar firing temperature. |
| `CastableMixSpec.ingredients` | `bom.py`, `builder.py`, `castables.py`, `plans.py`. |
| `CastableMixSpec.water` | `bom.py`, `builder.py`, `castables.py`, `plans.py`. |
| `CastableMixSpec.foam` | `builder.py`, `castables.py` — foamed-castable density model. |
| `KilnSpec.mode` | `builder.py`, `dxf.py`, `openings_hybrid.py`, `plans.py`, `report.py`. |
| `KilnSpec.dampers` | `openings_hybrid.py` — damper layout and draft analysis. |
| `KilnSpec.posts` | `geometry.py` — emits support-post geometry. |
| `KilnSpec.movings` | `geometry.py` — emits moving car/door geometry. |

## Deprecated or Unused (`1` field)

| Field | Rationale |
| --- | --- |
| `FireboxSpec.roof_z_crown` | Folded into `FireboxSpec.z_top` during `from_design()` for arched firebox roofs. |

## Metadata or Provenance (`20` fields)

| Field | Rationale |
| --- | --- |
| `StateSpec.says` | Verbatim source annotation describing an opening/damper state. |
| `FireboxSpec.stoking_faces` | Records which faces are stoked; informs ergonomics/plan annotations. |
| `PatternSpec.radius_to` | Qualifier recording whether ring radius measures to center or edge. |
| `PatternSpec.phase_face` | Named reference face for loop pattern angular/linear phase datum. |
| `OpeningSpec.behaviour` | Qualitative opening behavior tag (`fixed`/`removable`/`hinged`/`sliding`). |
| `OpeningSpec.serves` | Documentary list of parts/functions served by an opening. |
| `RestraintSpec.against` | Records reacting structural member/abutment resisting restraint loads. |
| `ShellSpec.casing` | Descriptive casing material/type note (e.g. stainless wrap, steel sheet). |
| `SiteSpec.wood_species` | Site default wood species label for provenance and wood-library lookup. |
| `SiteSpec.wood_moisture_basis` | Moisture basis (wet/dry) qualifying `SiteSpec.wood_moisture`. |
| `SiteSpec.wood_library` | Catalog identifier for site default wood property source. |
| `FuelSpec.burns_in` | Maps fuel record to target firebox/burner part names. |
| `FuelSpec.grade` | Commercial fuel grade qualifier (e.g. LP HD-5, #2 oil). |
| `FuelSpec.dryness` | Qualitative dryness descriptor (e.g. seasoned, kiln-dried, green). |
| `FuelSpec.moisture_basis` | Wet/dry basis qualifier for `FuelSpec.moisture`. |
| `FuelSpec.heating_value_state` | Reference state qualifier (STP/NTP) for `FuelSpec.heating_value_volume`. |
| `FuelSpec.composition_basis` | Mass vs molar basis qualifier for `FuelSpec.composition`. |
| `OilDripSpec.through` | Names the port/opening through which oil drip feeds into the kiln. |
| `FuelUseSpec.unit` | Original reporting unit for fuel use (AST `.unit` hits in `v2/root` are unrelated). |
| `FiringSpec.time_is` | Qualifies whether `FiringSpec.time` is logged total, active firing, or target. |

## Future Candidates (`53` fields)

| Field | Rationale |
| --- | --- |
| `LiningSpec.backing_part` | Names the structural part backing a lining; ready for thermal-bridge/contact wiring. |
| `StateSpec.stage` | Firing-stage trigger for scheduled damper/spy-hole states. |
| `StateSpec.hours` | Elapsed-time window `[start, end]` (s) for damper/opening state schedules. |
| `StateSpec.open_share` | Fractional opening area during a firing state (planned dynamic draft control). |
| `FloorStretchSpec.surface` | Per-stretch floor finish (AST `.surface` hits in `v2/root` are unrelated objects). |
| `FireboxSpec.shares` | Shared-firebox topology link (`heat/draft.py` and `zone.py` `.shares` are draft objects). |
| `FireboxSpec.grate_area` | Primary grate free area (m²) for air-flow resistance and wood-loading checks. |
| `FireboxSpec.bar_thickness` | Grate bar width (m) for open-area ratio and thermal-stress checks. |
| `MovingSpec.runs_on` | Track/rail/caster support type for rolling-car mechanics and BOM. |
| `MovingSpec.carriers` | Count of wheels/rails/carriers supporting a movable kiln car or door. |
| `PatternSpec.axis` | Row/evenly pattern axis (`v2/root` `.axis` hits are `fb.axis` or dimension lines). |
| `PatternSpec.first` | First member offset along pattern axis (`statics/rigid.py` `.first` is unrelated). |
| `PatternSpec.pitch` | Center-to-center spacing for repeated openings, flues, or dampers. |
| `PatternSpec.follows` | Reference part/edge a row pattern tracks (`builder.py` `.follows` is design lineage). |
| `PatternSpec.start` | Start coordinate for evenly-spaced patterns. |
| `PatternSpec.end` | End coordinate for evenly-spaced patterns. |
| `PatternSpec.first_x` | Grid pattern first X coordinate for repeated ports/flues. |
| `PatternSpec.first_y` | Grid pattern first Y coordinate for repeated ports/flues. |
| `PatternSpec.pitch_x` | Grid pattern X spacing for repeated ports/flues. |
| `PatternSpec.pitch_y` | Grid pattern Y spacing for repeated ports/flues. |
| `PatternSpec.along_x` | Grid pattern member count along X. |
| `PatternSpec.along_y` | Grid pattern member count along Y. |
| `PatternSpec.around` | Perimeter host referenced by loop patterns. |
| `PatternSpec.inset` | Edge inset distance for loop patterns. |
| `PatternSpec.of` | Paired target part referenced by between-patterns. |
| `MemberSpec.bearing` | Per-member lintel bearing (`v2/root` `.bearing` reads `OpeningSpec.bearing`). |
| `OpeningSpec.closure` | Closure hardware/plug type for door, spy-hole, and damper loss modeling. |
| `OpeningSpec.run` | Through-wall throat run length for non-orthogonal openings. |
| `OpeningSpec.head_rise` | Arched opening head rise (m) for doorway voussoir/opening geometry. |
| `OpeningSpec.fill` | Door/plug fill material (`heat/firing.py` `.fill` is a residual-fill method). |
| `OpeningSpec.head_ring` | Arch/ring lining above an opening for detailed brick takeoff. |
| `OpeningSpec.bricking` | Temporary brick-up lining specification for doorways during firing. |
| `OpeningSpec.reveals` | Jamb/reveal lining specification for door-frame heat-loss and brick counts. |
| `OpeningSpec.leaf` | Hinged/removable door leaf lining specification for thermal mass & BOM. |
| `FlueSpec.axis` | Flue flow-axis tag (`v2/root` `.axis` hits are `fb.axis` or SVG dimension lines). |
| `RestraintSpec.z_levels` | Elevation bands (`z`) of steel bands/tie-rods for buckstay bending checks. |
| `ShellSpec.covers` | List of parts wrapped by a shell (helper `KilnSpec.shells_covering` exists). |
| `SiteSpec.coldest` | Design worst-case cold ambient temperature (K) for peak-power sizing. |
| `FuelSpec.unit_mass` | Mass per stoke/bundle/piece (kg) for stoking-cadence modeling. |
| `FuelSpec.heating_value_volume` | Volumetric heating value (J/m³) for metered gas/liquid fuels. |
| `StageSpec.after` | Predecessor stage link for multi-stage firing schedules. |
| `StageSpec.brings_up` | Target zones heated during a named firing stage. |
| `StageSpec.duration` | Planned stage duration in s (`heat/ground.py` `.duration` is soil penetration time). |
| `SettingSpec.shelves_per_layer` | Furniture count per tier (`schedule.py` hit is on its own schedule dataclass). |
| `SettingSpec.shelf_layers` | Number of shelf tiers (`geometry.py`/`schedule.py` hits are on their own dataclasses). |
| `SettingSpec.shelf_length` | Kiln shelf length (m) for furniture thermal-mass and stacking checks. |
| `SettingSpec.shelf_width` | Kiln shelf width (m) for furniture thermal-mass and stacking checks. |
| `SettingSpec.shelf_thickness` | Kiln shelf thickness (m) for bending and thermal-mass calculations. |
| `SettingSpec.shelf_material` | Kiln shelf material ID (cordierite/SiC) for `cp` and sagging limits. |
| `SettingSpec.ware_ratio` | Ware-to-furniture mass ratio for refined thermal-load modeling. |
| `FuelUseSpec.amount` | Measured mass of fuel consumed (kg) for benchmark calibration/reporting. |
| `FiringSpec.stages` | Ordered multi-stage firing plan tuple for staged transient solvers. |
| `FiringSpec.fuel_uses` | Logged fuel consumption records for cohort calibration and energy audits. |

## Follow-Up Recommendations

1. **Dynamic damper/opening schedules:** Wire `StateSpec.{stage,hours,open_share}` into transient firing runs to evaluate damper schedules directly from ADR 0018 designs.
2. **Doorway & furniture fidelity:** Wire `OpeningSpec.{leaf,reveals,bricking,head_ring,head_rise,closure}` and `SettingSpec.{shelf_length,shelf_width,shelf_thickness,shelf_material,ware_ratio}` into `bom.py`, `bricks.py`, and `heat/setting.py`.
3. **Buckstay bending & grate checks:** Wire `RestraintSpec.z_levels` into `statics/` and `FireboxSpec.{grate_area,bar_thickness}` into wood-kiln draft/stoking checks.
4. **AST tightening (optional):** Track variable receiver types in `check_v2_contract.py` if future audits need to eliminate the 8 documented attribute-name collisions automatically.
