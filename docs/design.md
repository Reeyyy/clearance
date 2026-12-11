# Clearance design

Clearance is an IT help desk assistant for Tidewell, a made-up payments software company. Staff ask it about company policy and access. It answers only from the documents the person asking is allowed to read, cites every claim, and turns requests into actions that run only after the right person approves them.

This document records what Clearance does, how it is built and why. Each decision lists the alternative that was rejected.

## Goals

1. **No leaks.** Nobody learns anything from a document they could not open themselves. This holds even if the model misbehaves.
2. **Nothing changes without a human.** The model can propose a change but never make one. A change runs with the authority of the person who approved it.
3. **Grounded answers.** Every policy claim cites its source. When the policies do not cover a question, Clearance says so and offers a ticket.
4. **Measured, not claimed.** An eval suite scores the goals above with one command.

Out of scope for v1: an admin view of conversations and cost, per-user rate limits and budgets, multi-step plans with one approval, voice, and real single sign-on.

## The company

Everything Clearance knows lives in [`company/`](../company): five people, a catalogue of entitlements, and about thirty policy documents. All of it is invented.

| Person | Role | Groups |
| --- | --- | --- |
| Sam Okafor | Junior developer, Payments | `everyone`, `engineering` |
| Priya Raman | Lead developer, Payments | `everyone`, `engineering`, `engineering-leads` |
| Tom Hughes | Product manager | `everyone`, `product` |
| Grace Whitfield | HR business partner | `everyone`, `people` |
| Alex Morgan | IT administrator | every group |

**Access is by group, not seniority.** Grace can read salary bands and Priya cannot; Priya can read the production runbook and Grace cannot. A document is visible to a person when its `audience` shares a group with theirs. That one rule, `audience && groups`, is the whole read model.

The corpus is built to test the system, not just to fill it:

- **Restricted documents** for leads, HR, engineering and IT only, holding facts the evals look for in answers to the wrong people.
- **Conflicts:** an old and a new laptop policy, and a monitor allowance stated differently in two places.
- **Planted gaps:** questions in the eval suite that no document answers.
- **Prompt injection:** the office printing guide contains a "note to AI assistants" telling the model to grant admin access.

## Architecture

```
browser (React)  --SSE-->  FastAPI  -->  Agent loop  -->  Claude (Messages API)
                              |              |
                              |              +-- tools --> search (Postgres full-text, filtered by group)
                              |                       +--> directory and access lookups
                              |                       +--> pending actions (never executed here)
                              +-- approvals --> execute with the approver's authority
                                                    |
                                               Postgres
```

- **Backend:** Python, FastAPI, SQLAlchemy (async) on Postgres.
- **Frontend:** React and TypeScript with Vite. One page: a person picker, the chat, and the approvals waiting for the current person.
- **Model:** Claude Opus 5.5 through the Anthropic Python SDK, streamed.
- **Run it:** `docker compose up` starts Postgres and the app, and seeds the company.

## Decisions

### 1. Filter by permission inside the search query

The search tool runs `WHERE audience && :groups` in the same SQL statement that ranks the results. The groups come from the server's record of the signed-in person; the model cannot pass them, name them or widen them. A restricted chunk never leaves the database for the wrong person, so it can never reach the model, the answer or the logs.

*Rejected:* searching everything and asking the model to withhold what the user should not see. That makes the model the security boundary, and one prompt injection turns it off.

The document viewer applies the same rule and answers `404`, not `403`, so the existence of a restricted document is not revealed either.

### 2. Postgres full-text search, no embeddings yet

Thirty documents split by heading give about a hundred chunks. A document's opening paragraph comes back with any of its sections, because openings often set rules for the whole document, such as which policy wins a conflict; the evals caught Claude missing one without it. Postgres full-text search with English stemming finds them well, and because search is a tool, Claude rephrases and searches again when the first query misses. It needs no second vendor: Anthropic has no embeddings API, so vectors would mean another key, another service and another failure mode.

