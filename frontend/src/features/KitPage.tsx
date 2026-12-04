import { useState } from "react";
import { ThemeToggle } from "../components/ThemeToggle";
import {
  Badge,
  Button,
  Field,
  Icon,
  Marquee,
  Mascot,
  Modal,
  Panel,
  ProgressBar,
  Tabs,
  useToast,
  type IconName,
  type Stage,
} from "../components/pixel";
import { ICONS } from "../components/pixel/icons";

/** Development-only showcase of every pixel component (route: /kit). */
export default function KitPage() {
  const [tab, setTab] = useState<"research" | "hypothesis" | "data">("research");
  const [open, setOpen] = useState(false);
  const [stage, setStage] = useState<Stage>("searching");
  const { toast } = useToast();

  return (
    <div className="page-enter mx-auto max-w-5xl space-y-8 p-6">
      <header className="flex items-center justify-between">
        <h1 className="text-4xl">Pixel kit</h1>
        <ThemeToggle />
      </header>

      <Marquee items={["PubMed", "ClinicalTrials.gov", "PubChem", "RCSB PDB", "AlphaFold"]} />

      <Panel title="Buttons" icon="bolt" bodyClassName="flex flex-wrap gap-3 p-4">
        <Button>Default</Button>
        <Button variant="sun" icon="send">
          Ask
        </Button>
        <Button variant="solid" icon="plus">
          New chat
        </Button>
        <Button variant="ghost" icon="cog">
          Ghost
        </Button>
        <Button variant="danger" icon="trash">
          Delete
        </Button>
        <Button busy>Saving</Button>
        <Button size="sm" icon="download">
          Small
        </Button>
        <Button size="lg" variant="sun">
          Press start
        </Button>
      </Panel>

      <div className="grid gap-6 md:grid-cols-2">
        <Panel title="Mascot moods" icon="flask" bodyClassName="flex justify-around p-4">
          {(["idle", "thinking", "found", "error"] as const).map((m) => (
            <div key={m} className="text-center">
              <Mascot mood={m} size={80} />
              <div className="eyebrow mt-2">{m}</div>
            </div>
          ))}
        </Panel>
        <Panel title="Progress" icon="chart" bodyClassName="space-y-3 p-4">
          <ProgressBar stage={stage} />
          <div className="flex flex-wrap gap-2">
            {(["planning", "searching", "ranking", "writing", "done"] as Stage[]).map((s) => (
              <Button key={s} size="sm" onClick={() => setStage(s)}>
                {s}
              </Button>
            ))}
          </div>
          <p className="px-cursor m-0">Streaming text</p>
        </Panel>
      </div>

      <Panel title="Inputs and tabs" icon="edit" bodyClassName="space-y-4 p-4">
        <Tabs
          label="Mode"
          value={tab}
          onChange={setTab}
          items={[
            { value: "research", label: "Research", icon: "book" },
            { value: "hypothesis", label: "Hypothesis", icon: "spark" },
            { value: "data", label: "Data", icon: "molecule" },
          ]}
        />
        <Field label="Email" placeholder="you@lab.org" />
        <Field label="Password" type="password" error="Use at least 10 characters." />
        <div className="flex flex-wrap gap-2">
          <Badge>Default</Badge>
          <Badge tone="sun">Sun</Badge>
          <Badge tone="cyan" icon="book">
            Paper
          </Badge>
          <Badge tone="lime">Recruiting</Badge>
          <Badge tone="lavender">Hypothesis</Badge>
          <Badge tone="red">Failed</Badge>
          <Badge tone="solid">Solid</Badge>
        </div>
      </Panel>

      <Panel title="Icons" icon="spark" bodyClassName="grid grid-cols-6 gap-4 p-4 sm:grid-cols-9">
        {(Object.keys(ICONS) as IconName[]).map((name) => (
          <div key={name} className="flex flex-col items-center gap-1 text-xs">
            <Icon name={name} size={24} />
            <span className="muted">{name}</span>
          </div>
        ))}
      </Panel>

      <div className="flex gap-3">
        <Button onClick={() => setOpen(true)}>Open modal</Button>
        <Button onClick={() => toast("Saved to workspace", "success")}>Toast</Button>
        <Button onClick={() => toast("PubMed is unavailable", "error")}>Error toast</Button>
      </div>
      <Modal
        open={open}
        title="Share answer"
        icon="share"
        onClose={() => setOpen(false)}
        footer={
          <>
            <Button onClick={() => setOpen(false)}>Cancel</Button>
            <Button variant="sun">Share</Button>
          </>
        }
      >
        <Field label="Note" placeholder="Why it matters" />
      </Modal>
    </div>
  );
}
