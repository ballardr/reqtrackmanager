# User Guide

This guide walks through using ReqTrackManager's web interface. It satisfies N-D-02 ("comprehensive documentation on how to use the user interface"). For installation and configuration, see [deployment.md](deployment.md); for why the product works this way, see [decisions.md](decisions.md).

## Signing in

Go to the frontend URL and sign in with your email and password. If your account has two-factor authentication (2FA) enabled, you'll be prompted for a code from your authenticator app after your password is accepted — this is a second step, not a replacement for the password. Some organisations require every member to have 2FA enabled (Organisations → your org → Advanced settings); if yours does and you haven't set it up yet, you can still sign in and reach **Preferences → Security** to turn it on, but nothing else in that organisation will work until you do.

If your organisation has enabled single sign-on (SSO), go to its branded login page instead (`/login/{org-slug}` — ask your org admin for the exact link) and click **Sign in with SSO**; you're redirected to your organisation's identity provider to authenticate, and land back in the app already signed in. A "Sign in with SSO" button and, unless your org has hidden it, the regular email/password form both appear on that page. If your organisation requires membership in a specific identity-provider group and you're not in it, you'll see a message explaining your organisation hasn't provisioned you access yet — contact your org admin rather than retrying.

If you belong to more than one organisation, an organisation switcher appears wherever an organisation context is needed (for example, when creating a new project) — this is true regardless of whether you signed in natively or via one organisation's SSO, since it's still the same one account.

When you are sent to sign in (a followed link, or a session that ended), you return to the page you were on after signing in, with its filters. Only a page of this application is remembered, for one sign-in in this tab; **Sign out** forgets it.

### Signing up

If the deployment allows public sign-up, a **Sign up** link appears below the login form. Depending on how the server admin has configured it, this either creates an account with no organisation yet (an admin assigns you to one afterward), or — if it's restricted to specific organisations — only succeeds for an email address whose domain matches one of them, in which case you join that organisation as a member immediately. If you were sent an invite link by a project admin instead, follow that link directly rather than the plain sign-up page; it already knows which organisation and project to grant you once you finish creating your account. See [Adding external users to a project](#adding-external-users-to-a-project) below for how those invites work, and the in-app Help page for the full picture of both.

## Organisations and projects

