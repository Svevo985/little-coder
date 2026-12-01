---
name: read-guidance
type: tool-guidance
target_tool: read
priority: 10
token_cost: 100
user-invocable: false
---
## `read` Tool
Read a file's contents with line numbers using `read`.

REQUIRED: path (relative path from workspace root, e.g. "src/main.py")
OPTIONAL: limit (max lines), offset (start line, 0-indexed)

RULES:
- Always use relative paths from project root (e.g. "src/..." or "./src/..."), never absolute paths
- If you do not know the exact path, use `glob` or `find` first to locate the file; never guess filenames
- Never insert spaces in package paths or directory names (e.g. use "org/example/service", not "org/Example Service/")
- Use limit+offset for large files (read in chunks of 100-200 lines)
- Returns format: "N\tline_content" (tab-separated line number + content)

EXAMPLE:
```tool
{"name": "read", "input": {"path": "src/main.py"}}
```

EXAMPLE with range:
```tool
{"name": "read", "input": {"path": "src/main.py", "limit": 50, "offset": 100}}
```
