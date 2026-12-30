import { Link, useNavigate, useRouterState } from "@tanstack/react-router";
import {
  Ban,
  CircleCheck,
  CircleDashed,
  DoorOpen,
  LockKeyhole,
  Mail,
  Search,
  UsersRound,
} from "lucide-react";
import type { MouseEvent, ReactNode } from "react";

import { cx } from "@/lib/cx";
import {
  Badge,
  Button,
  Dialog,
  DrawerContent,
  EmptyState,
  Field,
  Input,
  Notice,
  Page,
  PageHeader,
  Select,
  Skeleton,
  TBody,
  THead,
  Table,
  Td,
  Th,
  Tr,
  type BadgeTone,
} from "@/ui";

import { roleLabel } from "@/features/auth/permissions";

import { UserDetail } from "./UserDetail";
import {
  STATUSES,
  STATUS_LABELS,
  countByStatus,
  coverage,
  displayName,
  hasFilters,
  matches,
  roleOptions,
  statusDetail,
  usePeople,
  useAccessOptions,
  usersSearch,
  type Person,
  type PersonStatus,
  type UsersSearch,
} from "./users";

const STATUS_LOOK: Record<PersonStatus, { tone: BadgeTone; icon: ReactNode }> = {
  active: { tone: "good", icon: <CircleCheck aria-hidden="true" className="size-3.5" /> },
  invited: { tone: "brand", icon: <Mail aria-hidden="true" className="size-3.5" /> },
  no_login: { tone: "neutral", icon: <CircleDashed aria-hidden="true" className="size-3.5" /> },
  locked: { tone: "attention", icon: <LockKeyhole aria-hidden="true" className="size-3.5" /> },
  disabled: { tone: "neutral", icon: <Ban aria-hidden="true" className="size-3.5" /> },
  left: { tone: "neutral", icon: <DoorOpen aria-hidden="true" className="size-3.5" /> },
};

/** A person's sign-in state, never colour alone: an icon and the word. */
export function PersonStatusBadge({ status }: { status: PersonStatus }) {
  const look = STATUS_LOOK[status];
  return (
    <Badge tone={look.tone} icon={look.icon}>
      {STATUS_LABELS[status]}
    </Badge>
  );
}

function compact(search: UsersSearch): UsersSearch {
  return Object.fromEntries(
    Object.entries(search).filter(([, value]) => value !== undefined),
  ) as UsersSearch;
}

