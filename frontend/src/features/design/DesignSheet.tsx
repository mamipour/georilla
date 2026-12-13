import { Check, Pencil, Play, Plus, Sparkles, Trash2, X } from "lucide-react";
import { Badge } from "@/components/Badge";
import { Button } from "@/components/Button";

const SWATCHES: { group: string; items: [string, string][] }[] = [
  { group: "Neutral", items: [["Page", "--background"], ["Card", "--surface"], ["Soft", "--neutral-soft"], ["Border", "--border"], ["Secondary text", "--muted"], ["Text", "--foreground"]] },
  { group: "Action (blue: clickable only)", items: [["Primary", "--primary"], ["Pressed", "--primary-press"], ["Tint", "--primary-soft"]] },
  { group: "Status", items: [["Success", "--success"], ["Success tint", "--success-soft"], ["Warning", "--warning"], ["Warning tint", "--warning-soft"], ["Danger", "--destructive"], ["Danger tint", "--danger-soft"]] },
  { group: "Simulated (plum, dashed)", items: [["Simulated", "--simulated"], ["Simulated tint", "--simulated-soft"]] },
  { group: "Chart series (data only)", items: [["Series 1", "--series-1"], ["Series 2", "--series-2"], ["Series 3", "--series-3"]] },
];

function Section({ title, note, children }: { title: string; note?: string; children: React.ReactNode }) {
  return (
    <section className="panel grid gap-4 p-5">
      <div>
        <h2 className="text-base font-medium">{title}</h2>
        {note ? <p className="muted text-sm">{note}</p> : null}
      </div>
      {children}
    </section>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-2 sm:grid-cols-[150px_1fr] sm:items-center">
      <span className="muted text-xs">{label}</span>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </div>
  );
}

/** Every button, badge and colour role in one place, in the current theme. */
export function DesignSheet() {
  return (
    <div className="page">
      <div className="page-wide">
        <h1 className="page-title">Components</h1>
        <p className="muted text-sm">Buttons, badges and colours. Switch the theme in the menu to see dark mode.</p>

        <Section title="Colour roles" note="One job per colour. Blue means you can click it; plum and dashed mean simulated.">
          {SWATCHES.map((group) => (
            <div key={group.group} className="grid gap-2">
              <span className="text-[13px] font-medium">{group.group}</span>
              <div className="flex flex-wrap gap-3">
                {group.items.map(([name, token]) => (
                  <div key={token} className="grid w-[118px] gap-1">
                    <span className="h-12 rounded-lg border" style={{ background: `var(${token})` }} />
                    <span className="text-xs">{name}</span>
                    <code className="muted text-[11px]">{token}</code>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </Section>

        <Section title="Buttons" note="Primary once per section. Tinted for an action repeated on every row. Secondary beside a primary. Outline in toolbars. Ghost inside cards.">
          <Row label="Primary"><Button><Sparkles />Find questions and needs</Button><Button><Play />Start experiment</Button><Button disabled>Disabled</Button><Button busy><Sparkles />Finding…</Button></Row>
          <Row label="Tinted"><Button variant="tinted"><Check />Accept</Button><Button variant="tinted" size="sm"><Check />Accept</Button></Row>
          <Row label="Secondary"><Button variant="secondary"><X />Reject</Button><Button variant="secondary">Cancel</Button></Row>
          <Row label="Outline"><Button variant="outline"><Sparkles />Suggest from my site</Button><Button variant="outline"><Plus />Add offering</Button></Row>
          <Row label="Ghost"><Button variant="ghost" size="sm"><Pencil />Edit</Button><Button variant="ghost" size="sm"><Trash2 />Remove</Button><Button variant="ghost" size="icon-sm" aria-label="Edit"><Pencil /></Button></Row>
          <Row label="Danger"><Button variant="destructive" size="sm"><Trash2 />Confirm archive</Button><Button variant="destructive">Delete draft</Button></Row>
          <Row label="Link"><Button variant="link">See outcomes</Button></Row>
          <Row label="Together">
            <div className="flex gap-2"><Button><Check />Save</Button><Button variant="secondary">Cancel</Button></div>
            <span className="muted text-xs">·</span>
            <div className="flex gap-2"><Button variant="tinted" size="sm"><Check />Accept</Button><Button variant="secondary" size="sm"><X />Reject</Button></div>
          </Row>
        </Section>

        <Section title="Badges" note="Status: a dot and a word. Tag: neutral and square. Simulated: plum and dashed.">
          <Row label="Status">
            <Badge tone="success">Live</Badge><Badge tone="success">Supported: ship it</Badge><Badge tone="warning">Running</Badge>
            <Badge tone="warning">Checkpoint in 3 days</Badge><Badge tone="danger">Not supported</Badge><Badge tone="info">Draft</Badge><Badge>Finished</Badge>
          </Row>
          <Row label="Tag"><Badge kind="tag">From a need</Badge><Badge kind="tag">Indirect</Badge><Badge kind="tag">Suggested</Badge><Badge kind="tag">Engine search</Badge></Row>
          <Row label="Simulated"><Badge kind="simulated">Simulated</Badge><span className="text-sm">Effect <strong>+27.0 pts</strong> <Badge kind="simulated">Simulated</Badge></span></Row>
          <Row label="In a list">
            <div className="grid w-full gap-1 rounded-lg border p-3">
              <span className="text-sm">What breaks first in a home workshop?</span>
              <span className="flex flex-wrap items-center gap-1.5 text-xs"><Badge kind="tag">From a need</Badge><Badge kind="tag">Indirect</Badge><span className="muted">Need: Losing weekends to small repairs</span></span>
            </div>
          </Row>
        </Section>
      </div>
    </div>
  );
}
