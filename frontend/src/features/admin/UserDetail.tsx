import { Ban, KeyRound, LockKeyholeOpen, LogOut, Mail, Pencil, Power } from "lucide-react";
import { useId, useState, type ReactNode } from "react";

import { roleLabel } from "@/features/auth/permissions";
import { useUser } from "@/features/auth/useSession";
import { toApiError } from "@/lib/api/errors";
import {
  Button,
  Dialog,
  DialogClose,
  DialogContent,
  DialogTrigger,
  Field,
  Input,
  Notice,
  Select,
  Skeleton,
  useToast,
} from "@/ui";

import { PersonStatusBadge } from "./UsersPage";
import {
  LEVEL_HINTS,
  NO_ROLE,
  coverage,
  displayName,
  formatDate,
  statusDetail,
  useAccessOptions,
  usePersonAction,
  useSetAccess,
  useSetEmail,
  useSetRole,
  type AccessLevel,
  type AccessOptions,
  type Person,
} from "./users";

export function UserDetail({ person }: { person: Person }) {
  const me = useUser();
  const isSelf = me.user_id === String(person.user_id);

  return (
    <div className="flex flex-col">
      <SignInSection person={person} isSelf={isSelf} />
      <EmailSection person={person} isSelf={isSelf} />
      <RoleSection person={person} isSelf={isSelf} />
      <AccessSection person={person} isSelf={isSelf} />
      <Section title="From the employee record">
        <dl className="grid grid-cols-[8rem_1fr] gap-x-4 gap-y-2 text-ui">
          <Row label="Department">{person.department ?? "Not set"}</Row>
          <Row label="Home branch">{person.branch?.name ?? "Not set"}</Row>
          <Row label="User id">
            <span className="font-mono text-caption">{person.user_id}</span>
          </Row>
        </dl>
      </Section>
    </div>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="border-b border-rule py-6 first:pt-1 last:border-b-0">
      <h3 id={id} className="mb-4 text-lead font-semibold text-ink">
        {title}
      </h3>
      {children}
    </section>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <dt className="text-ink-3">{label}</dt>
      <dd className="min-w-0 break-words text-ink">{children}</dd>
    </>
  );
}

// --- Sign-in ----------------------------------------------------------------

const EXPLAIN: Record<Person["status"], string> = {
  active: "Can sign in with their password.",
  invited:
    "An invitation is waiting in their inbox. They can sign in once they choose a password from it.",
  no_login: "Has no NEXORA sign-in yet. Send an invitation: they choose their own password.",
  locked: "Too many wrong passwords. It unlocks by itself, or unlock it now.",
  disabled: "Sign-in is turned off. Their sessions ended and open links were cancelled.",
  left: "HR recorded that they left the company, so they can’t sign in or be invited. If they come back, HR updates their record first.",
};

