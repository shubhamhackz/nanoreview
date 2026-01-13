#!/usr/bin/env python3
"""nanoreview - minimal multi-LLM PR review tool"""

import base64, json, os, re, subprocess, urllib.request, urllib.error
from pathlib import Path


def load_env():
    """Load .env file from script directory (zero deps)"""
    env_path = Path(__file__).parent / ".env"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                if value and not os.environ.get(key.strip()):  # Don't override existing
                    os.environ[key.strip()] = value.strip()


load_env()  # Load .env on import

# ANSI colors
RESET, BOLD, DIM = "\033[0m", "\033[1m", "\033[2m"
BLUE, CYAN, GREEN, YELLOW, RED = "\033[34m", "\033[36m", "\033[32m", "\033[33m", "\033[31m"

# LLM Provider configurations
PROVIDERS = {
    "anthropic": {
        "url": "https://api.anthropic.com/v1/messages",
        "key_env": "ANTHROPIC_API_KEY",
        "default_model": "claude-sonnet-4-20250514",
    },
    "openai": {
        "url": "https://api.openai.com/v1/chat/completions",
        "key_env": "OPENAI_API_KEY",
        "default_model": "gpt-4o",
    },
    "ollama": {
        "url": "http://localhost:11434/v1/chat/completions",
        "key_env": None,
        "default_model": "llama3",
    },
}

# Global state
PROVIDER = None
MODEL = None
PR = {"owner": None, "repo": None, "number": None, "data": None, "base": None, "head": None}


def detect_provider():
    if os.environ.get("LLM_PROVIDER"):
        return os.environ["LLM_PROVIDER"]
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    if os.environ.get("OPENAI_API_KEY"):
        return "openai"
    return "ollama"


def init_provider():
    global PROVIDER, MODEL
    PROVIDER = detect_provider()
    MODEL = os.environ.get("LLM_MODEL", PROVIDERS[PROVIDER]["default_model"])


# --- GitHub API ---


def github_api(endpoint, accept="application/vnd.github.v3+json"):
    url = f"https://api.github.com{endpoint}" if endpoint.startswith("/") else endpoint
    headers = {"Accept": accept, "User-Agent": "nanoreview"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"token {token}"
    req = urllib.request.Request(url, headers=headers)
    return urllib.request.urlopen(req, timeout=30).read()


def parse_pr_url(url):
    match = re.search(r"github\.com/([^/]+)/([^/]+)/pull/(\d+)", url)
    if not match:
        return None
    return match.group(1), match.group(2), int(match.group(3))


def load_pr(url):
    parsed = parse_pr_url(url)
    if not parsed:
        return "error: invalid PR URL"
    owner, repo, number = parsed
    try:
        data = json.loads(github_api(f"/repos/{owner}/{repo}/pulls/{number}"))
        PR.update({"owner": owner, "repo": repo, "number": number, "data": data,
                   "base": data["base"]["sha"], "head": data["head"]["sha"]})
        return f"Loaded: {owner}/{repo}#{number} - {data['title']}"
    except Exception as e:
        return f"error: {e}"


# --- Tool implementations ---


def get_pr(args):
    if not PR["data"]:
        return "error: no PR loaded. Use /pr <url> first"
    d = PR["data"]
    return f"Title: {d['title']}\nAuthor: {d['user']['login']}\nState: {d['state']}\n" \
           f"Base: {d['base']['ref']} <- Head: {d['head']['ref']}\n\nDescription:\n{d.get('body') or '(none)'}"


def get_diff(args):
    if not PR["data"]:
        return "error: no PR loaded"
    try:
        diff = github_api(PR["data"]["diff_url"], "application/vnd.github.v3.diff").decode()
        path = args.get("path")
        if path:
            # Extract diff for specific file
            pattern = rf"diff --git a/{re.escape(path)} b/{re.escape(path)}.*?(?=diff --git|$)"
            match = re.search(pattern, diff, re.DOTALL)
            return match.group(0) if match else f"no changes in {path}"
        return diff[:8000] + "\n...(truncated)" if len(diff) > 8000 else diff
    except Exception as e:
        return f"error: {e}"


def list_files(args):
    if not PR["data"]:
        return "error: no PR loaded"
    try:
        files = json.loads(github_api(f"/repos/{PR['owner']}/{PR['repo']}/pulls/{PR['number']}/files"))
        return "\n".join(f"{f['filename']} (+{f['additions']}, -{f['deletions']}) [{f['status']}]" for f in files)
    except Exception as e:
        return f"error: {e}"


def read_file(args):
    if not PR["data"]:
        return "error: no PR loaded"
    try:
        ref = PR["head"]
        data = json.loads(github_api(f"/repos/{PR['owner']}/{PR['repo']}/contents/{args['path']}?ref={ref}"))
        content = base64.b64decode(data["content"]).decode()
        lines = content.split("\n")
        offset, limit = args.get("offset", 0), args.get("limit", len(lines))
        selected = lines[offset:offset + limit]
        return "\n".join(f"{offset + i + 1:4}| {line}" for i, line in enumerate(selected))
    except Exception as e:
        return f"error: {e}"


def read_base(args):
    if not PR["data"]:
        return "error: no PR loaded"
    try:
        ref = PR["base"]
        data = json.loads(github_api(f"/repos/{PR['owner']}/{PR['repo']}/contents/{args['path']}?ref={ref}"))
        content = base64.b64decode(data["content"]).decode()
        lines = content.split("\n")
        offset, limit = args.get("offset", 0), args.get("limit", len(lines))
        selected = lines[offset:offset + limit]
        return "\n".join(f"{offset + i + 1:4}| {line}" for i, line in enumerate(selected))
    except Exception as e:
        return f"error: {e}"


def bash(args):
    """Run shell command with basic safety checks"""
    cmd = args["cmd"]
    # Warn about potentially dangerous commands
    dangerous = ["rm -rf", "mkfs", "dd if=", "> /dev/", "chmod -R 777"]
    if any(d in cmd for d in dangerous):
        return f"error: potentially dangerous command blocked. Use with caution."
    try:
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30)
        return (result.stdout + result.stderr).strip() or "(empty)"
    except Exception as e:
        return f"error: command failed"


