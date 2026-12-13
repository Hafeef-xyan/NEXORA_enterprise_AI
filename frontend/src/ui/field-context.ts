import { createContext, useContext, type AriaAttributes } from "react";

export interface FieldContextValue {
  id: string;
  describedBy: string | undefined;
  invalid: boolean;
}

export const FieldContext = createContext<FieldContextValue | null>(null);

/** Props that tie a control to its <Field> label, hint and error. */
export function useFieldControl(
  props: { id?: string } & Pick<AriaAttributes, "aria-describedby" | "aria-invalid">,
) {
  const field = useContext(FieldContext);
  return {
    id: props.id ?? field?.id,
    "aria-describedby": props["aria-describedby"] ?? field?.describedBy,
    "aria-invalid": props["aria-invalid"] ?? (field?.invalid || undefined),
  };
}
