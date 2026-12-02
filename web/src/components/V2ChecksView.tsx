// Principled ADR 0017 engineering check findings view (used inside the dedicated Checks tab).
import type { V2CheckFinding } from "../api";

const SEVERITY_LABEL: Record<V2CheckFinding["severity"], string> = {
  error: "Error",
  warning: "Warning",
  info: "Info",
};

function countBySeverity(findings: V2CheckFinding[]): Record<V2CheckFinding["severity"], number> {
  const counts: Record<V2CheckFinding["severity"], number> = { error: 0, warning: 0, info: 0 };
  for (const finding of findings) {
    counts[finding.severity] += 1;
  }
  return counts;
}

function formatSummary(findings: V2CheckFinding[]): string {
  if (findings.length === 0) return "No issues flagged.";
  const counts = countBySeverity(findings);
  const errorLabel = counts.error === 1 ? "error" : "errors";
  const warningLabel = counts.warning === 1 ? "warning" : "warnings";
  return `${counts.error} ${errorLabel} · ${counts.warning} ${warningLabel} · ${counts.info} info`;
}

/** Render principled engineering check findings with severity counts, category pills, metrics, and citations. */
export function V2ChecksView({ findings }: { findings: V2CheckFinding[] }) {
  return (
    <div className="checks-panel">
      <h3>Engineering checks</h3>
      <p className="muted">{formatSummary(findings)}</p>
      {findings.length > 0 && (
        <ul className="finding-list">
          {findings.map((finding, index) => (
            <li
              key={`${finding.code}-${index}`}
              className={`finding-${finding.severity}`}
            >
              <div>
                <span className="pill">{SEVERITY_LABEL[finding.severity]}</span>{" "}
                <code>{finding.code}</code>{" "}
                <span className="pill">{finding.category}</span>{" "}
                <strong>{finding.title}</strong>
              </div>
              <p>{finding.detail}</p>
              {finding.metric && (
                <p className="muted">
                  Metric: <code>{finding.metric}</code>
                </p>
              )}
              {finding.reference && <cite className="muted">{finding.reference}</cite>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
