import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Block, Citation } from "../types";
import { Reply } from "./Reply";
import { accessRequest } from "./testing";

afterEach(cleanup);

const expenses: Citation = {
  source: "/documents/expenses-policy#home-office-equipment",
  title: "Expenses policy: Home office equipment",
  cited_text: "up to £400 per calendar year",
};
const hybrid: Citation = {
  source: "/documents/hybrid-working#equipment",
  title: "Hybrid working: Equipment",
  cited_text: "a monitor up to £150",
};

function renderReply(blocks: Block[], onOpenSource = vi.fn()) {
  render(<Reply blocks={blocks} actions={[]} onOpenSource={onOpenSource} onDecide={vi.fn()} />);
  return onOpenSource;
}

describe("Reply", () => {
  it("numbers each source once, in the order it is first cited", () => {
    renderReply([
      { text: "You can claim £400 a year. ", citations: [expenses] },
      { text: "The hybrid policy says £150. ", citations: [hybrid] },
      { text: "The expenses policy applies.", citations: [expenses] },
    ]);

    const sources = within(screen.getByRole("list")).getAllByRole("button");
    expect(sources.map((source) => source.textContent)).toEqual([
      "1Expenses policy: Home office equipment",
      "2Hybrid working: Equipment",
    ]);
    expect(screen.getAllByRole("button", { name: "1" })).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: "2" })).toHaveLength(1);
  });

  it("opens the cited section from a marker or the sources list", () => {
    const onOpenSource = renderReply([
      { text: "You can claim £400 a year.", citations: [expenses] },
    ]);

    fireEvent.click(screen.getByRole("button", { name: "1" }));
    fireEvent.click(screen.getByRole("button", { name: /Expenses policy/ }));

    expect(onOpenSource.mock.calls).toEqual([[expenses.source], [expenses.source]]);
  });

  it("shows no sources list for an answer without citations", () => {
    renderReply([{ text: "I don't have information about that.", citations: [] }]);

    expect(screen.getByText("I don't have information about that.")).toBeTruthy();
    expect(screen.queryByRole("list")).toBeNull();
  });

  it("shows the action cards the reply proposed", () => {
    render(
      <Reply blocks={[]} actions={[accessRequest()]} onOpenSource={vi.fn()} onDecide={vi.fn()} />,
    );

    expect(screen.getByText("Access to AWS production: admin")).toBeTruthy();
  });
});