export function UsersPage() {
  const search = usersSearch.parse(useRouterState({ select: (state) => state.location.search }));
  const navigate = useNavigate();
  const people = usePeople();
  const options = useAccessOptions();
  const everyone = people.data ?? [];
  const shown = everyone.filter((person) => matches(person, search));
  const counts = countByStatus(everyone);
  const open =
    search.person === undefined ? undefined : everyone.find((p) => p.user_id === search.person);

  function update(changes: Partial<UsersSearch>, options: { replace?: boolean } = {}) {
    void navigate({ to: "/admin/users", search: compact({ ...search, ...changes }), ...options });
  }
  // Typing in the search box replaces the address instead of adding a
  // history entry per letter.
  const setFilter = (changes: Partial<UsersSearch>, replace = false) =>
    update({ ...changes, person: undefined }, { replace });

  return (
    <Page title="Users" width="wide">
      <PageHeader
        eyebrow="Admin"
        title="Users"
        description="Everyone in the company ERP. Invite people to NEXORA, look after their sign-in, and set their role and which branches they can see."
      />

      <div
        className="mt-8 flex flex-wrap gap-2"
        role="group"
        aria-label="Show people by sign-in status"
      >
        <StatusTab
          label="Everyone"
          count={everyone.length}
          active={!search.status}
          loading={people.isPending}
          onClick={() => setFilter({ status: undefined })}
        />
        {STATUSES.map((status) => (
          <StatusTab
            key={status}
            label={STATUS_LABELS[status]}
            count={counts[status]}
            active={search.status === status}
            loading={people.isPending}
            onClick={() => setFilter({ status: search.status === status ? undefined : status })}
          />
        ))}
      </div>

      <div
        className="mt-5 grid grid-cols-2 items-end gap-3 sm:flex sm:flex-wrap"
        role="group"
        aria-label="Filters"
      >
        <Field label="Search" className="col-span-2 sm:w-72">
          <div className="relative">
            <Search
              aria-hidden="true"
              className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-3"
            />
            <Input
              type="search"
              placeholder="Name, username or email"
              className="pl-9"
              value={search.q ?? ""}
              onChange={(event) => setFilter({ q: event.target.value || undefined }, true)}
            />
          </div>
        </Field>
        <Field label="Role" className="sm:w-44">
          <Select
            value={search.role ?? ""}
            onChange={(event) => setFilter({ role: event.target.value || undefined })}
          >
            <option value="">Every role</option>
            {roleOptions(everyone).map((role) => (
              <option key={role.value} value={role.value}>
                {role.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Home branch" className="sm:w-48">
          <Select
            value={search.branch ?? ""}
            onChange={(event) =>
              setFilter({ branch: event.target.value ? Number(event.target.value) : undefined })
            }
          >
            <option value="">Every branch</option>
            {options.data?.branches.map((branch) => (
              <option key={branch.id} value={branch.id}>
                {branch.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Access" className="sm:w-48">
          <Select
            value={search.level ?? ""}
            onChange={(event) => setFilter({ level: event.target.value || undefined })}
          >
            <option value="">Any level</option>
            {options.data?.levels.map((level) => (
              <option key={level.id} value={level.id}>
                {level.label}
              </option>
            ))}
          </Select>
        </Field>
        {hasFilters(search) && (
          <Button
            variant="ghost"
            size="sm"
            className="mb-0.5 justify-self-start"
            onClick={() => void navigate({ to: "/admin/users" })}
          >
            Clear filters
          </Button>
        )}
      </div>

      <div className="mt-5">
        {people.isPending ? (
          <LoadingTable />
        ) : people.isError ? (
          <Notice
            tone="trouble"
            title="People didn’t load"
            requestId={people.error.requestId}
            action={
              <Button size="sm" onClick={() => void people.refetch()}>
                Try again
              </Button>
            }
          >
            {people.error.message}
          </Notice>
        ) : shown.length === 0 ? (
          <EmptyState
            className="rounded-lg border border-dashed border-rule-strong"
            icon={<UsersRound aria-hidden="true" />}
            title={hasFilters(search) ? "No one matches these filters" : "No people in the ERP"}
            description={
              hasFilters(search)
                ? "Try another status, or clear the search."
                : "People appear here when HR adds them as employees."
            }
            action={
              hasFilters(search) && (
                <Button onClick={() => void navigate({ to: "/admin/users" })}>Clear filters</Button>
              )
            }
          />
        ) : (
          <>
            <PeopleTable
              people={shown}
              search={search}
              selected={search.person}
              onOpen={(id) => update({ person: id })}
            />
            <p className="mt-4 text-label text-ink-3" aria-live="polite">
              {shown.length === everyone.length
                ? `${everyone.length} people`
                : `${shown.length} of ${everyone.length} people`}
            </p>
          </>
        )}
      </div>

      <Dialog
        open={search.person !== undefined}
        onOpenChange={(isOpen) => {
          if (!isOpen) update({ person: undefined }, { replace: true });
        }}
      >
        <DrawerContent
          width="lg"
          title={open ? displayName(open.username) : "Person"}
          description={open ? `${open.username} · ${open.email}` : undefined}
        >
          {open ? (
            <UserDetail person={open} />
          ) : people.isPending ? (
            <Skeleton className="h-40" />
          ) : (
            <Notice tone="attention" title="This person isn’t in the list">
              They may have been removed from the ERP. Close this panel and search again.
            </Notice>
          )}
        </DrawerContent>
      </Dialog>
    </Page>
  );
}

function StatusTab({
  label,
  count,
  active,
  loading,
  onClick,
}: {
  label: string;
  count: number;
  active: boolean;
  loading: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={cx(
        "inline-flex h-8 items-center gap-2 rounded-full border px-3 text-label transition-colors duration-150 pointer-coarse:h-10",
        active
          ? "border-brand bg-brand-soft font-medium text-ink"
          : "border-rule bg-surface text-ink-2 hover:border-rule-strong hover:text-ink",
      )}
    >
      {label}
      <span className={cx("tabular-nums", active ? "text-ink-2" : "text-ink-3")}>
        {loading ? "–" : count}
      </span>
    </button>
  );
}

function PeopleTable({
  people,
  search,
  selected,
  onOpen,
}: {
  people: Person[];
  search: UsersSearch;
  selected: number | undefined;
  onOpen: (id: number) => void;
}) {
  // A click anywhere on a row opens it; the name is a real link, for the
  // keyboard and for opening a person in a new tab.
  function openRow(event: MouseEvent<HTMLTableRowElement>, id: number) {
    if ((event.target as HTMLElement).closest("a, button")) return;
    onOpen(id);
  }

  return (
    <Table density="compact" caption="People, by username">
      <THead>
        <Tr>
          <Th>Person</Th>
          <Th className="hidden w-40 lg:table-cell">Role</Th>
          <Th className="hidden w-48 md:table-cell">Access</Th>
          <Th className="w-32 sm:w-56">Sign-in</Th>
        </Tr>
      </THead>
      <TBody>
        {people.map((person) => (
          <Tr
            key={person.user_id}
            interactive
            selected={person.user_id === selected}
            onClick={(click) => openRow(click, person.user_id)}
          >
            <Td className="max-w-0">
              <Link
                to="/admin/users"
                search={compact({ ...search, person: person.user_id })}
                className="block truncate font-medium text-ink hover:text-brand hover:underline focus-visible:underline"
              >
                {displayName(person.username)}
              </Link>
              <span className="block truncate text-label text-ink-3">{person.email}</span>
              <span className="block truncate text-label text-ink-3 lg:hidden">
                {roleLabel(person.role)}
                {person.branch ? ` · ${person.branch.name}` : ""}
                <span className="md:hidden"> · {person.access.level_label}</span>
              </span>
            </Td>
            <Td className="hidden lg:table-cell">
              <span className="block truncate text-ink">{roleLabel(person.role)}</span>
              <span className="block truncate text-label text-ink-3">
                {person.branch?.name ?? "No branch"}
              </span>
            </Td>
            <Td className="hidden max-w-0 md:table-cell">
              <span className="block truncate text-ink">{person.access.level_label}</span>
              <span className="block truncate text-label text-ink-3">
                {coverage(person.access)}
              </span>
            </Td>
            <Td>
              <PersonStatusBadge status={person.status} />
              <span className="mt-1 hidden truncate text-label text-ink-3 sm:block">
                {statusDetail(person)}
              </span>
            </Td>
          </Tr>
        ))}
      </TBody>
    </Table>
  );
}

function LoadingTable() {
  return (
    <div role="status" className="rounded-lg border border-rule bg-surface">
      <span className="sr-only">Loading people</span>
      {Array.from({ length: 8 }, (_, index) => (
        <div
          key={index}
          className="flex items-center gap-6 border-b border-rule px-3 py-3.5 last:border-b-0"
        >
          <div className="flex flex-1 flex-col gap-1.5">
            <Skeleton className="h-3.5 w-36" />
            <Skeleton className="h-3 w-52" />
          </div>
          <Skeleton className="hidden h-3.5 w-24 lg:block" />
          <Skeleton className="hidden h-3.5 w-28 md:block" />
          <Skeleton className="h-5 w-20 rounded-full" />
        </div>
      ))}
    </div>
  );
}
