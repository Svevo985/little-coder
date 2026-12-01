---
name: glob-guidance
type: tool-guidance
target_tool: glob
priority: 8
token_cost: 80
user-invocable: false
---
## `glob` Tool
Find files matching a glob pattern. Essential tool for locating files before reading or editing them.

REQUIRED: pattern (glob pattern like "**/*.py" or "src/**/*.ts")
OPTIONAL: path (directory to search in, defaults to cwd)

RULES:
- Always use `glob` or `find` FIRST before guessing file locations or package structures
- Never guess filenames or insert spaces in package directory paths
- Use ** for recursive matching across directories
- Returns sorted list of matching file paths
- Good for finding files by extension, name pattern, or partial path

EXAMPLE:
```tool
{"name": "glob", "input": {"pattern": "**/*.py"}}
```

EXAMPLE with path:
```tool
{"name": "glob", "input": {"pattern": "*.md", "path": "docs/"}}
```
