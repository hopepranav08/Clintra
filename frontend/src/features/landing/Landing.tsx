import { Link } from "react-router";
import { Logo } from "../../components/Logo";
import { ThemeToggle } from "../../components/ThemeToggle";
import { Badge, Icon, Marquee, Mascot, Panel, type IconName } from "../../components/pixel";
import { useAuth } from "../auth/AuthProvider";

const SOURCES = [
  "PubMed · 37M+ papers",
  "ClinicalTrials.gov",
  "PubChem compounds",
  "RCSB Protein Data Bank",
  "AlphaFold DB",
  "UniProt",
  "PubTator entity graph",
];

const MODES: { icon: IconName; name: string; tone: "cyan" | "lavender" | "lime"; blurb: string; example: string }[] = [
  {
    icon: "book",
    name: "Research",
    tone: "cyan",
    blurb: "A cited answer from the most relevant papers and trials, with an evidence-strength note.",
    example: "Does metformin lower colorectal cancer risk?",
  },
  {
    icon: "spark",
    name: "Hypothesis",
    tone: "lavender",
    blurb: "3–5 testable hypotheses, each with its supporting sources, a confidence rating and an experiment.",
    example: "Why might GLP-1 agonists reduce alcohol use?",
  },
  {
    icon: "molecule",
    name: "Data",
    tone: "lime",
    blurb: "Compound and protein cards from PubChem, PDB and AlphaFold, with downloads and a 3D viewer.",
    example: "Imatinib and the ABL1 kinase structure",
  },
];

const STEPS: { icon: IconName; title: string; text: string }[] = [
  { icon: "bolt", title: "Plan", text: "Fixes typos and turns your question into PubMed and trial queries." },
  { icon: "search", title: "Search", text: "Queries PubMed and ClinicalTrials.gov in parallel, live." },
  { icon: "chart", title: "Rank", text: "Embeds every abstract and keeps the closest matches." },
  { icon: "edit", title: "Write", text: "Streams an answer that may only cite what was retrieved." },
];

const FEATURES: { icon: IconName; title: string; text: string }[] = [
  { icon: "upload", title: "Chat with your papers", text: "Upload a PDF, Word file or figure and ask questions about it." },
  { icon: "cube", title: "3D structures", text: "Spin molecules and proteins, with a retro pixel render mode." },
  { icon: "chart", title: "Research trends", text: "Publications per year for any query, straight from PubMed." },
  { icon: "graph", title: "Entity graph", text: "Genes, drugs and diseases that co-occur across the cited papers." },
  { icon: "users", title: "Team workspaces", text: "Share answers with your lab and discuss them in threads." },
  { icon: "download", title: "Export anything", text: "Markdown, PDF, JSON, plus BibTeX/RIS/CSV for citations." },
];

function FloatingSprites() {
  const sprites: { icon: IconName; cls: string }[] = [
    { icon: "dna", cls: "right-[26%] top-[30%] text-lavender" },
    { icon: "molecule", cls: "right-[6%] top-[10%] text-cyan" },
    { icon: "flask", cls: "right-[36%] bottom-[16%] text-lime" },
    { icon: "spark", cls: "left-[48%] bottom-[2%] text-amber" },
    { icon: "cube", cls: "left-[50%] top-[2%] text-red" },
  ];
  return (
    <div aria-hidden className="pointer-events-none absolute inset-0 hidden md:block">
      {sprites.map((s, i) => (
        <span
          key={s.icon}
          className={`float absolute ${s.cls}`}
          style={{ animationDelay: `${i * 0.6}s`, animationDuration: `${3 + i * 0.7}s` }}
        >
          <Icon name={s.icon} size={36} />
        </span>
      ))}
    </div>
  );
}

function ExampleAnswer() {
  return (
    <Panel title="example answer" icon="book" bodyClassName="grid gap-4 p-5 md:grid-cols-[1.3fr_1fr]">
      <div className="space-y-3">
        <p className="eyebrow m-0">You asked</p>
        <p className="font-display m-0 text-xl">Does metformin lower colorectal cancer risk?</p>
        <p className="m-0">
          Observational cohorts link metformin use in type 2 diabetes with a lower incidence of
          colorectal cancer <span className="px-badge sun">1</span>, and laboratory work shows it
          activates AMPK and dampens mTOR signalling in tumour cells{" "}
          <span className="px-badge sun">2</span>. Randomised evidence is thinner: a phase 2 trial
          in pancreatic cancer stopped early <span className="px-badge sun">3</span>.
        </p>
        <p className="m-0 text-sm">
          <strong>Evidence strength:</strong> mostly observational; few randomised trials.
        </p>
      </div>
      <ol className="m-0 grid list-none gap-2 p-0">
        {[
          ["1", "Cohort study · Diabetes Care · 2023", "paper"],
          ["2", "Review · Nat Rev Endocrinol · 2014", "paper"],
          ["3", "NCT01632020 · Terminated · Phase 2", "trial"],
        ].map(([n, label, kind]) => (
          <li key={n} className="px-panel flat flex items-center gap-2 p-2 text-sm">
            <span className="px-badge sun">{n}</span>
            <Badge tone={kind === "paper" ? "cyan" : "lime"}>{kind}</Badge>
            <span className="truncate">{label}</span>
          </li>
        ))}
        <li className="muted text-xs">Illustration of the answer format.</li>
      </ol>
    </Panel>
  );
}

