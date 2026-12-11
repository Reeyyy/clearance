// Shapes returned by the API. Kept in step with backend/src/clearance/api.py.

export interface Person {
  id: string;
  name: string;
  title: string;
  team: string;
}

export interface Conversation {
  id: string;
  title: string;
  created_at: string;
}

export interface Citation {
  source: string;
  title: string;
  cited_text: string;
}

export interface Block {
  text: string;
  citations: Citation[];
}

export interface Message {
  role: "user" | "assistant";
  blocks: Block[];
  tool_use_ids: string[];
}

export interface Action {
  id: number;
  kind: "access" | "ticket";
  status: "pending" | "approved" | "rejected";
  summary: string;
  details: string;
  requested_by: Person;
  approvers: string | null;
  decided_by: Person | null;
  created_at: string;
  decided_at: string | null;
  tool_use_id: string | null;
  can_decide: boolean;
}

export interface ConversationDetail extends Conversation {
  messages: Message[];
  actions: Action[];
}

export interface PolicyDocument {
  slug: string;
  title: string;
  owner: string;
  updated: string;
  body: string;
}

export type ServerEvent =
  | { type: "text"; block: string; text: string }
  | ({ type: "citation"; block: string } & Citation)
  | { type: "tool"; name: string }
  | ({ type: "action" } & Action)
  | { type: "done"; cost_usd: number }
  | { type: "error"; message: string };
