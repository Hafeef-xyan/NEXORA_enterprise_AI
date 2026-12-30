import { DoorOpen, Pencil, Undo2 } from "lucide-react";
import { useId, useState, type ReactNode } from "react";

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
  useToast,
} from "@/ui";

import { EmployeeForm, type EmployeeValues } from "./EmployeeForm";
import {
  formatDay,
  formatSalary,
  fullName,
  statusDetail,
  useBringBack,
  useEditEmployee,
  useRecordDeparture,
  type Employee,
  type EmployeeOptions,
} from "./employees";
import { EmployeeStatusBadge } from "./EmployeeStatusBadge";

export function EmployeeDetail({
  employee,
  options,
}: {
  employee: Employee;
  options: EmployeeOptions;
}) {
  const [editing, setEditing] = useState(false);
  const edit = useEditEmployee();
  const toast = useToast();

  async function save(values: EmployeeValues) {
    // Only what changed, so two people editing different fields at once
    // don't undo each other.
    const changes = Object.fromEntries(
      Object.entries(values).filter(([key, value]) => value !== employee[key as keyof Employee]),
    );
    if (Object.keys(changes).length > 0) {
      const saved = await edit.mutateAsync({ id: employee.id, changes });
      toast({ tone: "good", title: `Saved ${fullName(saved)}’s record.` });
    }
    setEditing(false);
  }

  if (editing) {
    return (
      <EmployeeForm
        employee={employee}
        options={options}
        submit="Save changes"
        onSave={save}
        onCancel={() => setEditing(false)}
      />
    );
  }

  return (
    <div className="flex flex-col">
      {employee.is_self && (
        <Notice tone="info" className="mb-5">
          This is your own record. A colleague in HR has to change it.
        </Notice>
      )}
      <Section
        title="Record"
        action={
          !employee.is_self && (
            <Button
              size="sm"
              icon={<Pencil aria-hidden="true" className="size-3.5" />}
              onClick={() => setEditing(true)}
            >
              Edit
            </Button>
          )
        }
      >
        <dl className="grid grid-cols-[8rem_1fr] gap-x-4 gap-y-2 text-ui">
          <Row label="Department">{employee.department}</Row>
          <Row label="Branch">{employee.branch.name}</Row>
          <Row label="Email">{employee.email}</Row>
          <Row label="Start date">{formatDay(employee.hire_date)}</Row>
          <Row label="Monthly salary">
            <span className="tabular-nums">{formatSalary(employee.monthly_salary)}</span>
          </Row>
          <Row label="NEXORA access">{access(employee)}</Row>
        </dl>
      </Section>
      <Section title={employee.status === "current" ? "Leaving" : "Departure"}>
        <Departure employee={employee} today={options.today} />
      </Section>
    </div>
  );
}

function access(employee: Employee): string {
  if (employee.access_ended) return "Ended";
  return employee.has_sign_in ? "Set up" : "Not set up. An administrator invites them.";
}

