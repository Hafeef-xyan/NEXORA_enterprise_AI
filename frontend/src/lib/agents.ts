/**
 * The supervisor's agents, in the fixed order their colours were
 * validated in (each next to its neighbours, in both themes; an agent
 * is never shown by colour alone). Ids match the backend's domain names (agent_status,
 * plan.agents); "knowledge" is shown to people as "Documents".
 */
export const AGENTS = [
  { id: "sales", label: "Sales", dotClass: "bg-agent-sales", fillClass: "fill-agent-sales" },
  {
    id: "finance",
    label: "Finance",
    dotClass: "bg-agent-finance",
    fillClass: "fill-agent-finance",
  },
  {
    id: "operations",
    label: "Operations",
    dotClass: "bg-agent-operations",
    fillClass: "fill-agent-operations",
  },
  {
    id: "inventory",
    label: "Inventory",
    dotClass: "bg-agent-inventory",
    fillClass: "fill-agent-inventory",
  },
  { id: "hr", label: "HR", dotClass: "bg-agent-hr", fillClass: "fill-agent-hr" },
  {
    id: "knowledge",
    label: "Documents",
    dotClass: "bg-agent-knowledge",
    fillClass: "fill-agent-knowledge",
  },
] as const;

export type AgentId = (typeof AGENTS)[number]["id"];

export function findAgent(id: string) {
  return AGENTS.find((agent) => agent.id === id);
}
