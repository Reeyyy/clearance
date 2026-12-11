import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";
import type { Draft } from "../reply";
import type { Action, ConversationDetail, Person } from "../types";
import { Reply } from "./Reply";

interface Props {
  person: Person;
  detail: ConversationDetail | null;
  pending: { question: string; draft: Draft } | null;
  examples: string[];
  onSend: (text: string) => void;
  onOpenSource: (source: string) => void;
  onDecide: (action: Action, approve: boolean) => void;
}

export function Chat({ person, detail, pending, examples, onSend, onOpenSource, onDecide }: Props) {
  const [text, setText] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const busy = pending !== null;
  const messages = detail?.messages ?? [];

  // biome-ignore lint/correctness/useExhaustiveDependencies: scroll whenever the reply grows
  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [messages.length, pending]);

  function submit(event?: FormEvent) {
    event?.preventDefault();
    const question = text.trim();
    if (!question || busy) return;
    setText("");
    onSend(question);
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) submit(event);
  }

  const actionsFor = (toolUseIds: string[]) =>
    (detail?.actions ?? []).filter((a) => a.tool_use_id && toolUseIds.includes(a.tool_use_id));

  return (
    <main className="chat">
      <div className="messages">
        {messages.length === 0 && !pending && (
          <div className="welcome">
            <h1>How can IT help, {person.name.split(" ")[0]}?</h1>
            <p>
              Ask about Tidewell's policies or request access. Answers come only from documents you
              can read, and nothing changes until the right person approves it.
            </p>
            <div className="examples">
              {examples.map((example) => (
                <button
                  type="button"
                  key={example}
                  className="example"
                  onClick={() => onSend(example)}
                >
                  {example}
                </button>
              ))}
            </div>
          </div>
        )}
        {messages.map((message, index) =>
          message.role === "user" ? (
            // Messages have no id and never reorder, so their position is a stable key.
            // biome-ignore lint/suspicious/noArrayIndexKey: see above
            <p key={index} className="question">
              {message.blocks[0]?.text}
            </p>
          ) : (
            <Reply
              // biome-ignore lint/suspicious/noArrayIndexKey: see above
              key={index}
              blocks={message.blocks}
              actions={actionsFor(message.tool_use_ids)}
              onOpenSource={onOpenSource}
              onDecide={onDecide}
            />
          ),
        )}
        {pending && (
          <>
            <p className="question">{pending.question}</p>
            <Reply
              blocks={[...pending.draft.blocks.values()]}
              actions={pending.draft.actions}
              activity={pending.draft.activity}
              error={pending.draft.error}
              onOpenSource={onOpenSource}
              onDecide={onDecide}
            />
          </>
        )}
        <div ref={end} />
      </div>
      <form className="composer" onSubmit={submit}>
        <textarea
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={onKeyDown}
          placeholder="Ask about a policy or request access"
          rows={1}
          aria-label="Message"
        />
        <button type="submit" disabled={busy || !text.trim()}>
          Send
        </button>
      </form>
    </main>
  );
}
