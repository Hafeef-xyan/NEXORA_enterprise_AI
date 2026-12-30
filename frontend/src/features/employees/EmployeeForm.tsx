import { useState } from "react";

import { toApiError } from "@/lib/api/errors";
import { Button, Field, Input, Notice, Select } from "@/ui";

import type { Employee, EmployeeOptions } from "./employees";

export interface EmployeeValues {
  first_name: string;
  last_name: string;
  email: string;
  department_id: number;
  hire_date: string;
  monthly_salary: number;
}

type Draft = Record<keyof EmployeeValues, string>;
type Errors = Partial<Record<keyof EmployeeValues, string>>;

const MESSAGES: Record<keyof EmployeeValues, string> = {
  first_name: "Enter a first name.",
  last_name: "Enter a last name.",
  email: "Enter an email address, like name@company.com.",
  department_id: "Choose a department.",
  hire_date: "Choose a start date.",
  monthly_salary: "Enter a monthly salary above 0, with at most 2 decimals.",
};

function check(draft: Draft): Errors {
  const errors: Errors = {};
  for (const key of Object.keys(MESSAGES) as (keyof EmployeeValues)[]) {
    if (!draft[key].trim()) errors[key] = MESSAGES[key];
  }
  if (!/^\S+@\S+\.\S+$/.test(draft.email.trim())) errors.email = MESSAGES.email;
  const salary = draft.monthly_salary.trim();
  if (!/^\d+(\.\d{1,2})?$/.test(salary) || Number(salary) <= 0) {
    errors.monthly_salary = MESSAGES.monthly_salary;
  }
  return errors;
}

/** The fields of an employee record, to add one or edit one. The checks
 * here only save a round trip; the server decides. */
export function EmployeeForm({
  employee,
  options,
  submit,
  onSave,
  onCancel,
}: {
  employee?: Employee;
  options: EmployeeOptions;
  submit: string;
  onSave: (values: EmployeeValues) => Promise<void>;
  onCancel: () => void;
}) {
  const [draft, setDraft] = useState<Draft>({
    first_name: employee?.first_name ?? "",
    last_name: employee?.last_name ?? "",
    email: employee?.email ?? "",
    department_id: employee ? String(employee.department_id) : "",
    hire_date: employee?.hire_date ?? options.today,
    monthly_salary: employee ? String(employee.monthly_salary) : "",
  });
  const [errors, setErrors] = useState<Errors>({});
  const [failure, setFailure] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const emailFixed = employee?.has_sign_in ?? false;

  function field(key: keyof EmployeeValues) {
    return {
      value: draft[key],
      onChange: (event: { target: { value: string } }) => {
        setDraft({ ...draft, [key]: event.target.value });
        setErrors({ ...errors, [key]: undefined });
      },
    };
  }

  async function save() {
    const found = check(draft);
    setErrors(found);
    setFailure(null);
    if (Object.keys(found).length > 0) return;
    setSaving(true);
    try {
      await onSave({
        first_name: draft.first_name.trim(),
        last_name: draft.last_name.trim(),
        email: draft.email.trim(),
        department_id: Number(draft.department_id),
        hire_date: draft.hire_date,
        monthly_salary: Number(draft.monthly_salary),
      });
    } catch (error) {
      setFailure(toApiError(error).message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <form
      noValidate
      className="flex flex-col gap-5"
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="First name" error={errors.first_name}>
          <Input autoComplete="off" maxLength={60} {...field("first_name")} />
        </Field>
        <Field label="Last name" error={errors.last_name}>
          <Input autoComplete="off" maxLength={60} {...field("last_name")} />
        </Field>
      </div>
      <Field
        label="Work email"
        error={errors.email}
        hint={
          emailFixed
            ? "They already sign in to NEXORA, so only an administrator can change this."
            : "Their NEXORA invitation goes here."
        }
      >
        <Input
          type="email"
          autoComplete="off"
          maxLength={120}
          disabled={emailFixed}
          {...field("email")}
        />
      </Field>
      <Field label="Department" error={errors.department_id}>
        <Select {...field("department_id")}>
          <option value="">Choose a department</option>
          {options.branches.map((branch) => (
            <optgroup key={branch.id} label={branch.name}>
              {options.departments
                .filter((department) => department.branch.id === branch.id)
                .map((department) => (
                  <option key={department.id} value={department.id}>
                    {department.name}
                  </option>
                ))}
            </optgroup>
          ))}
        </Select>
      </Field>
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="Start date" error={errors.hire_date}>
          <Input type="date" {...field("hire_date")} />
        </Field>
        <Field label="Monthly salary (₹)" error={errors.monthly_salary}>
          <Input inputMode="decimal" autoComplete="off" {...field("monthly_salary")} />
        </Field>
      </div>
      {failure && <Notice tone="trouble">{failure}</Notice>}
      <div className="flex gap-2">
        <Button type="submit" variant="primary" loading={saving}>
          {submit}
        </Button>
        <Button onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  );
}
