import type { ReactNode } from "react";
import { Link } from "react-router";
import { Logo } from "../../components/Logo";
import { ThemeToggle } from "../../components/ThemeToggle";
import { Panel, type IconName } from "../../components/pixel";

const SOURCES: [string, string, string][] = [
  ["PubMed (NCBI E-utilities)", "https://www.ncbi.nlm.nih.gov/books/NBK25497/", "Papers and abstracts"],
  ["ClinicalTrials.gov API v2", "https://clinicaltrials.gov/data-api/api", "Registered clinical studies"],
  ["PubChem PUG-REST", "https://pubchem.ncbi.nlm.nih.gov/docs/pug-rest", "Compounds and properties"],
  ["RCSB Protein Data Bank", "https://www.rcsb.org/", "Experimental structures"],
  ["AlphaFold DB (EMBL-EBI)", "https://alphafold.ebi.ac.uk/", "Predicted structures (CC BY 4.0)"],
  ["UniProt", "https://www.uniprot.org/", "Protein identifiers"],
  ["PubTator3 (NCBI)", "https://www.ncbi.nlm.nih.gov/research/pubtator3/", "Entity annotations"],
];

function Section({ title, icon, children }: { title: string; icon: IconName; children: ReactNode }) {
  return (
    <Panel title={title} icon={icon} bodyClassName="space-y-3 p-5 leading-relaxed">
      {children}
    </Panel>
  );
}

export default function About() {
  return (
    <div>
      <header className="mx-auto flex max-w-4xl items-center justify-between px-5 py-4">
        <Link to="/" className="no-underline" aria-label="Clintra home">
          <Logo />
        </Link>
        <ThemeToggle />
      </header>
      <main id="main" className="page-enter mx-auto max-w-4xl space-y-8 px-5 pb-20 pt-6">
        <div>
          <p className="eyebrow">About</p>
          <h1 className="mt-2 text-5xl md:text-7xl">What Clintra is</h1>
        </div>

        <Section title="In one paragraph" icon="flask">
          <p className="m-0">
            Clintra is a research assistant for biomedical questions. It searches PubMed and
            ClinicalTrials.gov live, ranks what it finds by meaning rather than keywords, and writes
            an answer in which every claim is tied to a numbered source you can open. If a source
            can't be reached, Clintra says so instead of filling the gap.
          </p>
        </Section>

        <Section title="How an answer is made" icon="bolt">
          <ol className="m-0 space-y-2 pl-5">
            <li>
              <strong>Plan.</strong> A fast model fixes typos and turns the question into a PubMed
              query and trial keywords. You can see the query under each answer.
            </li>
            <li>
              <strong>Search.</strong> PubMed (up to 25 papers) and ClinicalTrials.gov (up to 10
              studies) are queried in parallel. Results are cached for a day.
            </li>
            <li>
              <strong>Rank.</strong> Each abstract is embedded once and stored; the closest 8 papers
              and 4 trials to your question are kept.
            </li>
            <li>
              <strong>Write.</strong> The model may only cite those numbered sources. Citations that
              don't match a source are removed before the answer is saved.
            </li>
          </ol>
        </Section>

        <Section title="Data sources" icon="book">
          <ul className="m-0 grid gap-2 p-0 sm:grid-cols-2">
            {SOURCES.map(([name, url, what]) => (
              <li key={name} className="px-panel flat list-none p-3 text-sm">
                <a href={url} target="_blank" rel="noopener noreferrer" className="font-semibold">
                  {name}
                </a>
                <div className="muted">{what}</div>
              </li>
            ))}
          </ul>
        </Section>

        <Section title="Privacy and limits" icon="lock">
          <ul className="m-0 space-y-2 pl-5">
            <li>
              Questions and uploaded text are sent to Google's Gemini API to generate answers. On
              Gemini's free tier, Google may use inputs to improve its products, so don't upload
              confidential or patient-identifiable data.
            </li>
            <li>Uploaded files are processed in memory and never stored; only extracted text is kept, inside that chat.</li>
            <li>Each account gets a daily number of AI requests ("coins") so the free service stays available to everyone.</li>
            <li>You can delete your account, and everything in it, from Settings.</li>
          </ul>
        </Section>

        <Section title="Not medical advice" icon="alert">
          <p className="m-0">
            Clintra summarises published research for scientists and students. It doesn't know you
            and can be wrong. Always check the cited sources, and talk to a clinician about any
            health decision.
          </p>
        </Section>

        <Section title="Credits" icon="users">
          <p className="m-0">
            Version 1 was built at a hackathon by Pranav Swami, Neha Sharma, Vedant Sankpal and
            Swadha Lonkar. Version 2 is a ground-up rebuild by Pranav Swami.
          </p>
        </Section>
      </main>
    </div>
  );
}
