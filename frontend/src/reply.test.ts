import { describe, expect, it } from "vitest";
import { applyEvent, emptyDraft } from "./reply";

describe("applyEvent", () => {
  it("builds blocks from text and citations", () => {
    let draft = emptyDraft();
    draft = applyEvent(draft, { type: "tool", name: "search_policies" });
    expect(draft.activity).toBe("Searching policies");

    draft = applyEvent(draft, {
      type: "citation",
      block: "1.0",
      source: "/documents/laptop-policy#replacement",
      title: "Laptop policy",
      cited_text: "every three years",
    });
    draft = applyEvent(draft, { type: "text", block: "1.0", text: "Every " });
    draft = applyEvent(draft, { type: "text", block: "1.0", text: "three years." });

    expect(draft.activity).toBeNull();
    expect(draft.blocks.get("1.0")).toEqual({
      text: "Every three years.",
      citations: [
        {
          type: "citation",
          block: "1.0",
          source: "/documents/laptop-policy#replacement",
          title: "Laptop policy",
          cited_text: "every three years",
        },
      ],
    });
  });

  it("keeps the error message", () => {
    const draft = applyEvent(emptyDraft(), { type: "error", message: "Unavailable" });

    expect(draft.error).toBe("Unavailable");
  });
});
