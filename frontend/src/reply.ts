import type { Action, Block, ServerEvent } from "./types";

/** A reply while it streams in. */
export interface Draft {
  blocks: Map<string, Block>;
  actions: Action[];
  activity: string | null;
  error: string | null;
}

export const emptyDraft = (): Draft => ({
  blocks: new Map(),
  actions: [],
  activity: "Thinking",
  error: null,
});

const ACTIVITY: Record<string, string> = {
  search_policies: "Searching policies",
  find_person: "Looking up the directory",
  list_access: "Checking access",
  request_access: "Drafting an access request",
  raise_ticket: "Drafting a ticket",
};

export function applyEvent(draft: Draft, event: ServerEvent): Draft {
  switch (event.type) {
    case "text":
    case "citation": {
      const blocks = new Map(draft.blocks);
      const block = blocks.get(event.block) ?? { text: "", citations: [] };
      blocks.set(
        event.block,
        event.type === "text"
          ? { ...block, text: block.text + event.text }
          : { ...block, citations: [...block.citations, event] },
      );
      return { ...draft, blocks, activity: null };
    }
    case "tool":
      // Text written before a tool call is Claude working, not the answer: clear it.
      return { ...draft, blocks: new Map(), activity: ACTIVITY[event.name] ?? "Working" };
    case "action":
      return { ...draft, actions: [...draft.actions, event] };
    case "done":
      return { ...draft, activity: null };
    case "error":
      return { ...draft, activity: null, error: event.message };
  }
}
