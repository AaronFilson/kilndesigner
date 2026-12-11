import { Link } from "@tanstack/react-router";
import { useAuthSession } from "../api";

const ISSUES_URL = "https://github.com/AaronFilson/kilndesigner/issues";
const SOURCE_URL = "https://github.com/AaronFilson/kilndesigner";

const FEATURES = [
  {
    title: "Drawings and a brick count",
    body: "A plan and a cross-section, a 3D view, the bricks course by course, and a bill of materials you can price and download.",
  },
  {
    title: "Does the roof stand?",
    body: "A limit analysis of sprung, catenary and domed roofs, cold and hot, with the thrust the frame has to hold.",
  },
  {
    title: "Firing",
    body: "A firing schedule planner with a controller program, a shelf and post layout, and a simulated firing where the design gives enough to run one.",
  },
  {
    title: "Kilns from the books",
    body: "Over fifty kilns transcribed from published plans, from anagama to electric front-loaders. Many are incomplete, as their sources are, and each report lists what is left open.",
  },
];

/** Public home page: what Kilndesigner does today, where to start, and what it does not replace. */
export function LandingPage() {
  const session = useAuthSession();
  const user = session.data?.user ?? null;
  const authRequired = session.data?.auth_required ?? false;

  return (
    <main className="page landing-page">
      <section className="landing-hero">
        <p className="landing-eyebrow">Free and open source · early version</p>
        <h1>Design brick and fiber kilns, and see the working behind every number.</h1>
        <p className="landing-lead">
          Describe a kiln: its chamber, its walls and roof, and what heats it. Kilndesigner draws
          it, counts the bricks, checks that the roof stands, and shows how each result was worked
          out, so you can check it yourself.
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
              <Link to="/designs/new" className="button">
                Try the builder
              </Link>
              <Link to="/reference" className="button secondary">
                Explore reference kilns
              </Link>
              <Link to="/signup" className="button secondary">
                Create account
              </Link>
              <Link to="/signin" className="button secondary">
                Sign in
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
            You can try the builder and browse the reference kilns without an account. An account
            keeps your designs, with every version you save.
          </p>
        ) : null}
      </section>

      <section className="landing-grid" aria-label="What it does">
        {FEATURES.map((item) => (
          <article key={item.title} className="landing-card">
            <h2>{item.title}</h2>
            <p>{item.body}</p>
          </article>
        ))}
      </section>

      <section className="landing-workflow">
        <h2>Where to start</h2>
        <ol className="landing-steps">
          <li>
            <strong>Use the builder.</strong> In <Link to="/designs/new">New design</Link>, pick a
            shape, set the chamber&apos;s size and the wall layers, and choose the fuel and the cone.
            This path gives the fullest result today.
          </li>
          <li>
            <strong>Read the result.</strong> The drawings, the bricks and their cost, the roof
            check, and a list of anything the design leaves open.
          </li>
          <li>
            <strong>Change it.</strong> Edit the design on a form or in the design file itself, and
            the drawing follows.
          </li>
        </ol>
      </section>

      <section className="landing-workflow">
        <h2>Before you build from it</h2>
        <p>
          Kilndesigner is an early version and gives engineering guidance. It does not replace a
          licensed electrician, a gas fitter or your local codes, and parts of it are unfinished:
          where it cannot work something out it says so and leaves the number out. If a result
          looks wrong, <a href={ISSUES_URL}>say so on GitHub</a>, where the{" "}
          <a href={SOURCE_URL}>source and its references</a> are open to read.
        </p>
      </section>
    </main>
  );
}