TOOLS = {
    "get_pr": ("Get PR metadata (title, author, description)", {}, get_pr),
    "get_diff": ("Get PR diff (optionally for specific file)", {"path": "string?"}, get_diff),
    "list_files": ("List all changed files with stats", {}, list_files),
    "read_file": ("Read file at PR head branch", {"path": "string", "offset": "number?", "limit": "number?"}, read_file),
    "read_base": ("Read file at PR base branch (before changes)", {"path": "string", "offset": "number?", "limit": "number?"}, read_base),
    "bash": ("Run shell command", {"cmd": "string"}, bash),
}


def run_tool(name, args):
    try:
        return TOOLS[name][2](args)
    except Exception as e:
        return f"error: {e}"


# --- LLM API ---


def make_tools_schema():
    """Generate base tool schema (shared logic)"""
    result = []
    for name, (desc, params, _) in TOOLS.items():
        props, req = {}, []
        for param_name, param_type in params.items():
            is_optional = param_type.endswith("?")
            base_type = param_type.rstrip("?")
            props[param_name] = {"type": "integer" if base_type == "number" else base_type}
            if not is_optional:
                req.append(param_name)
        result.append({"name": name, "desc": desc, "props": props, "req": req})
    return result


def make_anthropic_tools():
    return [{"name": t["name"], "description": t["desc"], 
             "input_schema": {"type": "object", "properties": t["props"], "required": t["req"]}}
            for t in make_tools_schema()]


def make_openai_tools():
    return [{"type": "function", "function": {"name": t["name"], "description": t["desc"],
             "parameters": {"type": "object", "properties": t["props"], "required": t["req"]}}}
            for t in make_tools_schema()]


def get_system_prompt():
    ctx = f"{PR['owner']}/{PR['repo']}#{PR['number']}" if PR["data"] else "No PR loaded"
    return f"Expert code reviewer. Analyze PRs for: code quality, bugs, security, performance. Be concise and actionable. Current PR: {ctx}"


def call_llm(messages):
    config = PROVIDERS[PROVIDER]
    url = os.environ.get("LLM_BASE_URL", config["url"])
    
    if PROVIDER == "anthropic":
        body = {"model": MODEL, "max_tokens": 4096, "system": get_system_prompt(), "messages": messages, "tools": make_anthropic_tools()}
        headers = {"Content-Type": "application/json", "x-api-key": os.environ.get(config["key_env"], ""), "anthropic-version": "2023-06-01"}
    else:
        sys_msg = [{"role": "system", "content": get_system_prompt()}]
        body = {"model": MODEL, "messages": sys_msg + messages, "tools": make_openai_tools()}
        headers = {"Content-Type": "application/json"}
        if config["key_env"]:
            headers["Authorization"] = f"Bearer {os.environ.get(config['key_env'], '')}"
    
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers)
    return json.loads(urllib.request.urlopen(req, timeout=120).read())