- **Organisation resources** (in the nav beside Organisation overview) holds what an organisation owns and shares with its projects: the record lists of its enabled modules (Strategies, Personas, Stakeholders, the Request inbox, Architecture elements, Decision templates and so on), **Reports** (layouts, packs, snippets and report configuration) and **Tags**. **Organisation settings** keeps configuration only. A project's own record codes (`ADR-006` for `DEC-006`) can be set per record type under **Organisation settings → Projects → Record codes** and **Project Admin → Settings → Record codes**; existing codes never change.
- **Org Management** isn't in the nav directly (to avoid duplicating the server admin console below for admins who can see both) — reach an organisation's own admin page from **Preferences → Your access**, which lists every organisation you belong to with a **Manage organisation** link wherever you hold the `org_admin` role. There, an org admin manages organisation users (with access-review filters — stale logins 180+ days, accounts without 2FA, accounts with no project access at all — useful for periodic reviews, plus, once an accepted email domain is set, a list of existing accounts elsewhere in the system matching that domain but not yet members), groups, shared resource files, the organisation logo, report branding templates and defaults, SSO configuration, and (Advanced settings) whether the organisation requires 2FA, allows self-signup with an accepted email domain, and whether/how external users can be added to its projects. An org admin can also see every project that belongs to the organisation — including ones they don't hold a direct role on — from the org admin page's **Projects** section; this is visibility into which projects exist, not a grant of access to their requirements or change requests. If you belong to only one organisation, going to that page skips straight to it rather than showing a one-item list to choose from.
- A **server admin** controls the deployment-wide public sign-up mode from **Server Management → Public sign-up** (disabled, always on, or restricted to organisations that have opted in) — see [Signing up](#signing-up) above.

### Adding external users to a project

The picker used to add someone to a project group (Project Admin → Groups) normally only searches your organisation's own members. Typing a full email address that isn't already a member can also surface a result — "Add" for an existing account elsewhere in the system, or "Invite" for a brand-new one — if your organisation's admin has enabled it (Advanced settings → External users on projects). An existing account is added right away; a brand-new one either gets an email with a link to finish signing up (ordinary organisations) or is granted access immediately with an email pointing them at SSO (organisations that require SSO) — either way, the project role you picked is waiting for them as soon as they can actually sign in.
- **Projects** (`Projects` in the nav) list is filterable by active/archived status, by your role on the project, by the project's current stage status, and — if you belong to more than one organisation — by which organisation it's in, and is searchable by name/summary. Each project's card shows its organisation and how many requirements it currently has. Disabled organisations' projects are hidden by default; use the **All** filter to include them. A project can have a short **Project report name** (up to 255 characters) that reports using `{{project_report_name}}` print in headers and titles instead of a long name; leave it blank to use the name. Click **New project** to create one — either blank, or **from a template** (any project in the organisation marked "usable as a project template").
- Click the star icon next to a project to **favourite** it — favourited projects always sort to the top of your list, regardless of any other filter or search applied. Once you have at least one, a **Favourites** link appears in the nav's Global section as a quick jump list.

### Requirement and change-request lifecycle

The diagram below shows the states a requirement and a change request pass through and what triggers each transition. Read it as two independent lifecycles that meet at one point: approving a change request applies its proposed content to the requirement it targets. This matters because it's the one thing every other feature in the app builds on — locking, baselining, reporting, and the project history view are all just different views over these same state transitions.

```mermaid
stateDiagram-v2
    [*] --> Draft: create requirement
    Draft --> Reviewed: mark reviewed
    Reviewed --> Approved: stage approved (baseline)
    Approved --> Completed: mark completed
    Draft --> Archived: archive
    Reviewed --> Archived: archive
    Approved --> [*]: change-request only from here
    note right of Approved
        Once a requirement is Approved or
        Completed, it is locked: further edits
        must go through a change request.
    end note

    state "Change request" as CR {
        [*] --> CRDraft: create
        CRDraft --> CRSubmitted: submit
        CRSubmitted --> CRInReview: reviewer opens it
        CRInReview --> CRApproved: approve
        CRInReview --> CRRejected: reject
        CRDraft --> CRWithdrawn: withdraw
        CRSubmitted --> CRWithdrawn: withdraw
    }
    CRApproved --> Approved: applies proposed changes
```

**Who may approve.** By default the person who created a requirement or change request may approve it if they hold the approval permission, and the record then shows a **Self-approved** badge. A project administrator can require a separate approver for each record type under **Project administration, Lifecycles, Approval**, and an organisation administrator can require one for every project under **Organisation administration, Lifecycles, Approval**; the creator is then refused and the next step shows a lock with the reason. The same setting covers Decisions, Risk acceptance, Strategies, Future States and Guiding Principles.

## Working with requirements

Open a project and go to **Requirements**. From here you can:

- **Create a requirement**: from the **Requirements** page, or the **New requirement** button on the project's **Overview** page. Pick a component, then a category belonging to that component (these determine its ID, e.g. `SW-PERF-014`) — categories live under a single component, not the whole project, so the category list narrows to match whichever component you've picked and resets if you change it. Give it a name, and optionally reasoning, a free-text description, and fill in any project-specific custom fields your organisation has defined. Every requirement must have a **target version** — the form always pre-fills one (the project's first stage, by default) rather than letting it be left blank — and a **level**: Requirement, Recommended, or Optional.
- **Import from CSV**: click **Import**, choose a file, then map its columns to the requirement's fields (name, component, category — matched by prefix within that component, not name alone — plus optional reasoning, level, target version, owner, reviewer and custom fields). **Preview** lists what would be created, what would change (before and after) and the rows with errors; nothing is written until you click **Apply**. A row with a code (`SW-PERF-014`) updates that requirement, a row without one creates it, and failed rows come back as a file to fix and import again.
- **Export**: the **Export** button downloads the list as filtered on screen, in the same CSV format the import reads; **Export → Download import template** gives a starter CSV with this project's column names.
- **Actions and change requests**: both lists have the same **Export** menu. Actions also have **Import** (a row with a code updates that action, a row without one creates it); change requests are export-only, because they are written in their form and decided by an approver.
- **Strategy, Pain Points, People and the other module lists**: the Context & Strategy lists (Strategy, Future State, Guiding Principle, Pain Point, Open Question) and the Stakeholders lists (Personas, Stakeholders, Groups, Needs, Engagements) have the same **Export** and **Import**, following the list's filters. A file never changes a record's status; a Stakeholder's personal data is left out until your organisation allows it. On the **People** list each kind has its own button (**Export personas**, **Export stakeholders**).
- **Grid view (Pain Points)**: a Pain Point Manager can switch the Pain Point list to a grid of the same rows and filters and set Type, Priority, Intentional and the Severity, Frequency and Confidence levels in place; **Save N changes** saves each changed row separately and reports "N saved, M failed". A Pain Point scored per persona, or at a terminal outcome, is read-only there.
- **Risks, Decisions and Compliance**: the Risk register and the Decisions list have the same **Export** and **Import** (a risk's scoring levels are written by name, such as `Likely` or `Major`; a file never moves a risk or a decision through its lifecycle, and an accepted risk's assessment or an approved decision refuses an edit as the form does). Compliance **Evidence** exports and imports (its expiry date can be set when a row is created, and changes afterwards only by revalidating). A project's compliance assessments and required-action assessments, the outstanding required actions, and a standard version's requirements export only: their **Code** column holds the requirement's clause reference, as these records have no code of their own.
- **Search** by name or ID, and view each requirement's component, category, and status at a glance — click a status badge to filter the list to that status, and click it again to clear the filter.
- **Reorder** requirements within a component/category using the up/down arrows — this is only available while the project's current stage is in scoping.
- **Open a requirement** to see its full detail: name, reasoning, clarification, description, custom field values, an editable form (disabled once the requirement is locked), its version history (change log — including who made each change), a discussion thread for informal comments, traceability links to other requirements, and file attachments. **Make change request** in the record's actions menu pre-selects this requirement on the Change Requests page.
- **Attachments**: use the file picker at the bottom of the Attachments card to upload a supporting document; click a filename to download it, or the trash icon to remove it. Once a requirement is locked, this direct upload is no longer available — a file can still be attached at that point via an approved change request (see below), or informally via a discussion comment (see **Discussion**, below).
- **Pictures in text**: an attached picture can also sit inside the text of a requirement, Decision or other record that has attachments. In the edit form, press **Picture** in the text toolbar, choose one of the record's attachments or **Upload a picture** (it is attached and chosen at once), and optionally add alternative text and a caption. The page and reports draw it (a confidential picture, or one that is no longer attached, shows its alternative text); a form that creates a record has no Picture button yet, since there is nothing to attach to.
- **Discussion**: comments support file attachments too (the paperclip icon) — attach one while writing a new comment, or add/remove attachments while editing your own existing one; there's no way to attach a file to someone else's comment, or to an already-posted comment you're not editing. This works even on a locked requirement, since a discussion comment isn't part of the requirement's governed content. You can edit your own comments (click **Edit**) — an edited comment shows "(edited)" next to its timestamp so it's clear it was changed after posting.
- **Files** (project page): every file the project holds in one list — requirement, change request and action attachments, discussion attachments and the report image library — with a preview for pictures. The filter panel narrows it by file name, source, file type, uploader and upload day (your own days); a library picture links to Report setup.
- Once a requirement is **locked** (approved or completed), further changes must go through a change request — the edit form disables itself and shows a "Locked" badge explaining why.
- **Review scheduling**: a requirement can carry a review date and an assigned reviewer. Once that date passes, it appears on the assigned reviewer's **My reviews due** page (in the nav while a review is due) and the project's **Requirements due for review** page, until someone records a review outcome (met, or failed with a required comment explaining why) from the requirement's detail page.
- **Completion**: once a requirement is approved, a project manager can mark it **Completed** (and uncomplete it again, to correct a mistake) from its detail page — a separate status from approval, for tracking which approved requirements have actually been delivered/verified, not just baselined.

## Change requests

Go to **Change Requests** to propose a new requirement or a modification to an existing one:

1. **Create** a change request: choose "new requirement" or "modify requirement". For "modify requirement", pick the requirement first, then tick a checkbox for each field you actually want to change — Name, Reasoning, Clarification, Description, Target version, Level, Review date, Reminder lead time, Assigned reviewer, Custom fields, Attachments — only ticked fields become editable, each pre-filled from the requirement's current value so nothing needs re-typing, and only ticked fields are proposed; anything left unticked is untouched when the change request is later approved. For "new requirement", fill in the proposed name/reasoning/description/custom fields directly — the proposed category list narrows to the chosen component, the same cascading behaviour as creating a requirement directly. Either way, give a reason for the change.
2. **Submit** it — this notifies project managers and stakeholders.
3. A manager or administrator **approves** or **rejects** it with an optional decision note. Approval applies only the ticked fields to the target requirement (creating it, if it was a "new requirement" change request) and notifies the requester. A proposed attachment is only actually attached to the requirement once the change request is approved.
4. The creator (or a manager, on their behalf) can **withdraw** a change request before it's decided.

By default, only stakeholders/administrators/managers can submit change requests; a project setting (see **Project Admin → Settings**) can allow ordinary members to submit them too. As with requirements, click a status or target-stage badge in the list to filter to it, and again to clear the filter.

While a change request is open, anyone with access can also:

- Add **tasks** (a short description, an optional assignee and due date, and a done/not-done checkbox) — useful for tracking follow-up work the change implies, like updating a spec sheet once it's approved.
- Cast an **advisory stakeholder vote** (approve/reject, with an optional comment). This is a visible signal for whoever makes the actual decision — it does not itself approve or reject the change request; only a manager/administrator's explicit decision does that. Click **View comments** next to the vote tally to see every comment left with a vote in a pop-up.

## Stages and baselining

**Project Admin → Project stages** shows the project's stage sequence (e.g. Scoping → Review → Approved → Completed). Approving a stage:

- Baselines every non-archived requirement still in draft/reviewed status (snapshotting its current version).
- Locks those requirements — from this point, they can only change via a change request.

Anyone who can create a stage can also **rename** it (edit its name inline) or **delete** it. Deleting a stage requires picking another existing stage to reassign everything currently targeting it to — every requirement (and its full history, not just its current version) and every pending change request proposing that stage gets moved to the one you pick. A stage with an approved baseline can't be deleted at all — baselines are a permanent record of what was approved, and deleting the stage they document would rewrite that history — and if it's the project's only stage, there's nothing to reassign to, so deletion is blocked either way.

Each stage follows a **workflow** of named statuses, each with a type (Open, Review, Locked, On hold or Closed) that decides what it does; every organisation starts with the Standard workflow (Scoping, Review, Approved, Completed, Archived), and administrators can define others (**Organisation Admin → Projects & workflow → Stage workflows**, **Project Admin → Structure → Stage workflows**). A stage moves to any status of its workflow in either direction; entering or leaving a Locked status needs the project manager role.

A project manager can also turn on **Component statuses** (**Project Admin → Structure**), so each component follows its own workflow per stage: a component's Locked status approves only its own requirements for that stage, the stage's own Locked status approves the components with no applicable track, and a track's owner (a user or a group) may move it as well as a project manager. See [Stages and baselining](website/docs/core-features/stages-and-baselining.md#component-statuses).

Each status can also be given an expected range under **Project Admin → Structure → Stage schedule**; the stage's owner (or the project managers) is reminded before a status starts, when the current status is overdue and when a scheduled status completes. See [Stages and baselining](website/docs/core-features/stages-and-baselining.md#status-schedule-and-reminders).

A stage in a Review status can also be given a **review deadline**: stakeholders record an explicit approve/reject response before it passes, and if the deadline passes with no rejection, the stage moves to the workflow's next Locked status (silence is treated as approval) — an explicit rejection blocks it and leaves it for a manager to resolve manually. Once a stage's work is delivered, a project manager moves it to a Closed status, optionally marking every approved requirement targeting it as completed.

## Templates

A project marked **"Usable as a project template"** (in Project Admin → Settings) can be used as the starting point for new projects: its components, categories, custom field definitions, groups and group memberships, and requirements (reset to draft status) are copied into the new project. An organisation can also set a **default template**, which is offered by default whenever someone in that organisation creates a new project.

## Customisation

- **Components and categories** (Project Admin → Structure): a collapsible two-level tree — each category belongs to exactly one component, and its prefix only needs to be unique within that component. **Add component** and each component's **Add category** open a form whose prefix is suggested from the name (`SW` for "Software") and can be edited; a row's actions menu edits, reorders, moves a category to another component (its requirements move with it) and deletes it. Renaming never changes already-issued requirement IDs like `SW-PERF-014`, only new ones going forward. **Deleting a category** that holds records asks which category to move them to; **deleting a component** needs it to have no categories left.
- **Writing text**: every long text field is Markdown, edited in a **Visual** view (formatting buttons, shown while the field is in use), a **Write** view (the marks) or a **Preview**. Fields that hold mathematics have **Inline equation** and **Equation block** buttons, and a fenced `mermaid` block is drawn as a diagram on the page and in reports.
- **External references**: a record of any type can point at items in other tools (a Jira ticket, a ServiceNow incident). Use the **+** beside a record's tags and choose **Add external reference**; the list of systems and their link templates is under Organisation settings → Projects → External systems and Project Admin → Fields and actions.
- **Custom fields** (Project Admin → Custom fields): define additional attributes — short text, long text, checkbox, or a fixed list of options — on requirements or change requests. These appear automatically on the create/edit forms and are versioned along with everything else.
- **Terminology** (Project Admin → Terminology): rename how a fixed set of nouns (project, stage, component, category, requirement, change request) are labelled in this project's UI, if your team uses different vocabulary internally.
- **Groups** (Project Admin → Groups): the project's own named groups, each holding any number of roles and listing its members (users, organisation groups and other projects' members) and its managers. The **Source** column reads **By policy** for a group a governance profile requires; hovering over it names the profile.
- **Project archiving**: Project Admin → Archive project hides it from the default project list (it still appears with the "Archived" filter) without deleting any data.

## Reports and history

- **Reports**: generate a PDF or CSV export of a project's requirements, filtered by component, category, status, or keyword, with organisation shared resource files appended as extra sections. A PDF export carries your organisation's **report look** (an accent colour and logo on Branding; footer text, an optional cover page and the chapter layout under Organisation resources → Reports → Configuration) for consistent, on-brand output across projects.
- **Report content** (Project Admin → Report Setup): set the introduction and body/appendix chapters, in Markdown or a WYSIWYG rich-text editor, separately for each report type (a Report type drop-down, led by "All reports") — saved per project and reused on every report of that type generated for it, rather than typed in fresh each time. A project that leaves any of these blank falls back, field by field, to its parent project's and then the organisation-wide default (Organisation resources → Reports → Configuration); the Report Setup tab names the source wherever that's happening. `{{project_name}}`, `{{report_title}}`, `{{generated_on}}` and `{{organisation}}` can be typed in any of the text and are filled in at generation. Every one of these editors (including a report layout's own content) has an **Insert image** button — pick from your organisation's already-uploaded images or upload a new one on the spot, and it's included in the generated PDF as its own paragraph.
- **Report files** (Project Admin → Report setup, Organisation resources → Reports): **Export as file…** on a layout or pack's menu (or **Export several as file…** with tick boxes) saves layouts, packs, their pictures and a pack's saved sets as one `.zip` with no author names; **New → Import from file…** previews it (taken names are renamed, never replaced; anything not valid here is listed with the reason) and adds the reports as new ones you own, in a project or organisation of any installation.
- **Report layout drafts** (the layout designer): your work in a custom report layout is kept in a shared draft that autosaves a few seconds after you stop editing (switch **Autosave drafts** off to try things out freely, then use **Save draft** or **Discard changes**); only **Save new version** makes a numbered version, so History stays short. A layout with a draft opens on it, with a note saying who wrote it and when, and **Discard draft** returns to the latest saved version.
- **Report layout settings** (the layout designer): the page size, orientation and margins are always in view; the header and footer, look, variables, tables and page styles sit in groups that open and close (a closed group with changes shows "N changed"). A header or footer has three stacked cells (left, centre, right), each with a **+ Field** button that inserts a placeholder and a gear for its width and vertical alignment; a footer sits at the bottom of its band unless you choose Top. The **Table of contents** block (Add block → Other blocks) lists the report's headings as links; PDF and HTML show it fully, and in Word and OpenDocument it is a real contents whose page numbers appear after you update the field (Word: right-click → Update field; OpenDocument: Tools → Update).
- **A group's name in a heading** (the layout designer): inside a *group* block, press **+ Field** beside a heading or text and choose **Group: Category** (or whichever field the group is by) to print the group's name above its table, or **Group: count** for its size; nested groups each have their own name, so `{{component.value}} - {{category.value}}` names both. A group by tags has one group per tag, so a record with two tags appears under both.
- **Project history**: a unified timeline of everything that happened in the project (requirement and change-request version history, plus other audit events), filterable by date range, with an option to include discussion comments (excluded by default, since they're informal discussion rather than the formal change log).

## Notifications

The bell icon in the top bar shows your recent notifications (project joins, stage transitions, change-request activity, password changes, permission grants, and more), with an unread count badge. Click a notification to mark it read and open what it is about (the record, the project's Delivery status, the organisation, the Compliance page, your security preferences, and so on; a message with no page of its own, such as an announcement, opens in full, and so does a notification about something you can no longer open); the link in a notification email, and each item of a daily digest, opens the same page, after signing in if needed; **Mark all read** clears every unread one at once without navigating anywhere. For your full notification history — searchable, and not limited to the dropdown's recent slice — go to **Notifications** in the nav's Global section, where the same click-to-open behaviour applies. In **Preferences → Notification preferences**, choose per-notification-type whether you want it in-app, by email, or both, and whether email notifications are sent instantly or batched into a daily digest.

## Preferences

Click your name in the top bar. The page is tabbed:

- **Profile**: avatar, display name (an organisation admin can lock this), pronouns, theme (light/dark/system), and your landing page after login.
- **Security**: change your password, and enable/disable two-factor authentication (scan the QR code with an authenticator app, then confirm with a generated code).
- **Your access**: every organisation you belong to, your role(s) there, a **Manage organisation** link if you're an org admin, and the projects within it you can see with your role(s) on each — the quickest way to check "what can I actually do here" or to reach an organisation's own admin page.
- **Personal Access Tokens**: create/revoke tokens for API or MCP access, scoped to one or more organisations and, optionally, to specific projects within them (leave every project unchecked for a token that follows your full organisation-level access). The expiry picker warns if you choose a lifetime longer than the server allows.
- **Notification preferences**: per-type in-app/email toggles and digest mode, as above.

## Help

The **?** icon in the top bar opens the documentation site in a new tab (your administrator can point it at an internally hosted copy, or remove it).
