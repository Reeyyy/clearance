import { readEvents } from "./sse";
import type {
  Action,
  Conversation,
  ConversationDetail,
  Person,
  PolicyDocument,
  ServerEvent,
} from "./types";

/** Calls the API as one person. The header stands in for single sign-on. */
export function apiFor(personId: string) {
  const headers = { "X-Person": personId, "Content-Type": "application/json" };

  async function request<T>(path: string, init?: RequestInit): Promise<T> {
    const response = await fetch(`/api${path}`, { ...init, headers });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(body.detail ?? `Request failed (${response.status})`);
    }
    return response.json() as Promise<T>;
  }

  return {
    conversations: () => request<Conversation[]>("/conversations"),
    conversation: (id: string) => request<ConversationDetail>(`/conversations/${id}`),
    startConversation: (text: string) =>
      request<Conversation>("/conversations", { method: "POST", body: JSON.stringify({ text }) }),
    document: (slug: string) => request<PolicyDocument>(`/documents/${slug}`),
    approvals: () => request<Action[]>("/approvals"),
    decide: (id: number, approve: boolean) =>
      request<Action>(`/actions/${id}/decision`, {
        method: "POST",
        body: JSON.stringify({ approve }),
      }),
    async *send(conversationId: string, text: string): AsyncGenerator<ServerEvent> {
      const response = await fetch(`/api/conversations/${conversationId}/messages`, {
        method: "POST",
        headers,
        body: JSON.stringify({ text }),
      });
      if (!response.ok || !response.body) throw new Error(`Request failed (${response.status})`);
      yield* readEvents(response.body);
    },
  };
}

export type Api = ReturnType<typeof apiFor>;

export async function listPeople(): Promise<Person[]> {
  const response = await fetch("/api/people");
  return response.json() as Promise<Person[]>;
}
