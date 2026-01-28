# nanoreview

SWE-agent-inspired automated PR review tool. Single Python file, zero dependencies.

Automatically reviews GitHub pull requests using your LLM of choice (GPT-4o, Claude Sonnet, Llama, etc.) with structured output and comprehensive analysis.

## Features

- **Auto-review mode**: Non-interactive, runs automatically on PR URLs
- **Structured output**: JSON or Markdown format with categorized feedback
- **Multi-LLM support**: Anthropic (Claude), OpenAI (GPT), Ollama, and any OpenAI-compatible API
- **Comprehensive analysis**: Reviews bugs, security, performance, code quality, and suggestions
- **Agentic tool use**: Automatically examines PR diffs, files, and code content
- **Zero dependencies**: Pure Python, no external packages required

## Installation

No installation needed - just download `nanoreview.py` and set your API keys.

## Usage

### Basic Usage

```bash
# Review a PR (Markdown output)
python nanoreview.py https://github.com/owner/repo/pull/123

# With Anthropic (Claude)
export ANTHROPIC_API_KEY="your-key"
python nanoreview.py https://github.com/owner/repo/pull/123

# With OpenAI (GPT)
export OPENAI_API_KEY="your-key"
python nanoreview.py https://github.com/owner/repo/pull/123

# With Ollama (local)
python nanoreview.py https://github.com/owner/repo/pull/123
```

### Command-Line Options

```bash
# JSON output format
python nanoreview.py https://github.com/owner/repo/pull/123 --format json

# Save review to file
python nanoreview.py https://github.com/owner/repo/pull/123 --output review.md

# JSON output saved to file
python nanoreview.py https://github.com/owner/repo/pull/123 --format json --output review.json

# Quiet mode (minimal output)
python nanoreview.py https://github.com/owner/repo/pull/123 --quiet --output review.md
```

### Options

| Option | Description |
|--------|-------------|
| `--format json\|markdown` | Output format (default: markdown) |
| `--output <file>` | Save review to file |
| `--quiet` | Minimal output (only errors and final result) |

## Output Formats

### Markdown Format

```markdown
# Code Review: PR #123

**PR:** [Add user authentication](https://github.com/owner/repo/pull/123)  
**Author:** @username  
**Status:** approve

## Summary
Overall assessment of the PR...

## Bugs
- Line 42 in src/auth.py: Potential null pointer exception

## Security
- Line 67: Use bcrypt instead of SHA256 for password hashing

## Performance
- Consider caching authentication tokens

## Code Quality
- Good code structure and documentation

## Suggestions
- Add rate limiting for login attempts
```

### JSON Format

```json
{
  "pr": {
    "url": "https://github.com/owner/repo/pull/123",
    "title": "Add user authentication",
    "author": "username",
    "number": 123
  },
  "review": {
    "summary": "Overall assessment...",
    "status": "approve",
    "categories": {
      "bugs": ["Line 42: Potential null pointer"],
      "security": ["Line 67: Use bcrypt for passwords"],
      "performance": ["Consider caching tokens"],
      "code_quality": ["Good structure"],
      "suggestions": ["Add rate limiting"]
    }
  },
  "metadata": {
    "model": "gpt-4o",
    "timestamp": "2026-01-28T10:30:00",
    "reviewer": "nanoreview"
  }
}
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

- **Anthropic**: Claude Sonnet 4, Claude Opus, Claude Haiku
- **OpenAI**: GPT-4o, GPT-4-turbo, GPT-3.5-turbo
- **Ollama** (local): Llama3, Mistral, CodeLlama, etc.
- **Any OpenAI-compatible API**: Groq, Together, Fireworks (via `LLM_BASE_URL`)

### Using Custom Endpoints

```bash
# Groq
export LLM_BASE_URL="https://api.groq.com/openai/v1/chat/completions"
export OPENAI_API_KEY="your-groq-key"
export LLM_MODEL="llama3-70b-8192"
python nanoreview.py https://github.com/owner/repo/pull/123

# Together AI
export LLM_BASE_URL="https://api.together.xyz/v1/chat/completions"
export OPENAI_API_KEY="your-together-key"
export LLM_MODEL="meta-llama/Llama-3-70b-chat-hf"
python nanoreview.py https://github.com/owner/repo/pull/123
```

## How It Works

1. **Loads PR**: Fetches PR metadata, diff, and file changes from GitHub
2. **Agentic Analysis**: Uses LLM with tools to examine:
   - PR diff and changed files
   - Code content and context
   - Base vs head branch comparisons
3. **Structured Review**: Organizes feedback into categories:
   - Bugs
   - Security issues
   - Performance concerns
   - Code quality
   - Suggestions
4. **Output**: Formats and saves review in requested format

## Tools Available to LLM

The agent has access to these tools for comprehensive analysis:

- `get_pr`: Get PR metadata (title, author, description)
- `get_diff`: Get unified diff (entire PR or specific file)
- `list_files`: List changed files with additions/deletions
- `read_file`: Read file content at PR head branch
- `read_base`: Read file content at base branch (before changes)
- `bash`: Run shell commands for local context

## Example Output

```bash
$ python nanoreview.py https://github.com/owner/repo/pull/123

nanoreview | gpt-4o (openai)
Auto-review mode

✓ Loaded: owner/repo#123 - Add user authentication

Starting comprehensive review...

⏺ Analyzing PR changes...
⏺ List_files()
⏺ Get_diff()
  ⎿  diff --git a/src/auth.py b/src/auth.py ...+39 lines

⏺ **Review Summary**

**Overall:** Good PR that adds authentication support.

**Bugs:**
- Line 42: Potential null pointer if user is None

**Security:**
- Line 67: Hash passwords with bcrypt instead of sha256

**Suggestions:**
- Consider adding rate limiting for login attempts

✓ Review saved to review.md
```

## License

MIT
