# nanoreview

Minimal PR review tool. Single Python file, zero dependencies, ~300 lines.

Supports multiple LLM providers: **Anthropic**, **OpenAI**, **Ollama**, and any OpenAI-compatible API.

## Features

- Multi-LLM support (GPT, Claude, Llama, etc.)
- Full agentic loop with tool use
- Interactive REPL with conversation history
- GitHub PR analysis (diff, files, content)
- Zero external dependencies

## Usage

```bash
# With Anthropic (Claude)
export ANTHROPIC_API_KEY="your-key"
python nanoreview.py

# With OpenAI (GPT)
export OPENAI_API_KEY="your-key"
python nanoreview.py

# With Ollama (local)
python nanoreview.py  # Falls back to Ollama if no API keys set
```

## Commands

| Command | Description |
|---------|-------------|
| `/pr <url>` | Load a GitHub PR for review |
| `/model <name>` | Switch LLM model |
| `/c` | Clear conversation history |
| `/q` or `exit` | Quit |
| `/help` | Show available commands |

## Tools

| Tool | Description |
|------|-------------|
| `get_pr` | Get PR metadata (title, author, description) |
| `get_diff` | Get unified diff (entire PR or specific file) |
| `list_files` | List changed files with additions/deletions |
| `read_file` | Read file content at PR head branch |
| `read_base` | Read file content at base branch (before changes) |
| `bash` | Run shell commands for local context |

## Example

```
nanoreview | gpt-4o (openai)

────────────────────────────────────────
❯ /pr https://github.com/owner/repo/pull/123
────────────────────────────────────────
⏺ Loaded: owner/repo#123 - Add user authentication
────────────────────────────────────────
❯ Review this PR
────────────────────────────────────────

⏺ List_files()
  ⎿  src/auth.py (+45, -12) [modified]

⏺ Get_diff()
  ⎿  diff --git a/src/auth.py b/src/auth.py ...+39 lines

⏺ **Review Summary**

**Overall:** Good PR that adds authentication support.

**Suggestions:**
1. Line 42: Consider adding rate limiting for login attempts
2. Line 67: Hash passwords with bcrypt instead of sha256

✓ Looks good with minor suggestions
────────────────────────────────────────
❯ /model claude-sonnet-4-20250514
────────────────────────────────────────
⏺ Switched to claude-sonnet-4-20250514 (anthropic)
```

## Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `ANTHROPIC_API_KEY` | For Claude | Anthropic API key |
| `OPENAI_API_KEY` | For GPT | OpenAI API key |
| `LLM_PROVIDER` | Optional | Force provider: `anthropic`, `openai`, `ollama` |
| `LLM_MODEL` | Optional | Override default model |
| `LLM_BASE_URL` | Optional | Custom OpenAI-compatible endpoint |
| `GITHUB_TOKEN` | Optional | For private repos / higher rate limits |

## Supported LLM Providers

- **Anthropic**: Claude Opus, Sonnet, Haiku
- **OpenAI**: GPT-4o, GPT-4-turbo, GPT-3.5-turbo
- **Ollama** (local): Llama3, Mistral, CodeLlama, etc.
- **Any OpenAI-compatible API**: Groq, Together, Fireworks (via `LLM_BASE_URL`)

### Using Custom Endpoints

```bash
# Groq
export LLM_BASE_URL="https://api.groq.com/openai/v1/chat/completions"
export OPENAI_API_KEY="your-groq-key"
export LLM_MODEL="llama3-70b-8192"
python nanoreview.py

# Together AI
export LLM_BASE_URL="https://api.together.xyz/v1/chat/completions"
export OPENAI_API_KEY="your-together-key"
export LLM_MODEL="meta-llama/Llama-3-70b-chat-hf"
python nanoreview.py
```

## License

MIT
