// Masonry brick taper, cylindrical ring, course-by-course running-bond, and BNZ mortar view.
import type { V2BrickScheduleResponse, V2CourseLayout } from "../api";
import { formatLengthM, formatNumber, formatValue, useUnits } from "../units";

function formatShapeCounts(counts: Record<string, number>): string {
  const entries = Object.entries(counts).filter(([, count]) => count > 0);
  if (entries.length === 0) return "—";
  return entries.map(([shape, count]) => `${count} × ${shape}`).join(", ");
}

function CourseBondSvg({ layout }: { layout: V2CourseLayout }) {
  const rows = Math.min(Math.max(Math.round(layout.courses), 1), 14);
  const cols = Math.min(Math.max(Math.ceil(layout.bricks_per_course), 1), 16);
  const w = 260;
  const h = 110;
  const pad = 6;
  const innerW = w - pad * 2;
  const innerH = h - pad * 2;
  const rowH = innerH / rows;
  const colW = innerW / cols;
  const isRunning = layout.bond.toLowerCase().includes("running");

  const rects: Array<{ key: string; x: number; y: number; width: number; height: number }> = [];
  for (let r = 0; r < rows; r += 1) {
    const y = pad + innerH - (r + 1) * rowH;
    const offset = isRunning && r % 2 === 1 ? colW * 0.5 : 0;
    if (offset > 0) {
      rects.push({
        key: `r${r}-lead`,
        x: pad,
        y: y + 0.75,
        width: Math.max(offset - 1.5, 1),
        height: Math.max(rowH - 1.5, 1),
      });
    }
    for (let c = 0; c < cols; c += 1) {
      const startX = pad + offset + c * colW;
      if (startX >= pad + innerW - 0.5) break;
      const clampedW = Math.min(colW - 1.5, pad + innerW - startX - 0.75);
      if (clampedW <= 0.5) continue;
      rects.push({
        key: `r${r}-c${c}`,
        x: startX,
        y: y + 0.75,
        width: clampedW,
        height: Math.max(rowH - 1.5, 1),
      });
    }
  }

  return (
    <svg
      viewBox={`0 0 ${w} ${h}`}
      role="img"
      aria-label={`Running bond course diagram for ${layout.part}`}
    >
      <rect x={0} y={0} width={w} height={h} rx={4} fill="var(--bg, #f7f4ee)" />
      {rects.map((rect) => (
        <rect
          key={rect.key}
          x={rect.x}
          y={rect.y}
          width={rect.width}
          height={rect.height}
          rx={1}
          fill="#d99b66"
          stroke="#7b4b2a"
          strokeWidth={0.7}
        />
      ))}
    </svg>
  );
}

/** Render arch brick taper schedules, cylindrical rings, running-bond wall courses, and mortar estimates. */
export function KilnCoursesView({ schedule }: { schedule: V2BrickScheduleResponse }) {
  const { units } = useUnits();
  const hasGeometry =
    schedule.arches.length > 0 || schedule.rings.length > 0 || schedule.courses.length > 0;

  return (
    <div className="courses-panel">
      <h4>Masonry Courses &amp; Arch Taper — {schedule.name}</h4>

      {!hasGeometry && (
        <p className="muted">No vaulted arches, cylindrical rings, or brick wall courses defined.</p>
      )}

      {schedule.arches.length > 0 && (
        <section>
          <h5>Arch Taper Brick Schedule</h5>
          <table className="bom-table">
            <thead>
              <tr>
                <th>Arch</th>
                <th>Profile</th>
                <th className="number">Span</th>
                <th className="number">Rise</th>
                <th className="number">Skewback</th>
                <th>Shapes / Ring</th>
                <th className="number">Rings</th>
                <th className="number">Total Bricks</th>
                <th>Table</th>
              </tr>
            </thead>
            <tbody>
              {schedule.arches.map((arch, idx) => (
                <tr key={`${arch.name}-${idx}`}>
                  <td>{arch.name}</td>
                  <td>{arch.profile ?? "—"}</td>
                  <td className="number">{formatLengthM(arch.span_m, units)}</td>
                  <td className="number">{formatLengthM(arch.rise_m, units)}</td>
                  <td className="number">{formatNumber(arch.skewback_angle_deg)}°</td>
                  <td>{formatShapeCounts(arch.bricks_per_ring)}</td>
                  <td className="number">{formatNumber(arch.ring_count)}</td>
                  <td className="number">{formatNumber(arch.total_bricks)}</td>
                  <td>
                    <span className="pill">{arch.source_table}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {schedule.rings.length > 0 && (
        <section>
          <h5>Cylindrical Ring Brick Schedule</h5>
          <table className="bom-table">
            <thead>
              <tr>
                <th>Ring</th>
                <th className="number">Inside Dia.</th>
                <th className="number">Thickness</th>
                <th>Shapes / Course</th>
                <th className="number">Courses</th>
                <th className="number">Total Bricks</th>
                <th>Table</th>
              </tr>
            </thead>
            <tbody>
              {schedule.rings.map((ring, idx) => (
                <tr key={`${ring.name}-${idx}`}>
                  <td>{ring.name}</td>
                  <td className="number">{formatLengthM(ring.inside_diameter_m, units)}</td>
                  <td className="number">{formatLengthM(ring.thickness_m, units)}</td>
                  <td>{formatShapeCounts(ring.counts_per_course)}</td>
                  <td className="number">{formatNumber(ring.courses)}</td>
                  <td className="number">{formatNumber(ring.total_bricks)}</td>
                  <td>
                    <span className="pill">{ring.source_table}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {schedule.courses.length > 0 && (
        <section>
          <h5>Course-by-Course Running-Bond Layout</h5>
          <div className="courses-grid">
            {schedule.courses.map((layout, idx) => (
              <article key={`${layout.part}-${idx}`} className="course-strip">
                <div className="course-strip-head">
                  <strong>{layout.part}</strong>
                  <span className="pill">{layout.bond}</span>
                </div>
                <p className="muted">
                  {formatNumber(layout.courses)} courses × {formatNumber(layout.bricks_per_course)}{" "}
                  bricks/course ({formatNumber(layout.total_bricks)} bricks) ·{" "}
                  {formatLengthM(layout.width_or_circumference_m, units)} ×{" "}
                  {formatLengthM(layout.height_m, units)}
                </p>
                <CourseBondSvg layout={layout} />
              </article>
            ))}
          </div>
        </section>
      )}

      <section className="castable-card">
        <h5>BNZ Refractory Mortar Estimate</h5>
        <dl className="rows">
          <div>
            <dt>Brick count</dt>
            <dd>{formatNumber(schedule.mortar.brick_count)}</dd>
          </div>
          <div>
            <dt>Dry mortar</dt>
            <dd>
              {formatValue(schedule.mortar.mortar_kg_lo, "kg", units)} –{" "}
              {formatValue(schedule.mortar.mortar_kg_hi, "kg", units)}
            </dd>
          </div>
          <div>
            <dt>25 kg bags</dt>
            <dd>
              {formatNumber(schedule.mortar.bags_25kg_lo)}–
              {formatNumber(schedule.mortar.bags_25kg_hi)} bags
            </dd>
          </div>
        </dl>
        {schedule.mortar.reference && <p className="muted">{schedule.mortar.reference}</p>}
      </section>

      {schedule.notes.length > 0 && (
        <ul className="muted">
          {schedule.notes.map((note, idx) => (
            <li key={idx}>{note}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
