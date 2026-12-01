---
name: browser-navigate-guidance
type: tool-guidance
target_tool: BrowserNavigate
priority: 8
token_cost: 80
user-invocable: false
---
## BrowserNavigate Tool
Load a URL in the shared browser page.

REQUIRED: url (http:// or https://)

RULES:
- After navigating, call `BrowserSnapshot` to inspect interactive elements (inputs, buttons, links, `[ref=eN]`, CSS selectors), or `BrowserExtract` to read article text.
- URL must be complete with protocol.
- Do not navigate the same URL twice in a row; use BrowserBack or scroll instead.

EXAMPLE:
```tool
{"name": "BrowserNavigate", "input": {"url": "https://en.wikipedia.org/wiki/Turing_machine"}}
```
