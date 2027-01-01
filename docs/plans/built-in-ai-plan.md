# Built-in AI — Plan

**Status:** planned 2027-01-01, nothing is built. **Decision tags:** every decision says `Decided by: User` or `Decided by: Agent`. Anything untagged is an Agent proposal until Phase 0 is signed off.

**Source:** the user's request of 2027-01-01 (**Decided by: User**):

- AI is built into the product, connected at the **deployment** level, the **organisation** level or **per person**.
- Deployment usage is monitored, so that organisations can be charged later or costs understood. Organisations can monitor theirs in the same way.
- Providers: Copilot (GitHub Copilot and Microsoft 365 Copilot, as separate options), Claude, OpenAI, Azure (added the same day), OpenRouter, and local AI through an OpenAI-compatible address.
- Uses: suggested text, and bulk creation and the other work the MCP server supports today.
- A person connects by signing in with their own account, in one box.

Related requirement: U-E-02 (AI help with requirement attributes such as reasoning, Recommended). `docs/requirements.md` has no requirement for connections, usage or charging; adding them is the user's action.

## Status / Resume Here

0 / 21 phases complete. Phase 0 is next; nothing else starts before it.

| # | Phase | Milestone | Status |
|---|-------|-----------|--------|
| 0 | Sign-off: the questions in section 6, and the spikes | - | [ ] |
| 1 | Connections, AI policy and which connection a request uses | A | [ ] |
| 2 | Provider adapters: Claude, OpenAI, Azure, OpenRouter, OpenAI-compatible, and a stub for tests | A | [ ] |
| 3 | Run service: streaming, cancelling, limits, no database connection held | A | [ ] |
| 4 | Usage ledger, prices, allowances and budgets | A | [ ] |
| 5 | Administration screens: server and organisation connections, policy and usage | A | [ ] |
| 6 | Writing help in text fields | A | [ ] |
| 7 | Personal connections: OpenRouter sign-in, and personal API keys | B | [ ] |
| 8 | Personal connections: GitHub Copilot sign-in | B | [ ] |
| 9 | Microsoft 365 Copilot, for writing help | B | [ ] |
| 10 | MCP server sign-in, so that Claude and ChatGPT connect without a pasted token | B | [ ] |
| 11 | Bulk creation with a preview | C | [ ] |
| 12 | Assistant engine: the MCP tools, run as the person, with confirmation of writes | C | [ ] |
| 13 | Assistant panel | C | [ ] |
| 14 | AI actions that modules register | C | [ ] |
| 15 | Charging: rates, statements and export | D | [ ] |
| 16 | Quality evaluation and performance | - | [ ] |
| 17 | Seeds, documentation, docs website and SOC 2 documents | - | [ ] |
| 18 | MCP verification with a fresh AI session | - | [ ] |
| 19 | Security review | - | [ ] |
| 20 | Local CI test review, run before the pull request | - | [ ] |

The first release is Milestones A to C (**Decided by: User**, 2027-01-01): everything except charging. Phases 16 to 20 are completed before it ships, whether or not Phase 15 (charging) is built by then.

## 1. What the providers allow (checked 2027-01-01)

Signing in with a personal account is not available for every provider. This decides the design of Phases 7 to 9.

