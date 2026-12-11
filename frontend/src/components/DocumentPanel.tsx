import { useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import type { Api } from "../api";
import type { PolicyDocument } from "../types";

interface Props {
  api: Api;
  source: string;
  onClose: () => void;
}

/** Shows the cited document, scrolled to the cited section. */
export function DocumentPanel({ api, source, onClose }: Props) {
  const [slug, anchor] = source.replace("/documents/", "").split("#");
  const [policy, setPolicy] = useState<PolicyDocument | null>(null);
  const [error, setError] = useState<string | null>(null);
  const body = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setPolicy(null);
    setError(null);
    api
      .document(slug ?? "")
      .then(setPolicy)
      .catch((reason: Error) => setError(reason.message));
  }, [api, slug]);

  useEffect(() => {
    if (!policy || !anchor) return;
    const section = body.current?.querySelector(`#${CSS.escape(anchor)}`);
    section?.scrollIntoView({ block: "start" });
    section?.classList.add("cited");
  }, [policy, anchor]);

  return (
    <aside className="document-panel" aria-label="Source document">
      <header>
        <div>
          <h2>{policy?.title ?? "Loading"}</h2>
          {policy && (
            <p>
              {policy.owner} · updated {formatDate(policy.updated)}
            </p>
          )}
        </div>
        <button type="button" className="secondary" onClick={onClose}>
          Close
        </button>
      </header>
      {error && <p className="error">{error}</p>}
      {policy && (
        <div className="prose" ref={body}>
          <Markdown
            components={{
              h2: ({ children }) => <h2 id={slugify(String(children))}>{children}</h2>,
            }}
          >
            {policy.body}
          </Markdown>
        </div>
      )}
    </aside>
  );
}

/** Must match the anchors the backend makes in company.py. */
function slugify(text: string): string {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
}

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}