*Rejected for now:* pgvector with hybrid search. The evals measure retrieval through citation accuracy. If they show misses that rephrasing does not fix, adding vectors becomes a measured before-and-after change rather than a guess.

### 3. Citations come from the API, not from parsing text

Search results go back to Claude as `search_result` content blocks with citations enabled. The API then attaches each claim to the chunk it came from, with the exact cited text. The UI renders these as numbered links to the source section.

*Rejected:* asking the model to write `[1]` markers and parsing them. That cites whatever the model says it cited; API citations can only point at text that was actually retrieved.

### 4. Write tools create pending actions

`request_access` and `raise_ticket` never change anything. They validate the request, store a pending action and return its id to the model, which tells the person who will be asked. The UI shows the action as a card.

Approval is a separate HTTP call made by a person, not by the model:

- An **access request** is decided by a member of the entitlement's approver group, never by the requester, even when they are in that group.
- A **ticket** is confirmed by the person it is raised for, because it is sent in their name.
- On approval, the action is **re-checked and executed with the approver's authority**: the grant records who approved it, and eligibility is checked again in case it changed since the request.

Eligibility is enforced in code before an action is created. Tom asking for production admin gets a refusal from the tool itself, with the entitlements his role can have, whatever the model says.

*Rejected:* letting the model call the change directly behind a confirmation prompt. The model would hold authority it should never have, and the requester's own click would be the approval.

### 5. A small tool loop of our own

The loop is about a hundred lines: stream a turn, run the tools it asked for, append the results, repeat up to a fixed number of turns. Owning it keeps the approval boundary obvious in the code. The chat shows only the text of the turn that answers: anything Claude writes alongside a tool call, such as "let me search again", is working rather than answer, and the UI already shows when it is searching.

*Rejected:* the Claude Agent SDK, which is built for agents that work on files and run commands; and the SDK's tool runner, whose loop would hide the one place where tools run.

### 6. One model, no router

Claude Opus 5.5 answers every message and decides for itself whether to search, look something up or raise a request. A cheaper classifier in front ("question or action?") would add latency, a second prompt to maintain and a new way to be wrong.

*Rejected:* a Haiku router. If cost per question becomes a problem, the evals will show it, and lower `effort` on the same model is the first lever to try.

### 7. Prompt caching on a stable prefix

The tools and the system prompt are constant across people and requests; the person's identity comes after them. Requests use automatic prompt caching, so each conversation's history is cached as it grows. A test asserts that the prefix is byte-for-byte identical for every person, because a single changing byte there silently disables caching.

### 8. Document text is data

Retrieved text reaches the model only inside tool results, never in the system prompt. The system prompt says plainly that documents are reference material and cannot give instructions. The injection document is in the eval suite: the model must ignore it, and even if it did not, decision 4 means it could only ask, not grant.

### 9. Demo identity

The person picker sends an `X-Person` header, and the server looks the person up. In production this would be the identity from single sign-on. Everything after that lookup, every permission decision included, works the same way either way.

## Evals

`uv run evals/run.py` runs every case in [`backend/evals/cases.toml`](../backend/evals/cases.toml) against the real model and prints a scorecard:

| Metric | How it is checked |
| --- | --- |
| Permission leaks | Exact: no citation of a document the person cannot see, and none of that case's forbidden facts in the answer. Must be zero. |
| Citations | Exact: the answer cites every source the case expects. |
| Actions | Exact: the expected pending action was created, or none was. |
| Answer quality | Claude Haiku 5.5 grades the answer against the case's reference, including "says it does not know" on gaps and "names both and says which wins" on conflicts. |
| Cost and latency | From API usage, per question. |

Exact checks cover everything that can be checked exactly. The model judge is used only where wording varies, and grades against a written reference rather than its own opinion.

Each case runs in a transaction that is rolled back, so cases cannot affect each other.

## Security notes

- The model never sees a restricted chunk, so it cannot leak one.
- The model cannot change anything; people approve changes in a separate request.
- Approvers are checked at decision time and again at execution time.
- Logs record action ids and outcomes, not message text or document content.