export default function Landing() {
  const { status } = useAuth();
  const signedIn = status === "in";
  const cta = signedIn ? "/app" : "/signup";

  return (
    <div className="overflow-x-hidden">
      <header className="mx-auto flex max-w-6xl items-center gap-3 px-5 py-4">
        <Link to="/" className="no-underline" aria-label="Clintra home">
          <Logo />
        </Link>
        <nav className="ml-auto flex items-center gap-2">
          <Link to="/about" className="px-btn ghost sm">
            About
          </Link>
          <ThemeToggle />
          {signedIn ? (
            <Link to="/app" className="px-btn sun sm">
              Open app
            </Link>
          ) : (
            <>
              <Link to="/login" className="px-btn sm">
                Log in
              </Link>
              <Link to="/signup" className="px-btn sun sm hidden sm:inline-flex">
                Sign up
              </Link>
            </>
          )}
        </nav>
      </header>

      <main id="main" className="page-enter">
        <section className="relative mx-auto max-w-6xl px-5 pb-14 pt-8 md:pt-14">
          <FloatingSprites />
          <p className="eyebrow">Evidence-grounded biomedical research assistant</p>
          <h1 className="mt-3 text-[clamp(64px,15vw,184px)] font-bold leading-[0.85] tracking-tight">
            CLINTRA
          </h1>
          <div className="mt-6 grid items-end gap-8 md:grid-cols-[1.4fr_1fr]">
            <div className="space-y-5">
              <p className="m-0 max-w-2xl text-xl md:text-2xl">
                Ask a biomedical question. Get an answer where{" "}
                <mark className="bg-sun px-1 text-[var(--on-sun)]">every claim links to a real paper or trial</mark>
                , not to the model's memory.
              </p>
              <div className="flex flex-wrap gap-3">
                <Link to={cta} className="px-btn sun lg">
                  <Icon name="chevronRight" /> {signedIn ? "Open Clintra" : "Press start"}
                </Link>
                <a href="#how" className="px-btn lg">
                  How it works
                </a>
              </div>
              <p className="muted m-0 text-sm">Free to try · Summaries of published research, not medical advice.</p>
            </div>
            <div className="flex justify-center md:justify-end">
              <div className="px-panel tone-sun relative p-6">
                <Mascot mood="found" size={140} label="Fizz the flask, Clintra's mascot" />
                <span className="px-badge solid absolute -right-3 -top-3">Hi, I'm Fizz!</span>
              </div>
            </div>
          </div>
        </section>

        <Marquee items={SOURCES} />

        <section className="mx-auto max-w-6xl px-5 py-16" aria-labelledby="modes">
          <p className="eyebrow">Three modes</p>
          <h2 id="modes" className="mt-2 text-4xl md:text-6xl">
            Pick a cartridge
          </h2>
          <div className="mt-8 grid gap-6 md:grid-cols-3">
            {MODES.map((m) => (
              <Panel key={m.name} title={m.name} icon={m.icon} tone={m.tone} className="wiggle" bodyClassName="space-y-3 p-5">
                <p className="m-0">{m.blurb}</p>
                <p className="px-panel flat m-0 p-3 text-sm">
                  <span className="eyebrow block">Try</span>“{m.example}”
                </p>
              </Panel>
            ))}
          </div>
        </section>

        <section id="how" className="border-y-[3px] border-line bg-bg-2 py-16" aria-labelledby="how-title">
          <div className="mx-auto max-w-6xl px-5">
            <p className="eyebrow">Under the hood</p>
            <h2 id="how-title" className="mt-2 text-4xl md:text-6xl">
              How an answer is made
            </h2>
            <ol className="mt-8 grid list-none gap-4 p-0 md:grid-cols-4">
              {STEPS.map((s, i) => (
                <li key={s.title} className="relative">
                  <Panel bodyClassName="space-y-2 p-4">
                    <div className="flex items-center gap-2">
                      <span className="px-badge solid">{String(i + 1).padStart(2, "0")}</span>
                      <Icon name={s.icon} size={20} />
                      <h3 className="text-2xl">{s.title}</h3>
                    </div>
                    <p className="m-0 text-sm">{s.text}</p>
                  </Panel>
                  {i < STEPS.length - 1 && (
                    <span aria-hidden className="absolute -right-4 top-1/2 z-10 hidden -translate-y-1/2 md:block">
                      <Icon name="chevronRight" size={20} />
                    </span>
                  )}
                </li>
              ))}
            </ol>
            <div className="mt-10">
              <ExampleAnswer />
            </div>
          </div>
        </section>

        <section className="mx-auto max-w-6xl px-5 py-16" aria-labelledby="features">
          <p className="eyebrow">Everything else</p>
          <h2 id="features" className="mt-2 text-4xl md:text-6xl">
            Power-ups
          </h2>
          <div className="mt-8 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map((f) => (
              <Panel key={f.title} bodyClassName="flex gap-3 p-4">
                <span className="grid h-11 w-11 flex-none place-items-center border-[3px] border-line bg-sun text-[var(--on-sun)]">
                  <Icon name={f.icon} size={20} />
                </span>
                <div>
                  <h3 className="text-xl">{f.title}</h3>
                  <p className="m-0 mt-1 text-sm">{f.text}</p>
                </div>
              </Panel>
            ))}
          </div>
          <div className="mt-12 flex flex-col items-center gap-4 text-center">
            <Mascot mood="thinking" size={88} />
            <p className="font-display m-0 text-3xl">Insert coin to continue</p>
            <Link to={cta} className="px-btn sun lg">
              <Icon name="spark" /> {signedIn ? "Back to research" : "Create a free account"}
            </Link>
          </div>
        </section>
      </main>

      <footer className="border-t-[3px] border-line">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-4 px-5 py-6 text-sm">
          <Logo compact />
          <span>Clintra summarises published research. It is not medical advice.</span>
          <span className="ml-auto flex gap-4">
            <Link to="/about">About</Link>
            <a href="https://github.com/hopepranav08/Clintra" rel="noopener noreferrer" target="_blank">
              GitHub
            </a>
          </span>
        </div>
      </footer>
    </div>
  );
}