| Provider | Personal sign-in from this product | What is offered instead |
|----------|------------------------------------|-------------------------|
| OpenRouter | **Yes.** OAuth with PKCE returns a key billed to the person's own credits; hosted callbacks are supported and a spending limit can be suggested | - |
| GitHub Copilot | **Yes.** GitHub OAuth; usage is billed to each person's Copilot subscription; multi-user servers are a documented use | - |
| Microsoft 365 Copilot | **Yes, for a work account**, through Microsoft Entra. Each person needs the Microsoft 365 Copilot licence. The [Chat API](https://learn.microsoft.com/en-us/microsoft-365/copilot/extensibility/api/ai-services/chat/overview) is a preview that Microsoft does not support in production; it returns text only, with no custom tools | Writing help only (Phase 9); for the rest, Copilot Studio through the MCP server, or an organisation connection to Azure OpenAI |
| Claude | **No.** Anthropic does not permit other products to offer Claude.ai login or to use Free, Pro or Max credentials for their users | A personal API key; Claude models through OpenRouter; or the person's own Claude client through the MCP server |
| OpenAI | **No, for a server.** ChatGPT plan usage is open to open-source and local apps, but its terms require tokens to be stored locally under the person's control, and requests to come from a runtime only that person controls | A personal API key; OpenAI models through OpenRouter; or ChatGPT through the MCP server |

Sources: [Claude Code legal and compliance](https://code.claude.com/docs/en/legal-and-compliance), [Agent SDK overview](https://code.claude.com/docs/en/agent-sdk/overview), [OpenRouter OAuth](https://openrouter.ai/docs/guides/overview/auth/oauth), [Copilot SDK GitHub OAuth](https://docs.github.com/en/copilot/how-tos/copilot-sdk/setup/github-oauth), [Sign in with ChatGPT terms](https://openai.com/policies/sign-in-with-chatgpt-terms/), [ChatGPT sign-in cookbook](https://developers.openai.com/cookbook/articles/sign-in-with-chatgpt).

Other findings:

- **Charging organisations.** Anthropic's [commercial terms](https://www.anthropic.com/legal/commercial-terms) allow the API to power a product for its customers (A.1) but forbid reselling the service without approval (D.4), and do not say whether passing on usage with a margin is resale. Each provider's position must be confirmed in writing before Phase 15 is switched on for a hosted service. The equivalent OpenAI, OpenRouter and GitHub terms have not been read.
- **Notice to users.** The same terms (D.3) require people to be told about the accuracy limits of outputs.
- **Claude through the OpenAI-compatible address** is [not recommended for production](https://platform.claude.com/docs/en/api/openai-sdk) and loses prompt caching and strict tool schemas, so Claude has its own adapter.
- **OpenRouter** returns [token counts and the cost](https://openrouter.ai/docs/guides/administration/usage-accounting) with each response, including streamed ones, and can [create keys with a spending limit](https://openrouter.ai/docs/guides/overview/auth/management-api-keys) through its API.
- **Microsoft 365 Copilot** ([terms](https://learn.microsoft.com/en-us/legal/m365-copilot-apis/terms-of-use)) accepts only requests on behalf of a signed-in person, so an organisation can permit it for its people but cannot connect one shared account. It needs seven permissions, including reading the person's mail, chats and sites. By default it draws on that work data; a way to switch this off is not documented. No token figures are documented.
- **Not confirmed:** whether Entra requires an administrator's consent for those permissions; whether the Copilot SDK runs in process or needs a separate runtime process (its documents disagree), whether a custom-tools-only session fully removes its file and shell tools, and OpenAI's usage reporting address. Phase 0 settles them.

## 2. A decision this plan reverses

`docs/solution-architecture.md` ("AI Integration Layer") records that the product has **no AI backend, model integration or inference dependency**, and that MCP is its whole AI strategy. The reasons were: no model cost, no inference availability to manage, no prompt-injection surface inside the product, and access control left to the existing roles. The options comparison plan repeats it ("The product calls no AI model").

The user's request reverses the first part. How each reason is answered:

| Original reason | Answer in this plan |
|-----------------|---------------------|
| Model cost | Usage ledger, allowances and hard limits exist **before** the first feature (Phase 4 precedes Phase 6) |
| Availability | AI is never in the path of a normal action: a provider failure disables the AI controls only |
| Prompt injection | Nothing an AI proposes is stored without a person's confirmation; one organisation per conversation; no tool reaches an outside address (section 3.4) |
| Access control | The AI acts as the person, through the same REST API and MCP tools, and never holds rights of its own |

MCP stays as the way to use a personal Claude or ChatGPT subscription, and Phase 10 makes it easier to connect. Phase 0 records the reversal in `docs/decisions.md`; Phase 17 updates the architecture document.

## 3. Design

### 3.1 Overview

```mermaid
flowchart LR
    UI["Browser<br/>writing help, bulk creation, assistant"] --> RUN["AI run service"]
    RUN --> POL{"Policy and<br/>allowance"}
    POL -- "refused" --> UI
    POL -- "allowed" --> AD["Provider adapter"]
    AD --> P["Claude, OpenAI, OpenRouter,<br/>OpenAI-compatible, Copilot"]
    RUN -- "assistant only, as the person" --> MCP["MCP server tools"]
    MCP --> API["REST API<br/>existing access checks"]
    RUN --> LED["Usage ledger"]
    LED --> DASH["Server and organisation usage"]
```

AI is a **core service** (`backend/app/services/ai/`), not a module: text fields, lists and every module use it. A module contributes through generic `ModuleDefinition` fields (Phase 14); no core file names a module.

### 3.2 Connections and which one is used

A **connection** is a provider, a credential, allowed models and an owner (the server, an organisation or a person).

```mermaid
flowchart TD
    A["AI request in an organisation"] --> B{"AI allowed by server,<br/>organisation and project,<br/>and person holds 'Use AI'?"}
    B -- "no" --> X["Not offered"]
    B -- "yes" --> C{"Personal connection,<br/>and organisation permits it?"}
    C -- "yes" --> U["Use personal"]
    C -- "no" --> D{"Organisation connection?"}
    D -- "yes" --> O["Use organisation's"]
    D -- "no" --> E{"Server connection,<br/>and organisation granted it?"}
    E -- "yes" --> S["Use server's"]
    E -- "no" --> N["Offer to connect an account,<br/>where permitted"]
```

- **No silent change of payer.** When the chosen connection fails or reaches its limit, the request stops with the reason. It never continues on another connection, because that changes who pays and which provider receives the content. A person may choose another permitted connection.
- **Policy levels.** The server grants its connection to an organisation. An organisation administrator turns AI on, and chooses providers, models and whether personal connections are permitted. A project can turn AI off. A child project follows its nearest ancestor's setting when it has none, and no lower level can permit what a higher one forbids.
- **Who may use it:** a "Use AI" permission in the existing fine-grained access control, grantable to people and groups alike.
- **Off on upgrade.** No existing organisation has content sent to a provider until its administrator turns AI on and acknowledges what is sent and to whom.
- **Small self-hosted deployment:** one server connection (from the server screen or an environment variable) and one switch, "Available to all organisations". The organisation's own switch still applies.
- **Secrets** use `EncryptedString`, are added to `ENCRYPTED_COLUMNS` and the disaster-recovery verification, and are never returned, logged, traced or exported. The screen shows the last four characters.
- **Outbound addresses:** an OpenAI-compatible address chosen by an organisation passes `net_guard` with the connection pinned to the checked address. Private addresses are refused unless the server operator sets up the connection, or lists the address as permitted for organisations.

- **Local AI** (Ollama, vLLM, LM Studio, llama.cpp and similar) keeps content inside the deployment. These servers share the OpenAI **Chat Completions** shape, but differ in ways the product must handle:
  - Most support the newer Responses API partly or not at all, so this adapter uses Chat Completions.
  - Tool use and structured output depend on the model. "Test connection" tries streaming, a tool call and a structured answer, and records what works; a feature the model cannot support is not offered, with the reason shown to the administrator. Writing help needs only text, so it works with the widest range of models.
  - The usable context can be small and is often set on the server. It is a field of the connection, and tool definitions and source text are limited to fit it.
  - Few requests run at once. The connection has its own limit, and further requests wait and say so.
  - There is no price. Cost is recorded as zero ("Local"), which is distinct from "Cost unknown"; an operator may set a rate per token to recover hardware cost. Token figures are estimated and marked when the server does not return them.
  - A key is optional, and an operator may supply a certificate authority for an internal certificate.

### 3.3 Usage, allowances and charging

- **Ledger:** one row per provider call: time (UTC), organisation, project, person, feature, connection and its owner level, provider, model, tokens (input, cached input, cache write, output, reasoning), cost, whether the cost was **reported** by the provider or **calculated** from the price table, outcome, duration. **Never prompt or response text.**
- **Prices** are rows with an effective date, so a price change does not alter past cost. A model with no price records tokens and shows "Cost unknown", never zero.
- **Interrupted calls count.** A cancelled or failed stream still costs money; it is recorded from the provider's figures, or estimated and marked so.
- **Allowances:** monthly, for the server connection as a whole, each organisation, and a person or group within an organisation. A warning at a set percentage, then a hard stop. An estimate is reserved before the call and settled after it, so parallel requests cannot pass the limit together. The period is the calendar month in UTC, and the screen says so.
- **Who sees what:**

| Viewer | Sees |
|--------|------|
| Server administrator | Cost and tokens of the server connection by organisation, model, feature and day; no people, project names or content (I-M-05) |
| Organisation administrator | All use in the organisation, by person, group, project, model and feature; personal connections show token counts only and are never charged, since the person pays their own provider |
| Person | Their own use |

- **Charging (Phase 15):** a rate per organisation (included allowance, then cost plus a percentage, or a fixed price), a monthly statement, CSV and API export. No payment processing, in line with question 7 of [horizontal-scaling-and-saas-plan.md](horizontal-scaling-and-saas-plan.md). Its Phase 11 (plans and usage) reads this ledger instead of creating another.
- **Reconciliation:** the recorded total can be compared with the provider's own invoice figure, entered or fetched, because a ledger that is used to charge must be checkable.

### 3.4 Safety rules

1. **A person confirms every write.** Suggested text is inserted by the person, bulk creation is previewed, and an assistant write is held until confirmed. An organisation may later permit chosen low-risk tools to run without confirmation (question 3).
2. **Approval actions keep the existing gate:** the organisation and project `allow_ai_approvals` settings, as for MCP. Confirming in the panel does not bypass it.
3. **One organisation per conversation.** The assistant uses a short-lived token for the person, restricted to that organisation (and project, when opened in one), so text in one customer's record cannot cause a read of another's.
4. **Record text is data.** It is marked as untrusted in the prompt. This reduces the risk and does not remove it, so the controls that matter are rules 1 to 3 and 5.
5. **No way out.** No tool fetches an address. AI output is rendered by the existing Markdown view, which loads no outside image, and links in it show their destination.
6. **Same fields as MCP.** Restricted fields are never sent. What a person cannot read, the AI cannot read.
7. **Attribution.** Content stored from an AI proposal is marked "AI-assisted" in the audit event with the provider and model. Values with a proposal basis (`models/assessment.py`) use `proposed`, as over MCP.
8. **Conversations** are private to the person, kept for a set period (question 2), and deleted with the account.

### 3.5 Reuse instead of a second implementation

| Need | Existing piece |
|------|----------------|
| Tools for the assistant | The MCP server and its toolsets (`mcp-server/toolsets.py`). About 130 tools are written there, so a second tool set in the backend would drift. The run service is an MCP client |
| Bulk creation | Record-table import: preview, row errors, then apply through each type's own create path (`RecordTableProvider`) |
| Long text fields | `markdown_fields` and `plain_text_fields`, the shared `MarkdownEditor` |
| Secrets, outbound checks | `EncryptedString`, `services/secret_keys.py`, `services/net_guard.py` |
| Long work | The background job queue for bulk creation; `heavy_work` for per-organisation limits |

## 4. Phase specs

### Phase 0. Sign-off and spikes

- **Why:** the connection rules, privacy defaults and provider limits shape every later phase. **Risk addressed:** building a sign-in a provider forbids, or a charge its terms forbid. **Outcome:** answers recorded with tags, and a short result for each spike.
- **Spikes:** (a) Copilot SDK from a multi-user server: process model, custom tools only, memory per person, usage figures returned; (b) OpenRouter sign-in end to end on a hosted and a local address; (c) streaming from the backend to the browser through nginx with a cancel; (d) the run service as an MCP client with a restricted token, measuring tool-definition tokens per toolset; (e) two or three local models on Ollama: which features each can support, and the smallest that is useful; (f) provider libraries against direct `httpx` calls, given the pinned `httpx` version.
- Spike (g), Microsoft 365 Copilot, needs a test tenant with a licence (from the user): consent, quality of writing help, whether work data can be kept out, limits reached.
- Spike (h), MCP server sign-in: what Claude and ChatGPT each require of a server (registration, return addresses, plans), and a maintained library for the authorisation server instead of our own protocol code.
- Read the OpenAI, OpenRouter and GitHub terms on charging customers. The user asks each provider where the terms are unclear.

### Phase 1. Connections, policy and resolution

- **Why:** every feature needs one answer to "may this person use AI here, and on whose account". **Risk addressed:** content sent to a provider the organisation did not choose; a leaked key. **Outcome:** tables, API and one resolver (`resolve_ai_connection`), with no provider call yet.
- Server, organisation and person connections; policy at each level; the "Use AI" permission; a test-connection action; audit events without the secret.
- **Bundles:** the organisation bundle carries the policy, never credentials or personal connections (reason: secrets). The project bundle carries the project setting. An import never turns AI on.
- **Tests:** every branch of the resolver; isolation between organisations; no change of payer on failure; a secret absent from every response, log and audit event; key rotation; private addresses refused; ancestor fallback; a group grant equals a personal one.

### Phase 2. Provider adapters

- **Why:** features must not know which provider answers. **Risk addressed:** provider-specific behaviour spread through the product. **Outcome:** one interface: stream text, call tools, return structured output, report usage, normalise errors.
- Claude through its own API with prompt caching; OpenAI through the Responses API; OpenRouter; any OpenAI-compatible address (local AI) through Chat Completions, with the capability test of section 3.2.
- **Azure** (Microsoft Foundry, which includes Azure OpenAI) is a named provider for server and organisation connections, for organisations that buy AI through their Microsoft agreement. It reuses the [OpenAI adapter](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/responses) for OpenAI models and the Claude adapter for [Claude deployments](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-claude). The form asks for the resource address, deployment names and an API key or Entra application. Cost is calculated from a price table the organisation can set to its negotiated rates.
- Models come from the provider's list, filtered by policy. Two configurable defaults: **Fast** (writing help) and **Capable** (assistant, bulk creation). No model name is fixed in code.
- A model that lacks tool use or structured output is not offered for features that need it.
- A stub provider, scripted and deterministic, for tests, Storybook, Playwright and demonstrations.
- **Tests:** one contract suite run against every adapter with recorded responses: streaming, tools, limits reached, invalid key, timeout, refusal, cut-off output, usage figures. For local AI also: no tool support, no usage figures, a small context, a slow first answer while the model loads. The suite is run once manually against a real Ollama server.

### Phase 3. Run service

- **Why:** a model call lasts seconds to minutes; an ordinary request holds a thread and a database connection. **Risk addressed:** a few AI users exhausting the connection pool for everyone. **Outcome:** a run that streams, can be cancelled, and holds no database connection while it waits.
- States: queued, running, waiting for confirmation, completed, cancelled, failed. A run interrupted by a restart is marked failed with its usage recorded.
- Limits for each run (duration, output, tool steps) and for simultaneous runs per person and organisation.
- Prometheus metrics by provider, feature and outcome, with no organisation label. Traces never carry prompt text.
- **Tests:** the pool stays free with many slow stub runs; cancel stops the provider call; a closed browser tab; restart during a run.

### Phase 4. Usage ledger, prices, allowances

- **Why:** the user asked for monitoring, and a feature released before it has unknown cost. **Risk addressed:** an unexpected invoice; a ledger that cannot be trusted for charging. **Outcome:** section 3.3, except charging.
- Daily totals are kept for fast screens. Detail rows have a retention period; totals are kept longer.
- Warning notifications go to the connection's administrators through `services.notifications.notify`.
- Ledger tables are operational data, not in bundles (reason recorded in `docs/decisions.md`).
- **Tests:** parallel requests at the edge of an allowance; price change across a date; unknown price; cancelled stream; month boundary in UTC; server administrator sees no person or project.

### Phase 5. Administration screens

- **Why:** connections and cost must be manageable without an engineer. **Risk addressed:** an administrator turning AI on without knowing what is sent. **Outcome:** an **AI** section in server management and organisation administration: connections, policy, allowances, usage with charts and CSV export.
- Turning AI on requires an acknowledgement naming the provider and the kinds of content sent, as the AI approval setting does today.
- An organisation that has not been granted AI is not shown the section.
- Follows the `frontend-ui` skill and the style guide; charts have a table alternative.
- **Tests:** Storybook for each state; Playwright for connecting (stub), turning on, reaching an allowance, and the usage screen.

### Phase 6. Writing help

- **Why:** U-E-02, and the smallest feature that proves the whole path. **Risk addressed:** unreviewed AI text in a controlled record. **Outcome:** an AI menu on every long text field of every type, through the shared editor.
- Actions: Draft, Improve, Shorten, Correct spelling and grammar, Suggest reasoning, and a free instruction. The context is the record being edited and its type's field guidance; the person can see what is sent.
- The result is shown beside the original with the differences marked: Insert, Replace, Try again, Discard. Nothing is saved until the person saves the form.
- On request only. Text suggested while typing is not included: it sends content continuously and multiplies cost (question 4).
- **Tests:** each action with the stub; the AI menu absent where not permitted; a locked record; keyboard and screen reader use; AI-assisted mark in the audit event.

### Phase 7. Personal connections: OpenRouter and API keys

- **Why:** the user asked for a box where a person signs in with their own account. **Risk addressed:** a person pasting keys where a safe sign-in exists; a sign-in request forged by another site. **Outcome:** an **AI account** card in Preferences: "Connect OpenRouter" (sign-in), or an API key for Claude or OpenAI.
- PKCE with S256, single-use state bound to the session, exact callback address. A suggested spending limit is sent.
- The card explains that a Claude or ChatGPT **subscription** is used through the MCP server, and links to the instructions (the sign-in of Phase 10 once it is built).
- The screen names the organisations that permit personal connections. Disconnecting deletes the credential and links to the provider's own revoke page.
- **Tests:** state reuse, wrong session, cancelled sign-in, organisation permission withdrawn, account deactivation deleting the credential.

### Phase 8. Personal connections: GitHub Copilot

- **Why:** the user named Copilot, and many organisations already pay for it. **Risk addressed:** the SDK's default tools reach the server's files and shell. **Outcome:** "Connect GitHub Copilot" on the same card, if spike (a) passes.
- Separate from Microsoft 365 Copilot (Phase 9); each is named in full on every screen, never "Copilot" alone.
- The runtime, if separate, is an optional container with no secrets, no file mounts, custom tools only and IPv6 support, reachable from the backend only.
- The operator registers a GitHub application for their deployment. Without one, the option is not shown.
- Personal connections only, until a supported organisation-level method is confirmed.
- If the spike cannot prove that file and shell tools are absent, this phase stops and returns to the user.
- **Tests:** session isolation between two people; built-in tools refused; token refresh and revocation.

### Phase 9. Microsoft 365 Copilot

- **Why:** organisations that already license it may prefer it to another provider (**Decided by: User**: both Copilot products, as separate options). **Risk addressed:** text from a person's private mail or chats entering a shared record unnoticed; a feature that depends on a preview. **Outcome:** an organisation administrator enters their Entra application and permits it, and each licensed person connects their work account on the same card.
- Writing help only. Bulk creation and the assistant need structured output and tools, which the API does not document, so they use another permitted connection or state that none is available. This follows from the connection's recorded capabilities (section 3.2), with no special case.
- Marked **Preview**, off by default, with web search off on every request. The source references Copilot returns are shown beside the suggestion, with a notice that it may draw on the person's own mail, chats and files.
- Usage records requests, with tokens marked as not reported and cost as "Included in licence".
- If the API is withdrawn or spike (g) fails, the phase is dropped with the reason recorded, and the alternatives in section 1 are documented.
- **Tests:** contract suite for text and streaming; person without a licence; consent missing or withdrawn; wrong tenant; a limit reached; absent from bulk creation and the assistant.

### Phase 10. MCP server sign-in

- **Why:** provider terms prevent this product from using a person's Claude or ChatGPT subscription, but that person's Claude or ChatGPT may sign in to this product. Claude supports this on [every plan](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp). Today a token is pasted manually, which suits developers only. **Risk addressed:** long-lived tokens copied between applications; faults in an authorisation server. **Outcome:** a person adds the server address in Claude or ChatGPT, chooses Connect, signs in to ReqTrackManager and approves.

```mermaid
sequenceDiagram
    participant C as Claude or ChatGPT
    participant B as Browser
    participant R as ReqTrackManager
    participant M as MCP server
    C->>B: open the sign-in page
    B->>R: sign in (password, two-factor or SSO)
    R->>B: approve: client, organisations, read or write
    B->>C: one-time code
    C->>R: exchange the code for tokens
    C->>M: tool calls with the access token
    M->>R: forwarded as the person
```

- The backend is the authorisation server; the MCP server holds no credentials, as today. It uses the existing sign-in, including two-factor and SSO.
- OAuth 2.1 with PKCE, exact return addresses, short-lived access tokens and single-use refresh tokens, stored as hashes. Reuse of a refresh token ends the connection.
- The approval page names the client and lets the person choose organisations, optionally projects, and read-only or read and write. A connection never exceeds the person's own rights, and approvals keep their existing gate.
- Connected applications are listed in Preferences and can be disconnected. Organisation administrators see and can revoke those that reach their organisation, and may turn the feature off, as for personal access tokens.
- Personal access tokens keep working for other clients and integrations.
- **Self-hosted deployments are the usual case, so the product explains reachability where people connect (Decided by: User).** Claude's web, desktop and mobile applications call a custom connector from Anthropic's servers, not from the person's computer, so the MCP server must be reachable from the internet. A client that runs on the person's computer, such as Claude Code, needs only the local network.
  - **Help text**, always shown beside the server address on the AI account card and in the connection guide: which clients need an internet address, which do not, and the access token as the alternative.
  - **Warning**, shown when `MCP_SERVER_PUBLIC_URL` is plainly not public (`localhost`, a private or link-local address, a name without a domain or ending in `.local` or `.internal`, or not HTTPS): "This server's address appears to be available only on your private network. Claude's web, desktop and mobile applications cannot connect to it. Use a client that runs on your computer, or ask your administrator."
  - **No warning is not a promise.** A public-looking name can still be behind a firewall or VPN, and the product cannot test this from inside, so the help text stays and never states that the address is reachable.
  - **Server administrators** see the same warning in server management, with the setting to change, a link to the deployment guide, and the risk of exposing the server to the internet. The product does not recommend exposing it only for this purpose.
  - The wording names ChatGPT once spike (h) confirms its behaviour.
- **Tests:** code reuse, wrong verifier, unregistered return address, refresh token reuse, organisation limits, revocation, account deactivation and password reset; the warning for each kind of private address (IPv4, IPv6, name, no HTTPS) and its absence for a public one; Storybook for both states; Playwright for approval, disconnection and the warning; a manual connection from Claude and from ChatGPT.

### Phase 11. Bulk creation

- **Why:** the user named it; creating many records is where AI saves the most time. **Risk addressed:** dozens of wrong or duplicate records stored at once. **Outcome:** "Create with AI" on each importable list: paste text or attach a document, review the proposed rows in a grid, edit or remove rows, then create.
- The AI returns rows in the type's import format, and the existing import preview and apply do the rest, so each type's validation, approval gate and audit apply with no per-type code.
- Possible duplicates are flagged against existing records. Each row cites the passage it came from.
- Runs as a background job with progress. Limits on source size and rows per run.
- **Tests:** an importable type from core and from a module; invalid rows; duplicates; instructions inside the source document ignored in effect (nothing stored without confirmation); oversized source.

### Phase 12. Assistant engine

- **Why:** what MCP offers today, for people with no AI client of their own. **Risk addressed:** a second tool set with different rules; a misled AI acting with the person's rights. **Outcome:** a conversation that reads freely within the person's rights and holds each write for confirmation.

```mermaid
sequenceDiagram
    participant H as Person
    participant R as Run service
    participant M as Model
    participant T as MCP server
    H->>R: request
    R->>M: request, context, tools
    M->>R: read tool call
    R->>T: call, as the person
    T-->>R: result
    R->>M: result
    M->>R: write tool call
    R->>H: proposed change
    H->>R: confirm, edit or decline
    R->>T: call, if confirmed
    R-->>H: outcome with record codes
```

- Whether a tool writes comes from the tool manifest (`mutates`) or the tool's own declaration. An undeclared tool is treated as a write.
- Toolsets are chosen from the page and its enabled modules, to limit the cost of tool definitions.
- Related writes are confirmed as one group. A later step can refer to a record an earlier step creates.
- The audit event says "via assistant" and names the model. The channel meets the same approval gate as `mcp`.
- **Tests:** token limited to one organisation and expiring; a write never runs unconfirmed; changed arguments need a new confirmation; approval gate; a record containing hostile instructions; rights removed during a conversation.

### Phase 13. Assistant panel

- **Why:** the engine needs a screen that suits the product. **Risk addressed:** a chat that hides what it changed. **Outcome:** a side panel on every organisation and project page that knows the current page, shows each proposed change as a before and after view, and links each created record by its code.
- Shows the connection in use, the cost where the viewer pays or administers, and the accuracy notice. History, delete and stop.
- **Tests:** Storybook for each state, long text included; Playwright for read, confirm, decline, cancel and a phone width.

### Phase 14. AI actions that modules register

- **Why:** useful actions differ by type, and a core list of them would break the module boundary. **Risk addressed:** per-module AI code and prompts in core. **Outcome:** `ModuleDefinition.ai_actions` (key, label, record types, instructions, context, output kind) and `ai_field_guidance`; each appears in the record's actions menu with no core change.
- First actions: check a requirement for ambiguity and testability; suggest links; summarise a record and its comments; draft scores for a comparison with the `proposed` basis.
- **Tests:** registration checks; an action of a disabled module absent; suggested links stay proposals.

### Phase 15. Charging

- **Why:** the user wants to be able to charge organisations. **Risk addressed:** a disputed or impermissible charge. **Outcome:** section 3.3, charging. Off by default. The documentation states that the operator must confirm each provider's terms.
- **Tests:** rate change in mid-month; included allowance; a statement equals its ledger rows; a closed month does not change.

### Phase 16. Quality evaluation and performance

- **Why:** a prompt or model change can lower quality with no test failing. **Risk addressed:** unnoticed regressions, and load from long runs. **Outcome:** a small evaluation set for each feature with a scoring script, run on demand against a real provider with the operator's key, never in CI.
- Performance with the stub provider: simultaneous runs at T2 and T3, ordinary request times while they run, ledger and usage screens with a year of data. Statement ceilings for AI write paths.

### Phase 17. Seeds and documentation

- **Why:** operators must know what is sent and what it costs. **Risk addressed:** undocumented data flow. **Outcome:** documents match the product.
- Both seed scripts (stub connection, usage history). Docs website: set-up at each level, personal accounts, what is sent, costs, limits, and a local AI guide (a worked Ollama example, reaching it from the containers, tested models). README, `docs/modules.md`, `docs/mcp-server.md`, `docs/solution-architecture.md`.
- SOC 2: vendor and subprocessor policy (each provider, its data use and retention), data classification, encryption, access control, logging, retention, risk assessment, control matrix.

### Phase 18. MCP verification

- **Why:** the assistant relies on tool descriptions and write declarations. **Risk addressed:** a tool that a client rejects or misuses. **Outcome:** a fresh AI session tries each new or changed tool, and the built-in assistant completes the same tasks. Local data and a temporary token only; results in `docs/decisions.md`.

### Phase 19. Security review

- **Why:** the plan adds outbound content, credentials, sign-in flows and AI that acts for a person. **Risk addressed:** those, and vulnerable dependencies. **Outcome:** every alert and finding fixed (Dependabot, CodeQL, `pip-audit`, `npm audit`, Bandit, Semgrep, Gitleaks, image scan), and an identify, verify, remediate review recorded.
- Specific attacks: hostile text in records, imported files and comments; content leaving through links or images; reads across organisations; forged sign-in callbacks; the MCP authorisation server (stolen codes, return addresses, a misleading client name); request forgery through a custom address; bypassing an allowance; secrets in logs and errors; Copilot runtime escape.

### Phase 20. Local CI test review

- **Why:** a plan closed without the whole pipeline has left CI failing. **Risk addressed:** a failing first run. **Outcome:** every job in `.github/workflows/` that can run locally passes before the pull request; skipped jobs are listed with reasons.

## 5. Decisions

| # | Decision | By |
|---|----------|----|
| D1 | AI can be connected by deployment, organisation and person | User |
| D2 | Usage is monitored at deployment and organisation level, in a form that can be charged later | User |
| D3 | Providers: GitHub Copilot and Microsoft 365 Copilot as separate options, Claude, OpenAI, Azure, OpenRouter, and local AI | User |
| D4 | Suggested text, bulk creation and the work MCP supports today | User |
| D5 | Personal sign-in where the provider allows it (OpenRouter, GitHub Copilot, Microsoft 365 Copilot); Claude and OpenAI by API key | User |
| D6 | Local AI uses one general OpenAI-compatible connection (address, optional key, model), instead of an adapter for each local server | Agent |
| D7 | The assistant uses the MCP server's tools instead of a second set | Agent |
| D8 | Bulk creation uses the import preview and apply | Agent |
| D9 | The ledger and allowances are built before the first feature | Agent |
| D10 | A failed or exhausted connection never falls back to another payer | Agent |
| D11 | Small adapters of our own instead of a gateway product: few providers, and a gateway would hold every credential | Agent |
| D12 | Personal connections are used with an organisation's content only when its administrator permits them | User |
| D13 | The first release is Milestones A to C | User |
| D14 | Microsoft 365 Copilot is limited to writing help while its API has no custom tools or structured output | Agent |
| D15 | "Azure Copilot" is read as Azure OpenAI and Microsoft Foundry models, as an organisation or server connection | Agent |
| D16 | The MCP server gains a sign-in flow, so Claude and ChatGPT connect with a person's own subscription and no pasted token. This reverses the earlier choice not to build one | User |
| D17 | ChatGPT plan use through a token kept in the browser is not pursued | User |
| D18 | Use of a personal connection is never charged to an organisation or person | User |
| D19 | The product warns, where people connect, that hosted AI applications cannot reach a server on a private network | User |

## 6. Questions for Phase 0

Sign-in, the two Copilot products, personal connections and the first release are answered (D3, D5, D12, D13). Still open:

1. **Order of connections** when several exist. Recommended: personal, organisation, server.
2. **Conversation retention.** Recommended: 30 days by default, set by the organisation, and deletable by the person. Administrators see usage, never conversations.
3. **Writes without confirmation.** Recommended: none in this plan; consider an organisation setting for low-risk tools (comments, tags) after real use.
4. **Suggestions while typing.** Recommended: not in this plan.
5. **Charging shape.** Recommended: an included allowance, then cost plus a percentage.
6. **Price table upkeep.** Recommended: shipped defaults with each release, which the server administrator can change; OpenRouter's reported cost is used directly.
7. **Microsoft 365 test tenant.** Is one with a Copilot licence available for spike (g)? Without it, Phase 9 cannot be verified.

## 7. Risks

| Risk | Handling |
|------|----------|
| A provider changes its sign-in terms, as happened in 2026 | Each sign-in is a separate adapter that can be switched off; API keys and MCP remain |
| Hostile text in a record misleads the assistant | Section 3.4; residual risk stated in the documentation |
| Customer content reaches a provider without the customer's agreement | Off by default, acknowledgement, provider shown on every AI screen, local model option |
| Unexpected cost | Allowances with reservation, limits per run, warnings |
| Calculated cost differs from the invoice | Reported cost where available, dated prices, reconciliation |
| People accept poor suggestions | Differences shown, sources cited, AI-assisted mark, separation of duties unchanged |
| The MCP server becomes necessary for the assistant | Stated in the deployment documents; without it, only the assistant is unavailable |
| Large first release (Milestones A to C) | Milestone A is complete and usable on its own, so the release can be cut there; either Copilot phase can be dropped without affecting the rest |
| Microsoft 365 Copilot is a preview with terms that can change | Separate adapter, off by default, marked Preview; Azure OpenAI and Copilot Studio documented as alternatives |

## 8. Standing checklist per phase

Backend test per behaviour, Storybook and Playwright for each screen, `frontend-ui` skill and formal wording, people and groups on parity, UTC for recorded times, bundle entry or stated reason for each table and column, long-text declarations, explicit `ORDER BY`, both seed scripts, `docs/decisions.md` with tags, relevant SOC 2 policy read first, the docs website judged, `mypy` and `scripts/check_*.py` clean, one `pytest` invocation at a time, no plan references in source. The user commits.

When the table reads 21/21: move this file to `docs/plans/completed/` and run `scripts/check_doc_links.py`.