function SignInSection({ person, isSelf }: { person: Person; isSelf: boolean }) {
  const action = usePersonAction();
  const toast = useToast();
  const [pending, setPending] = useState<string | null>(null);
  const name = displayName(person.username);
  const needsRole = person.role === NO_ROLE && person.status === "no_login";

  async function run(
    kind: Parameters<typeof action.mutateAsync>[0]["action"],
    success: (result: unknown) => string,
  ) {
    setPending(kind);
    try {
      const result = await action.mutateAsync({ userId: person.user_id, action: kind });
      toast({ tone: "good", title: success(result) });
    } catch (error) {
      const apiError = toApiError(error);
      toast({
        tone: "trouble",
        title: apiError.status === 503 ? "Email isn’t set up" : "That didn’t work",
        description: apiError.message,
      });
    } finally {
      setPending(null);
    }
  }

  const sent = (result: unknown) => (result as { detail: string }).detail;
  const busy = (kind: string) => pending === kind;

  return (
    <Section title="Sign-in">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <PersonStatusBadge status={person.status} />
        <span className="text-label text-ink-3">{statusDetail(person)}</span>
      </div>
      <p className="mt-3 text-ui text-ink-2">
        {needsRole
          ? "New here, with no access yet. Choose their role below, then send an invitation."
          : EXPLAIN[person.status]}
      </p>

      {(person.status === "active" || person.status === "locked") && (
        <dl className="mt-4 grid grid-cols-[8rem_1fr] gap-x-4 gap-y-2 text-ui">
          <Row label="Password set">
            {person.password_changed_at ? formatDate(person.password_changed_at) : "—"}
          </Row>
          <Row label="Open sessions">
            <span className="tabular-nums">{person.active_sessions}</span>
          </Row>
        </dl>
      )}

      <div className="mt-5 flex flex-wrap gap-2">
        {(person.status === "no_login" || person.status === "invited") && (
          <Button
            variant="primary"
            icon={<Mail aria-hidden="true" className="size-4" />}
            loading={busy("invite")}
            disabled={needsRole}
            onClick={() => void run("invite", sent)}
          >
            {person.status === "invited" ? "Resend invitation" : "Send invitation"}
          </Button>
        )}
        {person.status === "locked" && (
          <Button
            variant="primary"
            icon={<LockKeyholeOpen aria-hidden="true" className="size-4" />}
            loading={busy("unlock")}
            onClick={() => void run("unlock", () => `${name} can sign in again.`)}
          >
            Unlock
          </Button>
        )}
        {person.status === "disabled" && (
          <Button
            variant="primary"
            icon={<Power aria-hidden="true" className="size-4" />}
            loading={busy("enable")}
            onClick={() => void run("enable", () => `Sign-in is on for ${name}.`)}
          >
            Enable sign-in
          </Button>
        )}
        {(person.status === "active" || person.status === "locked") && (
          <Button
            icon={<KeyRound aria-hidden="true" className="size-4" />}
            loading={busy("reset-link")}
            onClick={() => void run("reset-link", sent)}
          >
            Send reset link
          </Button>
        )}
        {person.active_sessions > 0 && (
          <Confirm
            trigger={
              <Button icon={<LogOut aria-hidden="true" className="size-4" />}>
                Sign out everywhere
              </Button>
            }
            title={`Sign ${name} out everywhere?`}
            description={`This ends their ${person.active_sessions === 1 ? "session" : `${person.active_sessions} sessions`} on every device. Their password stays the same.`}
            confirm="Sign out everywhere"
            loading={busy("sign-out")}
            onConfirm={() =>
              run("sign-out", (result) => {
                const ended = (result as { sessions_ended: number }).sessions_ended;
                return `Ended ${ended} ${ended === 1 ? "session" : "sessions"} for ${name}.`;
              })
            }
          />
        )}
        {(person.status === "active" ||
          person.status === "invited" ||
          person.status === "locked") &&
          !isSelf && (
            <Confirm
              trigger={
                <Button variant="danger" icon={<Ban aria-hidden="true" className="size-4" />}>
                  Disable sign-in
                </Button>
              }
              title={`Disable sign-in for ${name}?`}
              description="They’re signed out on every device and can’t sign in until you enable it again. Open invitations and reset links stop working. Nothing else about them changes."
              confirm="Disable sign-in"
              danger
              loading={busy("disable")}
              onConfirm={() => run("disable", () => `Sign-in is off for ${name}.`)}
            />
          )}
      </div>
      {isSelf && (
        <p className="mt-3 text-label text-ink-3">
          This is your account. Another administrator can disable it or change its access.
        </p>
      )}
    </Section>
  );
}

function Confirm({
  trigger,
  title,
  description,
  confirm,
  danger,
  loading,
  onConfirm,
}: {
  trigger: ReactNode;
  title: string;
  description: string;
  confirm: string;
  danger?: boolean;
  loading: boolean;
  onConfirm: () => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>{trigger}</DialogTrigger>
      <DialogContent
        title={title}
        description={description}
        footer={
          <>
            <DialogClose asChild>
              <Button>Cancel</Button>
            </DialogClose>
            <Button
              variant={danger ? "danger" : "primary"}
              loading={loading}
              onClick={() => void onConfirm().then(() => setOpen(false))}
            >
              {confirm}
            </Button>
          </>
        }
      />
    </Dialog>
  );
}

// --- Email and role ---------------------------------------------------------

function EmailSection({ person, isSelf }: { person: Person; isSelf: boolean }) {
  const [editing, setEditing] = useState(false);
  const fixed = isSelf || person.status === "left";

  return (
    <Section title="Email">
      {editing ? (
        <EmailEditor person={person} onDone={() => setEditing(false)} />
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="min-w-0 break-all text-ui text-ink">{person.email}</span>
          {!fixed && (
            <Button
              size="sm"
              icon={<Pencil aria-hidden="true" className="size-3.5" />}
              onClick={() => setEditing(true)}
            >
              Edit email
            </Button>
          )}
        </div>
      )}
      {isSelf && (
        <p className="mt-2 text-label text-ink-3">Another administrator can change your email.</p>
      )}
    </Section>
  );
}

