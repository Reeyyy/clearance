import type { Action } from "../types";

const APPROVERS: Record<string, string> = {
  "engineering-leads": "an engineering lead",
  it: "IT",
};

function statusLine(action: Action): string {
  switch (action.status) {
    case "pending":
      return action.kind === "ticket"
        ? `Waiting for ${action.requested_by.name} to confirm`
        : `Waiting for ${APPROVERS[action.approvers ?? ""] ?? action.approvers}`;
    case "approved":
      return action.kind === "ticket"
        ? "Ticket sent to IT"
        : `Approved by ${action.decided_by?.name ?? "an approver"}`;
    case "rejected":
      return action.kind === "ticket"
        ? "Discarded"
        : `Declined by ${action.decided_by?.name ?? "an approver"}`;
  }
}

interface Props {
  action: Action;
  showRequester?: boolean;
  onDecide: (action: Action, approve: boolean) => void;
}

export function ActionCard({ action, showRequester = false, onDecide }: Props) {
  const isTicket = action.kind === "ticket";
  return (
    <article className={`action action-${action.status}`}>
      <header>
        <span className="action-kind">{isTicket ? "Ticket" : "Access request"}</span>
        <span className="action-status">{action.status}</span>
      </header>
      <h3>{action.summary}</h3>
      {showRequester && (
        <p className="action-requester">
          {action.requested_by.name}, {action.requested_by.title}
        </p>
      )}
      <p className="action-details">{action.details}</p>
      <footer>
        <span>{statusLine(action)}</span>
        {action.can_decide && (
          <span className="action-buttons">
            <button type="button" className="secondary" onClick={() => onDecide(action, false)}>
              {isTicket ? "Discard" : "Decline"}
            </button>
            <button type="button" onClick={() => onDecide(action, true)}>
              {isTicket ? "Send ticket" : "Approve"}
            </button>
          </span>
        )}
      </footer>
    </article>
  );
}
