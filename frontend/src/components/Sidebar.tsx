import type { Action, Conversation } from "../types";
import { ActionCard } from "./ActionCard";

interface Props {
  conversations: Conversation[];
  currentId: string | null;
  approvals: Action[];
  onSelect: (id: string | null) => void;
  onDecide: (action: Action, approve: boolean) => void;
}

export function Sidebar({ conversations, currentId, approvals, onSelect, onDecide }: Props) {
  return (
    <aside className="sidebar">
      <button type="button" className="new" onClick={() => onSelect(null)}>
        New conversation
      </button>
      {approvals.length > 0 && (
        <section>
          <h2>Waiting for you</h2>
          {approvals.map((action) => (
            <ActionCard key={action.id} action={action} showRequester onDecide={onDecide} />
          ))}
        </section>
      )}
      <section>
        <h2>Conversations</h2>
        {conversations.length === 0 && <p className="muted">None yet.</p>}
        <ul className="conversations">
          {conversations.map((conversation) => (
            <li key={conversation.id}>
              <button
                type="button"
                className={conversation.id === currentId ? "conversation current" : "conversation"}
                onClick={() => onSelect(conversation.id)}
              >
                {conversation.title}
              </button>
            </li>
          ))}
        </ul>
      </section>
    </aside>
  );
}
