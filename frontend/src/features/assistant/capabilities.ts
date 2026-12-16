/**
 * What each agent can answer, for the assistant home. The scopes follow
 * the agents' MCP tools (backend/app/mcp/policy.py); the questions come
 * from the routing eval set (backend/evaluation/datasets/
 * routing_eval.json), so each one is known to reach the right agent.
 * The ERP sample data covers 2017.
 */
import { AGENTS, type AgentId } from "@/lib/agents";

import { AGENT_PERMISSION, can } from "@/features/auth/permissions";
import type { UserProfile } from "@/features/auth/session";

interface Capability {
  scope: string;
  examples: readonly string[];
}

export const CAPABILITIES: Record<AgentId, Capability> = {
  sales: {
    scope: "Revenue by branch, sales orders and top-selling products",
    examples: [
      "What was the total revenue of the Kochi branch in January 2017?",
      "Show me the top 5 selling products in March 2017.",
    ],
  },
  finance: {
    scope: "Invoices, bills, payments, account activity and journal entries",
    examples: [
      "What is the total outstanding invoice amount for February 2017?",
      "What were the incoming and outgoing payments in May 2017?",
    ],
  },
  operations: {
    scope: "Purchase orders, vendors and production orders",
    examples: [
      "Which vendors did we buy the most from in 2017?",
      "Show the details of purchase order 45.",
    ],
  },
  inventory: {
    scope: "Stock by product and warehouse, and stock movements",
    examples: [
      "What is the current stock of the AsterBook 14 i5 Laptop?",
      "Show the available stock in the Kochi warehouse.",
    ],
  },
  hr: {
    scope: "Headcount, payroll, attendance and hiring",
    examples: [
      "How many employees work in each branch?",
      "What was the total payroll for March 2017?",
    ],
  },
  knowledge: {
    scope: "Company policies and procedures",
    examples: [
      "How many days of annual leave do employees get?",
      "What is the procedure for customer refunds?",
    ],
  },
};

/** Questions that need more than one agent, shown only when the user
 * may use all of them. */
const COMBINED: readonly { agents: readonly AgentId[]; question: string }[] = [
  {
    agents: ["sales", "inventory"],
    question: "Find the top 3 selling products in January 2017, then check their current stock.",
  },
  {
    agents: ["sales", "finance"],
    question: "Compare sales revenue and invoiced amounts for January 2017.",
  },
  {
    agents: ["knowledge", "hr"],
    question:
      "What is the attendance policy, and how many late arrivals were there across all branches in February 2017?",
  },
  {
    agents: ["knowledge", "sales"],
    question: "What is the refund procedure, and how many orders were refunded in January 2017?",
  },
];

/** The agents this user may ask, and the ones their role leaves out,
 * in the fixed agent order. */
export function agentAccess(user: Pick<UserProfile, "permissions">) {
  const allowed = AGENTS.filter((agent) => can(user, AGENT_PERMISSION[agent.id]));
  const withheld = AGENTS.filter((agent) => !can(user, AGENT_PERMISSION[agent.id]));
  const combined = COMBINED.filter((entry) =>
    entry.agents.every((id) => can(user, AGENT_PERMISSION[id])),
  );
  return { allowed, withheld, combined };
}
