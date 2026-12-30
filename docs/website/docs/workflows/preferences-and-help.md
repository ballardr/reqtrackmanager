---
sidebar_position: 2
---

# Preferences and help

## Opening your preferences

Click your name in the top bar to open **Preferences**, a tabbed page:

- **Profile** — avatar (choose a picture, or select the **x** beside it and confirm to remove it), display name (an organisation admin can lock this so members can't rename themselves), pronouns, theme (light/dark/system), and which page you land on after login (a specific project, the project list, or automatic).
- **Search** — which fields the top-bar search and a new search look in (ID and Title are always included; Tags is on by default). See [Global search](../core-features/global-search.md).
- **Security** — change your password, and enable/disable [two-factor authentication](./two-factor-authentication.md).
- **Your access** — every organisation you belong to, your role(s) there, a **Manage organisation** link wherever you hold `org_admin`, and the projects within it you can see with your role(s) on each. The quickest way to check "what can I actually do here."
- **Personal access tokens** — create and revoke tokens for API or MCP access. A token for an integration belongs to a service user: an organisation administrator issues it from **Users** in the organisation settings, and the page links there. See [Core Features → Personal access tokens](../core-features/personal-access-tokens.md).
- **Notification preferences** — per-type in-app/email toggles and digest mode.

| Preferences page |
| --- |
| Profile tab: theme, pronouns, and landing-page-after-login mode |
| ![Preferences page showing the profile settings: names, theme, content width, record codes, default list scope, landing page and handle](../../static/img/screenshots/preferences-page.png) |

The landing-page preference only takes effect at the moment you next log in, not on ordinary in-app navigation — clicking the brand logo always goes to the plain project list, regardless of what you've set here.

## Setting notification preferences

From **Preferences → Notification preferences**, choose per-notification-type whether you want it in-app, by email, or both, and whether email notifications are sent instantly or batched into a daily digest. See [Notifications](./notifications.md) for what each type covers.

## Getting help

The **?** icon in the top bar opens this documentation site in a new tab. Your administrator may point it at a copy hosted inside your organisation, or remove the icon if no documentation is available (see [Hosting the documentation internally](../installation-deployment/production-deployment.md#hosting-the-documentation-internally)).

## Where this fits

See [Roles, groups, and access control](../concepts/roles-groups-and-access-control.md) for what the roles listed on **Your access** actually mean, and [Core Features → Two-factor authentication](../core-features/two-factor-authentication.md) for the security tab's 2FA mechanics in detail.