function Section({
  title,
  action,
  children,
}: {
  title: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="border-b border-rule py-6 first:pt-1 last:border-b-0">
      <div className="mb-4 flex items-center justify-between gap-3">
        <h3 id={id} className="text-lead font-semibold text-ink">
          {title}
        </h3>
        {action}
      </div>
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

function Departure({ employee, today }: { employee: Employee; today: string }) {
  const bringBack = useBringBack();
  const toast = useToast();
  const name = fullName(employee);

  async function undo() {
    try {
      const ended = employee.access_ended && employee.has_sign_in;
      await bringBack.mutateAsync(employee.id);
      toast({
        tone: "good",
        title: `${name} works here again.`,
        description: ended ? "An administrator has to turn their sign-in back on." : undefined,
      });
    } catch (error) {
      toast({
        tone: "trouble",
        title: "That didn’t work",
        description: toApiError(error).message,
      });
    }
  }

  if (employee.status === "current") {
    if (employee.is_self) return <p className="text-ui text-ink-2">Not leaving.</p>;
    return (
      <>
        <p className="mb-4 text-ui text-ink-2">
          Their record stays for payroll and attendance. Their NEXORA access ends after their last
          day.
        </p>
        <DepartureDialog
          employee={employee}
          today={today}
          trigger={
            <Button variant="danger" icon={<DoorOpen aria-hidden="true" className="size-4" />}>
              Mark as leaving
            </Button>
          }
        />
      </>
    );
  }

  return (
    <>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <EmployeeStatusBadge status={employee.status} />
        <span className="text-label text-ink-3">{statusDetail(employee)}</span>
      </div>
      <p className="mt-3 text-ui text-ink-2">
        {employee.access_ended
          ? "They can’t use NEXORA any more."
          : "They can use NEXORA until the end of their last day."}
      </p>
      {!employee.is_self && (
        <div className="mt-5 flex flex-wrap gap-2">
          <Button
            icon={<Undo2 aria-hidden="true" className="size-4" />}
            loading={bringBack.isPending}
            onClick={() => void undo()}
          >
            {employee.status === "left" ? "Bring back" : "Cancel departure"}
          </Button>
          <DepartureDialog
            employee={employee}
            today={today}
            trigger={<Button>Change last day</Button>}
          />
        </div>
      )}
    </>
  );
}

function DepartureDialog({
  employee,
  today,
  trigger,
}: {
  employee: Employee;
  today: string;
  trigger: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [lastDay, setLastDay] = useState(employee.last_day ?? today);
  const [endNow, setEndNow] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const record = useRecordDeparture();
  const toast = useToast();
  const formId = useId();
  const name = fullName(employee);

  function change(isOpen: boolean) {
    setOpen(isOpen);
    if (isOpen) {
      setLastDay(employee.last_day ?? today);
      setEndNow(false);
      setError(null);
    }
  }

  async function save() {
    if (!lastDay) {
      setError("Choose their last working day.");
      return;
    }
    setError(null);
    try {
      const saved = await record.mutateAsync({
        id: employee.id,
        departure: { last_day: lastDay, end_access_now: endNow },
      });
      toast({
        tone: "good",
        title: `${name}’s last day is ${formatDay(lastDay)}.`,
        description: saved.access_ended
          ? "Their NEXORA access has ended."
          : "Their NEXORA access ends after that day.",
      });
      setOpen(false);
    } catch (failure) {
      setError(toApiError(failure).message);
    }
  }

  const past = Boolean(lastDay) && lastDay < today;
  return (
    <Dialog open={open} onOpenChange={change}>
      <DialogTrigger asChild>{trigger}</DialogTrigger>
      <DialogContent
        title={employee.status === "current" ? `Is ${name} leaving?` : `Change ${name}’s last day`}
        description="Nothing is deleted. You can undo this later."
        footer={
          <>
            <DialogClose asChild>
              <Button>Cancel</Button>
            </DialogClose>
            <Button type="submit" form={formId} variant="danger" loading={record.isPending}>
              Save last day
            </Button>
          </>
        }
      >
        <form
          id={formId}
          noValidate
          className="flex flex-col gap-4 py-2"
          onSubmit={(event) => {
            event.preventDefault();
            void save();
          }}
        >
          <Field
            label="Last working day"
            error={error}
            hint={past ? "That day is over, so their access ends now." : undefined}
          >
            <Input
              type="date"
              value={lastDay}
              onChange={(event) => setLastDay(event.target.value)}
            />
          </Field>
          {!past && !employee.access_ended && (
            <label className="flex cursor-pointer items-start gap-2 text-ui text-ink">
              <input
                type="checkbox"
                className="mt-1 size-4 accent-brand"
                checked={endNow}
                onChange={(event) => setEndNow(event.target.checked)}
              />
              <span>
                End access now
                <span className="block text-label text-ink-3">
                  Signs them out everywhere instead of waiting for their last day.
                </span>
              </span>
            </label>
          )}
        </form>
      </DialogContent>
    </Dialog>
  );
}
