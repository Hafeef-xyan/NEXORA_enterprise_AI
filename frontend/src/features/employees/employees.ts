/**
 * The Employees screen's data, for HR: the records the server lets this
 * person see (their branches), its filters (kept in the address), and
 * the changes they can make.
 */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";

import { api, unwrap, type Schema } from "@/lib/api/client";

export type Employee = Schema<"Employee">;
export type EmployeeStatus = Employee["status"];
export type EmployeeOptions = Schema<"EmployeeOptions">;

export const PAGE_SIZE = 50;

export const STATUSES: readonly EmployeeStatus[] = ["current", "leaving", "left"];

export const STATUS_LABELS: Record<EmployeeStatus, string> = {
  current: "Working here",
  leaving: "Leaving",
  left: "Left",
};

const text = z.string().trim().min(1).optional().catch(undefined);

export const employeesSearch = z.object({
  // Not trimmed: the box shows it, and a space being typed must stay.
  q: z.string().min(1).optional().catch(undefined),
  status: z
    .enum(STATUSES as [EmployeeStatus, ...EmployeeStatus[]])
    .optional()
    .catch(undefined),
  branch: z.coerce.number().int().positive().optional().catch(undefined),
  department: text,
  page: z.coerce.number().int().min(2).max(10_000).optional().catch(undefined),
  /** The employee open in the side panel, or "new" for the add form. */
  open: z
    .union([z.literal("new"), z.coerce.number().int().positive()])
    .optional()
    .catch(undefined),
});

export type EmployeesSearch = z.infer<typeof employeesSearch>;

export function hasFilters(search: EmployeesSearch): boolean {
  return Boolean(search.q || search.status || search.branch || search.department);
}

export function fullName(employee: Employee): string {
  return `${employee.first_name} ${employee.last_name}`;
}

const dayFormat = new Intl.DateTimeFormat(undefined, {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

/** A calendar day ("2026-12-30"), the same in every time zone. */
export function formatDay(day: string): string {
  return dayFormat.format(new Date(`${day}T00:00:00Z`));
}

const moneyFormat = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 2,
  minimumFractionDigits: 0,
});

export function formatSalary(amount: number): string {
  return moneyFormat.format(amount);
}

/** The line under a status: what it means now. */
export function statusDetail(employee: Employee): string {
  if (employee.status === "current") return `Since ${formatDay(employee.hire_date)}`;
  const day = formatDay(employee.last_day!);
  return employee.status === "left" ? `Last day was ${day}` : `Last day ${day}`;
}

// --- Queries -------------------------------------------------------------

const keys = {
  all: ["employees"] as const,
  list: (search: EmployeesSearch) => {
    const { q, status, branch, department, page } = search;
    return ["employees", "list", { q, status, branch, department, page }] as const;
  },
  one: (id: number) => ["employees", "one", id] as const,
  options: ["employees", "options"] as const,
};

export function useEmployees(search: EmployeesSearch) {
  return useQuery({
    queryKey: keys.list(search),
    queryFn: ({ signal }) =>
      unwrap(
        api.GET("/api/v1/employees", {
          signal,
          params: {
            query: {
              q: search.q,
              status: search.status,
              branch_id: search.branch,
              department: search.department,
              limit: PAGE_SIZE,
              offset: ((search.page ?? 1) - 1) * PAGE_SIZE,
            },
          },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

export function useEmployee(id: number) {
  return useQuery({
    queryKey: keys.one(id),
    queryFn: ({ signal }) =>
      unwrap(
        api.GET("/api/v1/employees/{employee_id}", {
          signal,
          params: { path: { employee_id: id } },
        }),
      ),
  });
}

export function useEmployeeOptions() {
  return useQuery({
    queryKey: keys.options,
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/employees/options", { signal })),
    staleTime: 5 * 60_000,
  });
}

/** Show the server's answer at once, and fetch the lists again. */
function useSaved() {
  const queryClient = useQueryClient();
  return (employee: Employee) => {
    queryClient.setQueryData(keys.one(employee.id), employee);
    void queryClient.invalidateQueries({ queryKey: ["employees", "list"] });
  };
}

export function useAddEmployee() {
  const onSuccess = useSaved();
  return useMutation({
    mutationFn: (body: Schema<"AddEmployeeRequest">) =>
      unwrap(api.POST("/api/v1/employees", { body })),
    onSuccess,
  });
}

export function useEditEmployee() {
  const onSuccess = useSaved();
  return useMutation({
    mutationFn: ({ id, changes }: { id: number; changes: Schema<"EditEmployeeRequest"> }) =>
      unwrap(
        api.PATCH("/api/v1/employees/{employee_id}", {
          params: { path: { employee_id: id } },
          body: changes,
        }),
      ),
    onSuccess,
  });
}

export function useRecordDeparture() {
  const onSuccess = useSaved();
  return useMutation({
    mutationFn: ({ id, departure }: { id: number; departure: Schema<"DepartureRequest"> }) =>
      unwrap(
        api.POST("/api/v1/employees/{employee_id}/departure", {
          params: { path: { employee_id: id } },
          body: departure,
        }),
      ),
    onSuccess,
  });
}

export function useBringBack() {
  const onSuccess = useSaved();
  return useMutation({
    mutationFn: (id: number) =>
      unwrap(
        api.DELETE("/api/v1/employees/{employee_id}/departure", {
          params: { path: { employee_id: id } },
        }),
      ),
    onSuccess,
  });
}