function EmailEditor({ person, onDone }: { person: Person; onDone: () => void }) {
  const [email, setEmail] = useState(person.email);
  const [error, setError] = useState<string | null>(null);
  const setPersonEmail = useSetEmail();
  const toast = useToast();
  const hasPassword = person.status !== "no_login" && person.status !== "invited";

  async function save() {
    setError(null);
    try {
      await setPersonEmail.mutateAsync({ userId: person.user_id, email: email.trim() });
      toast({
        tone: "good",
        title: `Email saved for ${displayName(person.username)}.`,
        description:
          person.status === "invited"
            ? "Their earlier invitation stopped working. Send a new one."
            : undefined,
      });
      onDone();
    } catch (failure) {
      setError(toApiError(failure).message);
    }
  }

  return (
    <form
      noValidate
      className="flex flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <Field
        label="Email address"
        error={error}
        hint={
          hasPassword
            ? "Password resets go here. We’ll tell them at the old address."
            : "Their invitation goes here."
        }
      >
        <Input
          type="email"
          autoComplete="off"
          autoFocus
          maxLength={120}
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
      </Field>
      <div className="flex gap-2">
        <Button
          type="submit"
          variant="primary"
          loading={setPersonEmail.isPending}
          disabled={!email.trim() || email.trim() === person.email}
        >
          Save email
        </Button>
        <Button onClick={onDone}>Cancel</Button>
      </div>
    </form>
  );
}

function RoleSection({ person, isSelf }: { person: Person; isSelf: boolean }) {
  const options = useAccessOptions();
  const fixed = isSelf || person.status === "left";

  return (
    <Section title="Role">
      {fixed ? (
        <p className="text-ui text-ink">
          {roleLabel(person.role)}
          {isSelf && (
            <span className="mt-1 block text-label text-ink-3">
              Another administrator can change your role.
            </span>
          )}
        </p>
      ) : options.isPending ? (
        <Skeleton className="h-16" />
      ) : options.isError ? (
        <Notice tone="trouble" title="Roles didn’t load">
          {options.error.message}
        </Notice>
      ) : (
        <RoleEditor key={person.role} person={person} roles={options.data.roles} />
      )}
    </Section>
  );
}

function RoleEditor({ person, roles }: { person: Person; roles: string[] }) {
  const isNew = person.role === NO_ROLE;
  const [role, setRole] = useState(isNew ? (person.suggested_role ?? "") : person.role);
  const [error, setError] = useState<string | null>(null);
  const setPersonRole = useSetRole();
  const toast = useToast();

  async function save() {
    setError(null);
    try {
      await setPersonRole.mutateAsync({ userId: person.user_id, role });
      toast({
        tone: "good",
        title: `${displayName(person.username)}’s role is now ${roleLabel(role)}.`,
        description: isNew ? "You can invite them now." : "It applies from their next request.",
      });
    } catch (failure) {
      setError(toApiError(failure).message);
    }
  }

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <Field
        label="What they can do"
        error={error}
        hint={
          role === "admin"
            ? "Administrators see every branch’s data and manage everyone’s access."
            : isNew && person.suggested_role
              ? `Suggested for the ${person.department} department.`
              : "Decides which agents and data they can use."
        }
      >
        <Select value={role} onChange={(event) => setRole(event.target.value)}>
          {!roles.includes(role) && <option value={role}>Choose a role</option>}
          {roles.map((code) => (
            <option key={code} value={code}>
              {roleLabel(code)}
            </option>
          ))}
        </Select>
      </Field>
      <div>
        <Button
          type="submit"
          variant={isNew ? "primary" : "secondary"}
          loading={setPersonRole.isPending}
          disabled={!roles.includes(role) || role === person.role}
        >
          Save role
        </Button>
      </div>
    </form>
  );
}

// --- Access -----------------------------------------------------------------

interface Draft {
  level: AccessLevel;
  regionId: number | null;
  branchIds: number[];
}

function draftOf(person: Person): Draft {
  const { access } = person;
  return {
    level: access.level,
    regionId: access.region_id,
    // Only assignments, not the home branch a default level falls back to.
    branchIds:
      !access.is_default && (access.level === "employee" || access.level === "branch_manager")
        ? access.branches.map((branch) => branch.id)
        : [],
  };
}

function same(a: Draft, b: Draft): boolean {
  return (
    a.level === b.level &&
    a.regionId === b.regionId &&
    [...a.branchIds].sort().join() === [...b.branchIds].sort().join()
  );
}

function AccessSection({ person, isSelf }: { person: Person; isSelf: boolean }) {
  const options = useAccessOptions();

  return (
    <Section title="Branch access">
      <p className="text-ui text-ink">
        <span className="font-medium">{person.access.level_label}</span>
        <span className="text-ink-3">
          {" "}
          · {coverage(person.access)}
          {person.access.is_default && " · default for the role"}
        </span>
      </p>
      {!person.access.all_branches && person.access.branches.length > 1 && (
        <p className="mt-1 text-label text-ink-3">
          {person.access.branches.map((branch) => branch.name).join(", ")}
        </p>
      )}

      <div className="mt-5">
        {isSelf ? (
          <p className="text-label text-ink-3">
            You can’t change your own access, so you can’t lock yourself out by mistake.
          </p>
        ) : options.isPending ? (
          <Skeleton className="h-24" />
        ) : options.isError ? (
          <Notice tone="trouble" title="Access options didn’t load">
            {options.error.message}
          </Notice>
        ) : (
          // Keyed by the saved access, so the form starts again after a save.
          <AccessEditor
            key={JSON.stringify(draftOf(person))}
            person={person}
            options={options.data}
          />
        )}
      </div>
    </Section>
  );
}

