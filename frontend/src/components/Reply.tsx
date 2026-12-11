import Markdown from "react-markdown";
import type { Action, Block, Citation } from "../types";
import { ActionCard } from "./ActionCard";

interface Props {
  blocks: Block[];
  actions: Action[];
  activity?: string | null;
  error?: string | null;
  onOpenSource: (source: string) => void;
  onDecide: (action: Action, approve: boolean) => void;
}

/** One reply from Clearance: its answer with numbered citations, then any action cards. */
export function Reply({ blocks, actions, activity, error, onOpenSource, onDecide }: Props) {
  const sources = uniqueSources(blocks);
  const number = (source: string) => sources.findIndex((s) => s.source === source) + 1;
  const markdown = blocks.map((block) => withMarkers(block, number)).join("");

  return (
    <div className="reply">
      {markdown && (
        <div className="prose">
          <Markdown
            components={{
              a: ({ href, children }) =>
                href?.startsWith("/documents/") ? (
                  <button type="button" className="marker" onClick={() => onOpenSource(href)}>
                    {children}
                  </button>
                ) : (
                  <a href={href} target="_blank" rel="noreferrer">
                    {children}
                  </a>
                ),
            }}
          >
            {markdown}
          </Markdown>
        </div>
      )}
      {activity && <p className="activity">{activity}…</p>}
      {error && <p className="error">{error}</p>}
      {actions.map((action) => (
        <ActionCard key={action.id} action={action} onDecide={onDecide} />
      ))}
      {sources.length > 0 && (
        <ol className="sources">
          {sources.map((source, index) => (
            <li key={source.source}>
              <button type="button" className="source" onClick={() => onOpenSource(source.source)}>
                <span className="source-number">{index + 1}</span>
                {source.title}
              </button>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

function uniqueSources(blocks: Block[]): Citation[] {
  const seen = new Map<string, Citation>();
  for (const citation of blocks.flatMap((block) => block.citations)) {
    if (!seen.has(citation.source)) seen.set(citation.source, citation);
  }
  return [...seen.values()];
}

/** Put the block's citation numbers at its end, as links the renderer turns into buttons. */
function withMarkers(block: Block, number: (source: string) => number): string {
  const unique = [...new Set(block.citations.map((c) => c.source))];
  if (unique.length === 0) return block.text;
  const markers = unique.map((source) => `[${number(source)}](${source})`).join("");
  return block.text.replace(/(\s*)$/, `${markers}$1`);
}