def parse_response(response):
    """Parse response into (text_parts, tool_calls) regardless of provider"""
    texts, tools = [], []
    if PROVIDER == "anthropic":
        for block in response.get("content", []):
            if block["type"] == "text":
                texts.append(block["text"])
            elif block["type"] == "tool_use":
                tools.append({"id": block["id"], "name": block["name"], "args": block["input"]})
    else:
        msg = response.get("choices", [{}])[0].get("message", {})
        if msg.get("content"):
            texts.append(msg["content"])
        for tc in msg.get("tool_calls", []):
            tools.append({"id": tc["id"], "name": tc["function"]["name"], "args": json.loads(tc["function"]["arguments"])})
    return texts, tools


def format_tool_results(tool_results):
    """Format tool results for the next API call"""
    if PROVIDER == "anthropic":
        # Anthropic: wrap in a user message
        return {"role": "user", "content": [{"type": "tool_result", "tool_use_id": r["id"], "content": r["result"]} for r in tool_results]}
    else:
        # OpenAI: return list of individual tool messages
        return [{"role": "tool", "tool_call_id": r["id"], "content": r["result"]} for r in tool_results]


def format_assistant_message(response):
    """Format assistant response for message history"""
    if PROVIDER == "anthropic":
        return {"role": "assistant", "content": response.get("content", [])}
    else:
        return response.get("choices", [{}])[0].get("message", {"role": "assistant", "content": ""})


# --- REPL ---


def separator():
    return f"{DIM}{'─' * min(os.get_terminal_size().columns, 80)}{RESET}"


def render_md(text):
    return re.sub(r"\*\*(.+?)\*\*", f"{BOLD}\\1{RESET}", text)


def main():
    global MODEL, PROVIDER
    init_provider()
    print(f"{BOLD}nanoreview{RESET} | {DIM}{MODEL} ({PROVIDER}){RESET}\n")
    messages = []

    while True:
        try:
            print(separator())
            user_input = input(f"{BOLD}{BLUE}❯{RESET} ").strip()
            print(separator())
            if not user_input:
                continue
            if user_input in ("/q", "exit"):
                break
            if user_input == "/c":
                messages = []
                print(f"{GREEN}⏺ Cleared conversation{RESET}")
                continue
            if user_input.startswith("/pr "):
                result = load_pr(user_input[4:].strip())
                print(f"{GREEN}⏺ {result}{RESET}")
                messages = []  # Clear conversation for new PR
                continue
            if user_input.startswith("/model "):
                new_model = user_input[7:].strip()
                # Auto-detect provider from model name
                if "claude" in new_model or "anthropic" in new_model:
                    PROVIDER = "anthropic"
                elif "gpt" in new_model or "o1" in new_model:
                    PROVIDER = "openai"
                MODEL = new_model
                print(f"{GREEN}⏺ Switched to {MODEL} ({PROVIDER}){RESET}")
                continue
            if user_input == "/help":
                print(f"{CYAN}Commands: /pr <url>, /model <name>, /c (clear), /q (quit){RESET}")
                continue

            messages.append({"role": "user", "content": user_input})

            # Agentic loop
            while True:
                response = call_llm(messages)
                texts, tool_calls = parse_response(response)

                for text in texts:
                    print(f"\n{CYAN}⏺{RESET} {render_md(text)}")

                for tc in tool_calls:
                    preview = str(list(tc["args"].values())[0])[:40] if tc["args"] else ""
                    print(f"\n{GREEN}⏺ {tc['name'].capitalize()}{RESET}({DIM}{preview}{RESET})")
                    result = run_tool(tc["name"], tc["args"])
                    lines = result.split("\n")
                    preview = lines[0][:60] + (f" ...+{len(lines)-1} lines" if len(lines) > 1 else "")
                    print(f"  {DIM}⎿  {preview}{RESET}")
                    tc["result"] = result

                messages.append(format_assistant_message(response))

                if not tool_calls:
                    break
                tool_result_msgs = format_tool_results(tool_calls)
                if PROVIDER == "anthropic":
                    messages.append(tool_result_msgs)  # Single user message
                else:
                    messages.extend(tool_result_msgs)  # Multiple tool messages

            print()

        except KeyboardInterrupt:
            print()
            continue
        except EOFError:
            break
        except urllib.error.HTTPError as e:
            print(f"{RED}⏺ API Error: {e.code} {e.reason}{RESET}")
        except urllib.error.URLError as e:
            print(f"{RED}⏺ Network Error: Could not connect to API{RESET}")
        except json.JSONDecodeError:
            print(f"{RED}⏺ Error: Invalid response from API{RESET}")
        except Exception as e:
            # Sanitize error message to avoid leaking sensitive info
            err_msg = str(e)
            if any(k in err_msg.lower() for k in ["key", "token", "auth", "secret"]):
                print(f"{RED}⏺ Error: Authentication or API error{RESET}")
            else:
                print(f"{RED}⏺ Error: {type(e).__name__}{RESET}")


if __name__ == "__main__":
    main()