function AccessEditor({ person, options }: { person: Person; options: AccessOptions }) {
  const saved = draftOf(person);
  const [draft, setDraft] = useState<Draft>(saved);
  const [error, setError] = useState<string | null>(null);
  const setAccess = useSetAccess();
  const toast = useToast();
  const name = displayName(person.username);
  const region = options.regions.find((r) => r.id === draft.regionId);
  const branchName = (id: number) =>
    options.branches.find((b) => b.id === id)?.name ?? `Branch ${id}`;
  const home = person.branch?.name ?? "their own branch";
  const needsRegion = draft.level === "regional_manager" && draft.regionId === null;

  function change(level: AccessLevel) {
    setError(null);
    setDraft({
      level,
      regionId: level === "regional_manager" ? (draft.regionId ?? null) : null,
      branchIds:
        level === "employee"
          ? draft.branchIds
          : level === "branch_manager"
            ? draft.branchIds.slice(0, 1)
            : [],
    });
  }

  async function save(reset = false) {
    setError(null);
    try {
      await setAccess.mutateAsync({
        userId: person.user_id,
        access: reset
          ? null
          : { level: draft.level, region_id: draft.regionId, branch_ids: draft.branchIds },
      });
      toast({
        tone: "good",
        title: reset ? `${name} is back to the default access.` : `Access saved for ${name}.`,
        description: "It applies from their next request.",
      });
    } catch (failure) {
      setError(toApiError(failure).message);
    }
  }

  return (
    <form
      className="flex flex-col gap-5"
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <Field label="Level" hint={LEVEL_HINTS[draft.level]}>
        <Select value={draft.level} onChange={(event) => change(event.target.value as AccessLevel)}>
          {options.levels.map((level) => (
            <option key={level.id} value={level.id}>
              {level.label}
            </option>
          ))}
        </Select>
      </Field>

      {draft.level === "regional_manager" && (
        <Field
          label="Region"
          hint={
            region ? region.branch_ids.map(branchName).join(", ") : "Pick the region they manage."
          }
        >
          <Select
            value={draft.regionId ?? ""}
            onChange={(event) =>
              setDraft({
                ...draft,
                regionId: event.target.value ? Number(event.target.value) : null,
              })
            }
          >
            <option value="">Choose a region</option>
            {options.regions.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name}
              </option>
            ))}
          </Select>
        </Field>
      )}

      {draft.level === "branch_manager" && (
        <Field label="Branch">
          <Select
            value={draft.branchIds[0] ?? ""}
            onChange={(event) =>
              setDraft({
                ...draft,
                branchIds: event.target.value ? [Number(event.target.value)] : [],
              })
            }
          >
            <option value="">Their own branch ({home})</option>
            {options.branches.map((branch) => (
              <option key={branch.id} value={branch.id}>
                {branch.name}
              </option>
            ))}
          </Select>
        </Field>
      )}

      {draft.level === "employee" && (
        <fieldset>
          <legend className="text-label font-medium text-ink">Branches</legend>
          <p className="mt-0.5 text-label text-ink-3">None ticked: their own branch ({home}).</p>
          <div className="mt-2 grid grid-cols-1 gap-1 sm:grid-cols-2">
            {options.branches.map((branch) => (
              <label
                key={branch.id}
                className="flex cursor-pointer items-center gap-2 rounded-sm px-1 py-1 text-ui text-ink hover:bg-sunk"
              >
                <input
                  type="checkbox"
                  className="size-4 accent-brand"
                  checked={draft.branchIds.includes(branch.id)}
                  onChange={(event) =>
                    setDraft({
                      ...draft,
                      branchIds: event.target.checked
                        ? [...draft.branchIds, branch.id]
                        : draft.branchIds.filter((id) => id !== branch.id),
                    })
                  }
                />
                {branch.name}
              </label>
            ))}
          </div>
        </fieldset>
      )}

      {error && (
        <Notice tone="trouble" title="Access wasn’t saved">
          {error}
        </Notice>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="submit"
          variant="primary"
          disabled={same(draft, saved) || needsRegion}
          loading={setAccess.isPending && setAccess.variables?.access !== null}
        >
          Save access
        </Button>
        {!person.access.is_default && (
          <Button
            type="button"
            variant="ghost"
            loading={setAccess.isPending && setAccess.variables?.access === null}
            onClick={() => void save(true)}
          >
            Reset to default
          </Button>
        )}
        {!same(draft, saved) && (
          <Button type="button" variant="ghost" onClick={() => setDraft(saved)}>
            Undo changes
          </Button>
        )}
      </div>
    </form>
  );
}
