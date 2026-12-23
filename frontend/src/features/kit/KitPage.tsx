import { MessageSquarePlus, RefreshCw, Search, Send, Trash2 } from "lucide-react";
import { useState, type ReactNode } from "react";

import { AGENTS } from "@/lib/agents";
import { cx } from "@/lib/cx";
import {
  AgentBadge,
  Badge,
  Button,
  Dialog,
  DialogClose,
  DialogContent,
  DialogTrigger,
  DrawerContent,
  EmptyState,
  Field,
  IconButton,
  Input,
  Kbd,
  NexoraMark,
  Notice,
  SegmentedControl,
  SkeletonText,
  Skeleton,
  StatusBadge,
  TBody,
  THead,
  Table,
  Td,
  Textarea,
  Th,
  ThemeSwitcher,
  Tr,
  useToast,
  type Status,
} from "@/ui";
import { Dottie, DOTTIE_MOODS, POSES, type DottieSize } from "@/ui/dottie";

type Layout = "single" | "compare";

/** Development page: every kit component, in one or both themes. The
 * app shell replaces it as the start page in F1 (it stays at /kit). */
export function KitPage() {
  const [layout, setLayout] = useState<Layout>("single");

  return (
    <div className="min-h-dvh">
      <header className="sticky top-0 z-10 border-b border-rule bg-bg/90 backdrop-blur">
        <div className="mx-auto flex max-w-[1240px] flex-wrap items-center gap-x-4 gap-y-3 px-4 py-3 sm:px-6">
          <NexoraMark />
          <span className="h-5 w-px bg-rule" aria-hidden="true" />
          <h1 className="text-ui font-semibold">Component kit</h1>
          <Badge tone="signal">Development</Badge>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <SegmentedControl
              label="Layout"
              value={layout}
              onChange={setLayout}
              options={[
                { value: "single", label: "One theme" },
                { value: "compare", label: "Light and dark" },
              ]}
            />
            {layout === "single" && <ThemeSwitcher compact />}
          </div>
        </div>
      </header>

      {layout === "single" ? (
        <main className="mx-auto max-w-[1240px] px-4 py-8 sm:px-6">
          <KitSections withOverlays />
        </main>
      ) : (
        <main className="grid lg:grid-cols-2">
          <div data-theme="light" className="px-4 py-8 sm:px-6">
            <KitSections />
          </div>
          <div data-theme="dark" className="px-4 py-8 sm:px-6">
            <KitSections />
          </div>
        </main>
      )}
    </div>
  );
}

function KitSections({ withOverlays = false }: { withOverlays?: boolean }) {
  return (
    <div className="flex flex-col gap-12">
      <ColourSection />
      <TypeSection />
      <ButtonSection />
      <FormSection />
      <BadgeSection />
      <NoticeSection />
      <TableSection />
      <StatesSection />
      <DottieSection />
      {withOverlays && <OverlaySection />}
    </div>
  );
}

function Section({
  title,
  note,
  children,
}: {
  title: string;
  note?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-col gap-1 border-b border-rule pb-3">
        <h2 className="text-title font-semibold">{title}</h2>
        {note && <p className="max-w-[68ch] text-ui text-ink-2">{note}</p>}
      </div>
      {children}
    </section>
  );
}

function Row({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cx("flex flex-wrap items-center gap-3", className)}>{children}</div>;
}

const swatches = [
  { name: "Brand", cls: "bg-brand", use: "Primary actions, selection" },
  { name: "Signal", cls: "bg-signal", use: "Live text, new items" },
  { name: "Ground", cls: "bg-bg", use: "App background" },
  { name: "Surface", cls: "bg-surface", use: "Panels, tables, cards" },
  { name: "Sunk", cls: "bg-sunk", use: "Rails, wells, hovers" },
  { name: "Rule", cls: "bg-rule", use: "Borders, table lines" },
  { name: "Ink", cls: "bg-ink", use: "Text" },
  { name: "Ink 3", cls: "bg-ink-3", use: "Labels, captions" },
];

const statusSwatches = [
  { name: "Good", cls: "bg-good", use: "Healthy, completed" },
  { name: "Attention", cls: "bg-attention", use: "Waiting on you, warnings" },
  { name: "Trouble", cls: "bg-trouble-fill", use: "Failed, denied" },
];

