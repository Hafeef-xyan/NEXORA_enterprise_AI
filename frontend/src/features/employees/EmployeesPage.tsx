import { Link, useNavigate, useRouterState } from "@tanstack/react-router";
import { IdCard, Plus, Search } from "lucide-react";
import type { MouseEvent } from "react";

import {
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
  useToast,
} from "@/ui";

import { EmployeeDetail } from "./EmployeeDetail";
import { EmployeeForm } from "./EmployeeForm";
import { EmployeeStatusBadge } from "./EmployeeStatusBadge";
import {
  PAGE_SIZE,
  STATUSES,
  STATUS_LABELS,
  employeesSearch,
  fullName,
  hasFilters,
  statusDetail,
  useAddEmployee,
  useEmployee,
  useEmployeeOptions,
  useEmployees,
  type Employee,
  type EmployeeStatus,
  type EmployeesSearch,
} from "./employees";

function compact(search: EmployeesSearch): EmployeesSearch {
  return Object.fromEntries(
    Object.entries(search).filter(([, value]) => value !== undefined),
  ) as EmployeesSearch;
}

export function EmployeesPage() {
  const search = employeesSearch.parse(
    useRouterState({ select: (state) => state.location.search }),
  );
  const navigate = useNavigate();
  const employees = useEmployees(search);
  const options = useEmployeeOptions();
  const page = search.page ?? 1;
  const total = employees.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const departments = [...new Set(options.data?.departments.map((d) => d.name))].sort();

  function update(changes: Partial<EmployeesSearch>, replace = false) {
    void navigate({ to: "/employees", search: compact({ ...search, ...changes }), replace });
  }
  const setFilter = (changes: Partial<EmployeesSearch>, replace = false) =>
    update({ ...changes, page: undefined, open: undefined }, replace);

  return (
    <Page title="Employees" width="wide">
      <PageHeader
        eyebrow="HR"
        title="Employees"
        description="Add people, keep their records right, and record who is leaving. An administrator gives them access to NEXORA."
        actions={
          <Button
            variant="primary"
            icon={<Plus aria-hidden="true" className="size-4" />}
            onClick={() => update({ open: "new" })}
          >
            Add employee
          </Button>
        }
      />

      <div
        className="mt-8 grid grid-cols-2 items-end gap-3 sm:flex sm:flex-wrap"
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
              placeholder="Name or email"
              className="pl-9"
              value={search.q ?? ""}
              onChange={(event) => setFilter({ q: event.target.value || undefined }, true)}
            />
          </div>
        </Field>
        <Field label="Status" className="sm:w-44">
          <Select
            value={search.status ?? ""}
            onChange={(event) =>
              setFilter({ status: (event.target.value || undefined) as EmployeeStatus | undefined })
            }
          >
            <option value="">Everyone</option>
            {STATUSES.map((status) => (
              <option key={status} value={status}>
                {STATUS_LABELS[status]}
              </option>
            ))}
          </Select>
        </Field>
        {(options.data?.branches.length ?? 0) > 1 && (
          <Field label="Branch" className="sm:w-48">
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
        )}
        <Field label="Department" className="sm:w-52">
          <Select
            value={search.department ?? ""}
            onChange={(event) => setFilter({ department: event.target.value || undefined })}
          >
            <option value="">Every department</option>
            {departments.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </Select>
        </Field>
        {hasFilters(search) && (
          <Button
            variant="ghost"
            size="sm"
            className="mb-0.5 justify-self-start"
            onClick={() => void navigate({ to: "/employees" })}
          >
            Clear filters
          </Button>
        )}
      </div>

      <div className="mt-5">
        {employees.isPending ? (
          <div role="status">
            <span className="sr-only">Loading employees</span>
            <Skeleton className="h-96" />
          </div>
        ) : employees.isError ? (
          <Notice
            tone="trouble"
            title="Employees didn’t load"
            requestId={employees.error.requestId}
            action={
              <Button size="sm" onClick={() => void employees.refetch()}>
                Try again
              </Button>
            }
          >
            {employees.error.message}
          </Notice>
        ) : employees.data.employees.length === 0 ? (
          <EmptyState
            className="rounded-lg border border-dashed border-rule-strong"
            icon={<IdCard aria-hidden="true" />}
            title={hasFilters(search) ? "No one matches these filters" : "No employees here yet"}
            description={
              hasFilters(search)
                ? "Try another status, or clear the search."
                : "You see the employees of the branches you have access to."
            }
          />
        ) : (
          <>
            <EmployeeTable
              employees={employees.data.employees}
              search={search}
              onOpen={(id) => update({ open: id })}
            />
            <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
              <p className="text-label text-ink-3" aria-live="polite">
                {total} {total === 1 ? "person" : "people"}
                {pages > 1 && ` · page ${page} of ${pages}`}
              </p>
              {pages > 1 && (
                <div className="flex gap-2">
                  <Button
                    size="sm"
                    disabled={page <= 1}
                    onClick={() => update({ page: page > 2 ? page - 1 : undefined })}
                  >
                    Previous
                  </Button>
                  <Button
                    size="sm"
                    disabled={page >= pages}
                    onClick={() => update({ page: page + 1 })}
                  >
                    Next
                  </Button>
                </div>
              )}
            </div>
          </>
        )}
      </div>

      <Dialog
        open={search.open !== undefined}
        onOpenChange={(isOpen) => {
          if (!isOpen) update({ open: undefined }, true);
        }}
      >
        {search.open === "new" ? (
          <AddPanel
            onAdded={(employee) => update({ open: employee.id }, true)}
            onCancel={() => update({ open: undefined }, true)}
          />
        ) : (
          search.open !== undefined && <EmployeePanel key={search.open} id={search.open} />
        )}
      </Dialog>
    </Page>
  );
}

function AddPanel({
  onAdded,
  onCancel,
}: {
  onAdded: (employee: Employee) => void;
  onCancel: () => void;
}) {
  const options = useEmployeeOptions();
  const add = useAddEmployee();
  const toast = useToast();
  return (
    <DrawerContent
      width="lg"
      title="Add employee"
      description="They get no access to NEXORA until an administrator invites them."
    >
      {options.isPending ? (
        <Skeleton className="h-64" />
      ) : options.isError ? (
        <Notice tone="trouble" title="The form didn’t load">
          {options.error.message}
        </Notice>
      ) : (
        <EmployeeForm
          options={options.data}
          submit="Add employee"
          onCancel={onCancel}
          onSave={async (values) => {
            const added = await add.mutateAsync(values);
            toast({
              tone: "good",
              title: `${fullName(added)} is added.`,
              description: "Ask an administrator to give them access.",
            });
            onAdded(added);
          }}
        />
      )}
    </DrawerContent>
  );
}

function EmployeePanel({ id }: { id: number }) {
  const employee = useEmployee(id);
  const options = useEmployeeOptions();
  const error = employee.error ?? options.error;
  return (
    <DrawerContent
      width="lg"
      title={employee.data ? fullName(employee.data) : "Employee"}
      description={
        employee.data ? `${employee.data.department} · ${employee.data.branch.name}` : undefined
      }
    >
      {employee.data && options.data ? (
        <EmployeeDetail employee={employee.data} options={options.data} />
      ) : error ? (
        <Notice tone="trouble" title="This record didn’t load">
          {error.message}
        </Notice>
      ) : (
        <Skeleton className="h-40" />
      )}
    </DrawerContent>
  );
}

function EmployeeTable({
  employees,
  search,
  onOpen,
}: {
  employees: Employee[];
  search: EmployeesSearch;
  onOpen: (id: number) => void;
}) {
  // A click anywhere on a row opens it; the name is a real link, for the
  // keyboard and for opening a record in a new tab.
  function openRow(event: MouseEvent<HTMLTableRowElement>, id: number) {
    if ((event.target as HTMLElement).closest("a, button")) return;
    onOpen(id);
  }

  return (
    <Table density="compact" caption="Employees, by name">
      <THead>
        <Tr>
          <Th>Employee</Th>
          <Th className="hidden md:table-cell">Department</Th>
          <Th className="w-36 sm:w-56">Status</Th>
        </Tr>
      </THead>
      <TBody>
        {employees.map((employee) => (
          <Tr
            key={employee.id}
            interactive
            selected={employee.id === search.open}
            onClick={(click) => openRow(click, employee.id)}
          >
            <Td className="max-w-0">
              <Link
                to="/employees"
                search={compact({ ...search, open: employee.id })}
                className="block truncate font-medium text-ink hover:text-brand hover:underline focus-visible:underline"
              >
                {fullName(employee)}
              </Link>
              <span className="block truncate text-label text-ink-3">{employee.email}</span>
              <span className="block truncate text-label text-ink-3 md:hidden">
                {employee.department}
              </span>
            </Td>
            <Td className="hidden max-w-0 md:table-cell">
              <span className="block truncate text-ink">{employee.department}</span>
              <span className="block truncate text-label text-ink-3">{employee.branch.name}</span>
            </Td>
            <Td>
              <EmployeeStatusBadge status={employee.status} />
              <span className="mt-1 hidden truncate text-label text-ink-3 sm:block">
                {statusDetail(employee)}
              </span>
            </Td>
          </Tr>
        ))}
      </TBody>
    </Table>
  );
}
