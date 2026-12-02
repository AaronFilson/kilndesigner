import { Link } from "@tanstack/react-router";
import { useAuthSession } from "../api";

const FEATURES = [
  {
    title: "Exact brick & arch geometry",
    body: "Design box, sprung-arch, and catenary chambers in schema-2 YAML or the visual builder, with 2D cross-sections, 3D orbit views, and taper brick schedules.",
  },
  {
    title: "Engine v2 firing physics",
    body: "Simulate cone curves, ware and shelf heat capacity, combustion excess air, electric element loading, and flue draft against real refractory libraries.",
  },
  {
    title: "Shop-floor BOM & blueprints",
    body: "Export itemized brick, castable, fiber, steel buckstay, and burner bills of materials alongside dimensioned SVG plans, HTML packets, and AutoCAD R12 DXF.",
  },
  {
    title: "Engineering checks & comparison",
    body: "Catch foundation concrete spalling risk, masonry lintel arching loads, and hybrid heating handover limits early, and diff designs side by side.",
  },
];

/** Public home page introducing Kilndesigner with contextual workspace CTAs. */
export function LandingPage() {
  const session = useAuthSession();
  const user = session.data?.user ?? null;
  const authRequired = session.data?.auth_required ?? false;

  return (
    <main className="page landing-page">
      <section className="landing-hero">
        <p className="landing-eyebrow">Engine v2 · Refractory Engineering &amp; Firing Simulation</p>
        <h1>Design brick and fiber kilns with transparent thermal and structural math.</h1>
        <p className="landing-lead">
          Kilndesigner turns clean YAML kiln specs into verified chamber geometry, heat-balance
          simulations, foundation and steelwork checks, and build-ready DXF blueprints.
        </p>
        <div className="landing-actions">
          {user ? (
            <>
              <Link to="/designs" className="button">
                Open your designs
              </Link>
              <Link to="/designs/new" className="button secondary">
                New design
              </Link>
              <Link to="/reference" className="button secondary">
                Reference kilns
              </Link>
            </>
          ) : authRequired ? (
            <>
              <Link to="/signup" className="button">
                Create account
              </Link>
              <Link to="/signin" className="button secondary">
                Sign in
              </Link>
              <Link to="/reference" className="button secondary">
                Explore reference kilns
              </Link>
            </>
          ) : (
            <>
              <Link to="/designs" className="button">
                Open designs
              </Link>
              <Link to="/designs/new" className="button secondary">
                New design
              </Link>
              <Link to="/reference" className="button secondary">
                Reference kilns
              </Link>
            </>
          )}
        </div>
        {user ? (
          <p className="muted landing-status">
            Signed in as <strong>{user.display_name}</strong> ({user.email}).
          </p>
        ) : authRequired ? (
          <p className="muted landing-status">
            Save and simulate personal kiln designs with an account, or browse the{" "}
            <Link to="/reference">reference kilns</Link> and <Link to="/v2">Engine v2</Link>{" "}
            tools right away.
          </p>
        ) : null}
      </section>

      <section className="landing-grid" aria-label="Capabilities">
        {FEATURES.map((item) => (
          <article key={item.title} className="landing-card">
            <h2>{item.title}</h2>
            <p>{item.body}</p>
          </article>
        ))}
      </section>

      <section className="landing-workflow">
        <h2>From kiln concept to cut list in three steps</h2>
        <ol className="landing-steps">
          <li>
            <strong>Start from a template or visual builder</strong> — Pick a proven crossdraft,
            downdraft, or electric kiln preset and tune wall layers, burners, and bag walls.
          </li>
          <li>
            <strong>Run Engine v2 &amp; Engineering Checks</strong> — Inspect thermal mass, loss
            breakdown, lintel sizing, slab bearing, and step-by-step cone firing curves.
          </li>
          <li>
            <strong>Export shop drawings</strong> — Download dimensioned DXF plans, priced BOMs,
            and printable build packets for the studio floor.
          </li>
        </ol>
      </section>
    </main>
  );
}