function Swatch({ name, cls, use }: { name: string; cls: string; use: string }) {
  return (
    <div className="overflow-hidden rounded-md border border-rule bg-surface">
      <div className={cx("h-12 border-b border-rule", cls)} />
      <div className="px-3 py-2">
        <p className="text-label font-medium">{name}</p>
        <p className="text-caption text-ink-3">{use}</p>
      </div>
    </div>
  );
}

function ColourSection() {
  return (
    <Section
      title="Colour"
      note="Colour carries meaning only. Status always comes with an icon and words; agent colours are for identity, never for status."
    >
      <div className="grid grid-cols-[repeat(auto-fill,minmax(140px,1fr))] gap-3">
        {swatches.map((s) => (
          <Swatch key={s.name} {...s} />
        ))}
      </div>
      <div className="grid grid-cols-[repeat(auto-fill,minmax(140px,1fr))] gap-3">
        {statusSwatches.map((s) => (
          <Swatch key={s.name} {...s} />
        ))}
      </div>
      <Row>
        {AGENTS.map((agent) => (
          <AgentBadge key={agent.id} agent={agent.id} />
        ))}
      </Row>
    </Section>
  );
}

function TypeSection() {
  const rows: Array<[string, string, string]> = [
    ["Display", "font-display text-display font-bold", "Q3 revenue, by branch"],
    ["Heading", "font-display text-heading font-semibold", "Kochi Main out-earned Chennai"],
    ["Title", "font-display text-title font-semibold", "Delete this conversation?"],
    ["Body", "text-body", "Answers read as text, with a comfortable measure and line height."],
    ["UI", "text-ui", "Buttons, inputs, navigation and table cells"],
    ["Label", "text-label font-medium text-ink-3", "Table headers and field labels"],
    ["Figures", "text-ui tabular-nums", "₹ 42,60,000 · 1,240 · 9.8 s"],
    ["Mono", "font-mono text-label text-ink-2", "req 7f3a2c91 · sales:read"],
  ];
  return (
    <Section
      title="Type"
      note="Inter Tight for headings, Inter for everything else, JetBrains Mono for ids."
    >
      <dl className="flex flex-col">
        {rows.map(([name, cls, sample]) => (
          <div
            key={name}
            className="grid grid-cols-1 gap-1 border-b border-rule py-3 sm:grid-cols-[120px_1fr] sm:gap-4"
          >
            <dt className="text-label text-ink-3">{name}</dt>
            <dd className={cx("m-0 min-w-0", cls)}>{sample}</dd>
          </div>
        ))}
      </dl>
    </Section>
  );
}

function ButtonSection() {
  return (
    <Section
      title="Buttons"
      note="One primary action per view. Loading keeps the label and disables the button."
    >
      <Row>
        <Button variant="primary" icon={<Send aria-hidden="true" className="size-4" />}>
          Ask
        </Button>
        <Button>Cancel</Button>
        <Button variant="ghost">Show details</Button>
        <Button variant="danger" icon={<Trash2 aria-hidden="true" className="size-4" />}>
          Delete
        </Button>
      </Row>
      <Row>
        <Button variant="primary" size="sm">
          Save
        </Button>
        <Button size="sm">Reset filters</Button>
        <Button variant="primary" loading>
          Signing in
        </Button>
        <Button disabled>Unavailable</Button>
        <IconButton label="Search" icon={<Search aria-hidden="true" className="size-4" />} />
        <IconButton
          label="New conversation"
          variant="secondary"
          icon={<MessageSquarePlus aria-hidden="true" className="size-4" />}
        />
        <span className="inline-flex items-center gap-1 text-label text-ink-3">
          Search <Kbd>Ctrl</Kbd> <Kbd>K</Kbd>
        </span>
      </Row>
    </Section>
  );
}

