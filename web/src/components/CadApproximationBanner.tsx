// Prominent warning banner for lossy schema: 2 -> schema: 3 CAD bridge approximations.
export interface SnappingNoteLike {
  parameter: string;
  value?: unknown;
  reason?: string;
}

export function isApproximationNote(note: SnappingNoteLike): boolean {
  return (
    note.parameter.endsWith("_approximation") ||
    note.parameter === "car_kiln_undercarriage" ||
    note.parameter === "overlap_guard_fallback"
  );
}

/** Displays CAD bridge approximation notices directly above the Brick CAD 3D / Blueprint Sheet view. */
export function CadApproximationBanner({
  notes,
}: {
  notes: readonly SnappingNoteLike[] | null | undefined;
}) {
  const warnings = (notes ?? []).filter(isApproximationNote);
  if (warnings.length === 0) return null;
  return (
    <div
      className="live-check-banner warning"
      role="status"
      aria-label="CAD bridge approximation notices"
    >
      <strong>CAD approximation ({warnings.length}):</strong>{" "}
      {warnings.map((note, idx) => (
        <span key={`${note.parameter}-${idx}`}>
          {idx > 0 ? " · " : ""}
          <code>{note.parameter}</code>
          {note.reason ? `: ${note.reason}` : ""}
        </span>
      ))}
    </div>
  );
}
