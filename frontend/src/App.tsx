import { useCallback, useEffect, useMemo, useState } from "react";
import { apiFor, listPeople } from "./api";
import { Chat } from "./components/Chat";
import { DocumentPanel } from "./components/DocumentPanel";
import { PersonPicker } from "./components/PersonPicker";
import { Sidebar } from "./components/Sidebar";
import { EXAMPLES } from "./examples";
import { applyEvent, type Draft, emptyDraft } from "./reply";
import type { Action, Conversation, ConversationDetail, Person } from "./types";

export function App() {
  const [people, setPeople] = useState<Person[]>([]);
  const [personId, setPersonId] = useState("sam");
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [approvals, setApprovals] = useState<Action[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ConversationDetail | null>(null);
  const [pending, setPending] = useState<{ question: string; draft: Draft } | null>(null);
  const [source, setSource] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const api = useMemo(() => apiFor(personId), [personId]);
  const person = people.find((p) => p.id === personId);

  useEffect(() => {
    listPeople()
      .then(setPeople)
      .catch(() => setError("Can't reach the Clearance API."));
  }, []);

  const refresh = useCallback(async () => {
    const [mine, waiting] = await Promise.all([api.conversations(), api.approvals()]);
    setConversations(mine);
    setApprovals(waiting);
  }, [api]);

  useEffect(() => {
    refresh().catch((reason: Error) => setError(reason.message));
  }, [refresh]);

  function switchPerson(id: string) {
    // Clear everything that belonged to the previous person in the same render as the switch,
    // so nothing of theirs is ever requested with the new person's identity.
    setConversationId(null);
    setDetail(null);
    setSource(null);
    setError(null);
    setPersonId(id);
  }

  useEffect(() => {
    if (!conversationId) {
      setDetail(null);
      return;
    }
    api
      .conversation(conversationId)
      .then(setDetail)
      .catch((reason: Error) => setError(reason.message));
  }, [api, conversationId]);

  async function send(question: string) {
    setError(null);
    setPending({ question, draft: emptyDraft() });
    try {
      const id = conversationId ?? (await api.startConversation(question)).id;
      for await (const event of api.send(id, question)) {
        setPending((current) => current && { ...current, draft: applyEvent(current.draft, event) });
      }
      setDetail(await api.conversation(id));
      setConversationId(id);
      setPending(null);
      await refresh();
    } catch (reason) {
      setPending(null);
      setError((reason as Error).message);
    }
  }

  async function decide(action: Action, approve: boolean) {
    try {
      await api.decide(action.id, approve);
      await refresh();
      if (conversationId) setDetail(await api.conversation(conversationId));
    } catch (reason) {
      setError((reason as Error).message);
    }
  }

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="logo" aria-hidden="true" />
          <div>
            <strong>Clearance</strong>
            <small>Tidewell IT help desk</small>
          </div>
        </div>
        <PersonPicker people={people} current={personId} onChange={switchPerson} />
      </header>
      {error && (
        <div className="banner" role="alert">
          {error}
          <button type="button" className="secondary" onClick={() => setError(null)}>
            Dismiss
          </button>
        </div>
      )}
      <div className="layout">
        <Sidebar
          conversations={conversations}
          currentId={conversationId}
          approvals={approvals}
          onSelect={setConversationId}
          onDecide={decide}
        />
        {person && (
          <Chat
            key={`${personId}:${conversationId ?? "new"}`}
            person={person}
            detail={detail}
            pending={pending}
            examples={EXAMPLES[personId] ?? []}
            onSend={send}
            onOpenSource={setSource}
            onDecide={decide}
          />
        )}
        {source && <DocumentPanel api={api} source={source} onClose={() => setSource(null)} />}
      </div>
    </div>
  );
}