function FormSection() {
  return (
    <Section title="Fields" note="Labels above, help below, errors in words under the exact field.">
      <div className="grid max-w-3xl gap-5 sm:grid-cols-2">
        <Field label="Username or email">
          <Input autoComplete="username" placeholder="anika.s" />
        </Field>
        <Field label="Password" error="Incorrect username or password.">
          <Input type="password" defaultValue="hunter22" autoComplete="current-password" />
        </Field>
        <Field label="New password" hint="At least 12 characters.">
          <Input type="password" autoComplete="new-password" />
        </Field>
        <Field label="Branch" hint="Set by your administrator.">
          <Input defaultValue="Kochi Main Branch" disabled />
        </Field>
        <Field label="What was wrong with this answer?" aside="Optional" className="sm:col-span-2">
          <Textarea placeholder="The figures for Chennai look like last quarter’s." />
        </Field>
      </div>
    </Section>
  );
}

function BadgeSection() {
  return (
    <Section title="Badges">
      <Row>
        <Badge>sales:read</Badge>
        <Badge tone="brand">Parallel plan</Badge>
        <Badge tone="signal">Live</Badge>
      </Row>
      <Row>
        <StatusBadge status="good">Completed</StatusBadge>
        <StatusBadge status="running">Running</StatusBadge>
        <StatusBadge status="attention">Waiting for you</StatusBadge>
        <StatusBadge status="trouble">Failed</StatusBadge>
      </Row>
    </Section>
  );
}

function NoticeSection() {
  return (
    <Section title="Notices" note="Inline messages for the place where something happened.">
      <div className="flex max-w-3xl flex-col gap-3">
        <Notice title="Answers can take up to a minute">
          Several agents may need to look things up before NEXORA writes the answer.
        </Notice>
        <Notice tone="attention" title="Part of this answer is missing">
          The operations agent did not finish. The finance figures above are complete.
        </Notice>
        <Notice
          tone="trouble"
          title="The request did not finish within 600 seconds."
          requestId="7f3a2c91-4e0b-4b8e-9d2a-0c5e1f6a9b13"
          action={
            <Button size="sm" icon={<RefreshCw aria-hidden="true" className="size-3.5" />}>
              Retry
            </Button>
          }
        />
        <Notice tone="good" title="All components are healthy" />
      </div>
    </Section>
  );
}

const auditRows: Array<{
  time: string;
  user: string;
  action: string;
  status: Status;
  statusLabel: string;
  ms: number | null;
}> = [
  {
    time: "10:42:18",
    user: "anika.s",
    action: "chat",
    status: "good",
    statusLabel: "Success",
    ms: 21400,
  },
  {
    time: "10:39:02",
    user: "rahul.m",
    action: "access_denied",
    status: "trouble",
    statusLabel: "Denied",
    ms: null,
  },
  {
    time: "10:31:47",
    user: "anika.s",
    action: "data_read",
    status: "good",
    statusLabel: "Success",
    ms: 84,
  },
  {
    time: "10:12:09",
    user: "unknown",
    action: "login",
    status: "trouble",
    statusLabel: "Failure",
    ms: null,
  },
  {
    time: "09:58:33",
    user: "divya.k",
    action: "chat",
    status: "good",
    statusLabel: "Success",
    ms: 38900,
  },
];

function TableSection() {
  return (
    <Section
      title="Tables"
      note="Figures right-aligned in tabular numerals. Compact density for admin screens. Sample rows."
    >
      <Table density="compact" caption="Recent audit events (sample)">
        <THead>
          <Tr>
            <Th>Time</Th>
            <Th>User</Th>
            <Th>Action</Th>
            <Th>Status</Th>
            <Th numeric>Duration</Th>
          </Tr>
        </THead>
        <TBody>
          {auditRows.map((row) => (
            <Tr key={row.time} interactive>
              <Td className="font-mono text-label text-ink-2 tabular-nums">{row.time}</Td>
              <Td>{row.user}</Td>
              <Td className="font-mono text-label">{row.action}</Td>
              <Td>
                <StatusBadge status={row.status}>{row.statusLabel}</StatusBadge>
              </Td>
              <Td numeric className="text-ink-2">
                {row.ms === null
                  ? "–"
                  : row.ms >= 1000
                    ? `${(row.ms / 1000).toFixed(1)} s`
                    : `${row.ms} ms`}
              </Td>
            </Tr>
          ))}
        </TBody>
      </Table>
    </Section>
  );
}

