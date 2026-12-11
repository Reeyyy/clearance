import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ActionCard } from "./ActionCard";
import { accessRequest, priya, sam } from "./testing";

afterEach(cleanup);

describe("ActionCard", () => {
  it("says who must decide a pending request, without buttons for the requester", () => {
    render(<ActionCard action={accessRequest()} onDecide={vi.fn()} />);

    expect(screen.getByText("Waiting for an engineering lead")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("lets an approver approve or decline", () => {
    const onDecide = vi.fn();
    const action = accessRequest({ can_decide: true });
    render(<ActionCard action={action} showRequester onDecide={onDecide} />);

    expect(screen.getByText("Sam Okafor, Junior developer")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    fireEvent.click(screen.getByRole("button", { name: "Decline" }));

    expect(onDecide.mock.calls).toEqual([
      [action, true],
      [action, false],
    ]);
  });

  it("records who approved a request", () => {
    render(
      <ActionCard
        action={accessRequest({ status: "approved", decided_by: priya })}
        onDecide={vi.fn()}
      />,
    );

    expect(screen.getByText("Approved by Priya Raman")).toBeTruthy();
  });

  it("asks the requester to confirm a ticket", () => {
    const onDecide = vi.fn();
    const ticket = accessRequest({ kind: "ticket", approvers: null, can_decide: true });
    render(<ActionCard action={ticket} onDecide={onDecide} />);

    expect(screen.getByText(`Waiting for ${sam.name} to confirm`)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Send ticket" }));

    expect(onDecide).toHaveBeenCalledWith(ticket, true);
  });
});
