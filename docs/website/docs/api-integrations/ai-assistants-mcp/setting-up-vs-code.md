---
sidebar_position: 3
---

# Setting up VS Code (GitHub Copilot Chat)

VS Code's MCP support uses `.vscode/mcp.json` with an `inputs` array so the token is prompted for once and stored securely, rather than committed to the file:

```json
{
  "inputs": [
    {
      "type": "promptString",
      "id": "reqtrack-token",
      "description": "ReqTrackManager access token (from POST /api/v1/auth/login)",
      "password": true
    }
  ],
  "servers": {
    "reqtrackmanager": {
      "type": "http",
      "url": "http://localhost:8100/mcp",
      "headers": {
        "Authorization": "Bearer ${input:reqtrack-token}",
        "X-Default-Project-Id": "<uuid, optional>"
      }
    }
  }
}
```

Open the Command Palette → **MCP: Add Server** → **HTTP** as an alternative to hand-writing the file, then paste the URL and let VS Code walk you through the input prompt. Click **Start** at the top of `mcp.json` to connect.

There's no `headersHelper` equivalent in VS Code today, so a token configured this way needs manually re-entering (Command Palette → **MCP: Add Server** again, or clear the stored input) once it expires — a [Personal access token](../authenticating.md) is the more convenient choice here than a 12-hour session token, since you'll re-enter it far less often. `X-Default-Project-Id`/`X-Default-Organization-Id` are optional (see [Overview → Default organisation/project scope](./overview.md#default-organisationproject-scope)) — add them as plain static entries in the same `"headers"` object, or drop the line entirely if you don't want a default scope.

## Choosing the tools

VS Code and GitHub Copilot accept at most 128 tools, and the complete list is more than 600, so give the connection a preset for the work: add `"X-Reqtrack-Preset": "governance"` to `"headers"`, or end the address with `?preset=governance`. The presets are listed in [Overview → Presets and the tool cap](./overview.md#presets-and-the-tool-cap). Add `"X-Reqtrack-Tool-Cap": "128"` as well, and a list that is still too long is refused with an error that names the cap and the presets, instead of tools disappearing without a message.

```json
"headers": {
  "Authorization": "Bearer ${input:reqtrack-token}",
  "X-Reqtrack-Preset": "governance",
  "X-Reqtrack-Tool-Cap": "128"
}
```

## Where this fits

See [Overview](./overview.md) for what's available once connected.