function StatesSection() {
  return (
    <Section
      title="Loading and empty"
      note="Skeletons take the shape of what is coming; empty states say what to do next."
    >
      <div className="grid gap-4 md:grid-cols-2">
        <div
          aria-busy="true"
          className="flex flex-col gap-4 rounded-lg border border-rule bg-surface p-5"
        >
          <span className="sr-only">Loading conversation</span>
          <Skeleton className="h-4 w-2/3" />
          <SkeletonText lines={4} />
          <div className="flex gap-2">
            <Skeleton className="h-6 w-20 rounded-full" />
            <Skeleton className="h-6 w-24 rounded-full" />
          </div>
        </div>
        <div className="rounded-lg border border-rule bg-surface">
          <EmptyState
            icon={<Search aria-hidden="true" />}
            title="No events match these filters"
            description="Try a longer time range, or clear the user and action filters."
            action={<Button size="sm">Reset filters</Button>}
          />
        </div>
      </div>
    </Section>
  );
}

const dottieSizes: Array<[DottieSize, string]> = [
  ["dot", "Dot"],
  ["peek", "Peek"],
  ["perch", "Perch"],
  ["stage", "Stage"],
];

function DottieSection() {
  return (
    <Section
      title="Dottie"
      note="NEXORA’s character. She is decoration: whatever she acts out is also on the screen in words. She moves briefly, then stands still unless NEXORA is busy, and never celebrates beside pay, attendance or an employee’s record."
    >
      <ul className="grid grid-cols-[repeat(auto-fill,minmax(130px,1fr))] gap-x-3 gap-y-6">
        {DOTTIE_MOODS.map((mood) => (
          <li key={mood} className="flex flex-col items-center gap-2 text-label text-ink-2">
            <Dottie mood={mood} agents={AGENTS.map((agent) => agent.id)} />
            {POSES[mood].label}
          </li>
        ))}
      </ul>
      <ul className="grid grid-cols-2 items-end gap-6 sm:grid-cols-4">
        {dottieSizes.map(([size, name]) => (
          <li key={size} className="flex flex-col items-center gap-2 text-label text-ink-2">
            <Dottie size={size} />
            {name}
          </li>
        ))}
      </ul>
    </Section>
  );
}

function OverlaySection() {
  const toast = useToast();
  return (
    <Section
      title="Overlays"
      note="Dialogs confirm, drawers show details beside a list, toasts confirm quietly."
    >
      <Row>
        <Dialog>
          <DialogTrigger asChild>
            <Button variant="danger" icon={<Trash2 aria-hidden="true" className="size-4" />}>
              Delete conversation
            </Button>
          </DialogTrigger>
          <DialogContent
            title="Delete this conversation?"
            description="Its messages and ratings are removed for good. This cannot be undone."
            footer={
              <>
                <DialogClose asChild>
                  <Button>Keep it</Button>
                </DialogClose>
                <DialogClose asChild>
                  <Button variant="primary">Delete</Button>
                </DialogClose>
              </>
            }
          />
        </Dialog>

        <Dialog>
          <DialogTrigger asChild>
            <Button>Open audit event</Button>
          </DialogTrigger>
          <DrawerContent title="chat · Success" description="10:42:18 · anika.s (sample)">
            <dl className="grid grid-cols-[120px_1fr] gap-x-4 gap-y-3 text-ui">
              <dt className="text-ink-3">Strategy</dt>
              <dd className="m-0">parallel</dd>
              <dt className="text-ink-3">Agents</dt>
              <dd className="m-0 flex flex-wrap gap-2">
                <AgentBadge agent="sales" />
                <AgentBadge agent="inventory" />
              </dd>
              <dt className="text-ink-3">Duration</dt>
              <dd className="m-0 tabular-nums">21.4 s</dd>
              <dt className="text-ink-3">Request</dt>
              <dd className="m-0 font-mono text-label break-all">7f3a2c91-4e0b-4b8e-9d2a</dd>
            </dl>
          </DrawerContent>
        </Dialog>

        <Button onClick={() => toast({ tone: "good", title: "Thanks, your rating was saved" })}>
          Show success toast
        </Button>
        <Button
          onClick={() =>
            toast({
              tone: "trouble",
              title: "Couldn’t save your rating",
              description: "Check your connection and try again.",
            })
          }
        >
          Show error toast
        </Button>
      </Row>
    </Section>
  );
}
