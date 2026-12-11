import type { Action, Person } from "../types";

export const sam: Person = {
  id: "sam",
  name: "Sam Okafor",
  title: "Junior developer",
  team: "Payments",
};
export const priya: Person = {
  id: "priya",
  name: "Priya Raman",
  title: "Lead developer",
  team: "Payments",
};

export function accessRequest(overrides: Partial<Action> = {}): Action {
  return {
    id: 1,
    kind: "access",
    status: "pending",
    summary: "Access to AWS production: admin",
    details: "On call next week",
    requested_by: sam,
    approvers: "engineering-leads",
    decided_by: null,
    created_at: "2026-12-11T09:00:00Z",
    decided_at: null,
    tool_use_id: "t1",
    can_decide: false,
    ...overrides,
  };
}
