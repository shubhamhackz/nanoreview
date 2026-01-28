#!/usr/bin/env python3
"""nanoreview - minimal multi-LLM PR review tool"""

import base64, json, os, re, subprocess, sys, urllib.request, urllib.error
from datetime import datetime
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


def get_system_prompt(structured=False):
    ctx = f"{PR['owner']}/{PR['repo']}#{PR['number']}" if PR["data"] else "No PR loaded"
    base_prompt = f"Expert code reviewer. Analyze PRs for: code quality, bugs, security, performance. Be concise and actionable. Current PR: {ctx}"
    
    if structured:
        return f"""{base_prompt}

When reviewing, organize your feedback into these categories:
- **Bugs**: Actual bugs or potential runtime errors
- **Security**: Security vulnerabilities or concerns
- **Performance**: Performance issues or optimizations
- **Code Quality**: Code style, maintainability, best practices
- **Suggestions**: Optional improvements or enhancements

For each issue, include:
- File path and line number (if applicable)
- Clear description of the issue
- Suggested fix or improvement

Provide an overall summary and recommendation: approve, request changes, or comment."""
    
    return base_prompt


def call_llm(messages, structured=False):
    config = PROVIDERS[PROVIDER]
    url = os.environ.get("LLM_BASE_URL", config["url"])
    
    if PROVIDER == "anthropic":
        body = {"model": MODEL, "max_tokens": 4096, "system": get_system_prompt(structured), "messages": messages, "tools": make_anthropic_tools()}
        headers = {"Content-Type": "application/json", "x-api-key": os.environ.get(config["key_env"], ""), "anthropic-version": "2023-06-01"}
    else:
        sys_msg = [{"role": "system", "content": get_system_prompt(structured)}]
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


# --- REPL Helpers ---


def separator():
    return f"{DIM}{'─' * min(os.get_terminal_size().columns, 80)}{RESET}"


def render_md(text):
    return re.sub(r"\*\*(.+?)\*\*", f"{BOLD}\\1{RESET}", text)


# --- Review Formatting ---


def format_review_json(review_text, pr_data):
    """Parse LLM review text into structured JSON format"""
    try:
        # Try to extract structured information from review text
        categories = {
            "bugs": [],
            "security": [],
            "performance": [],
            "code_quality": [],
            "suggestions": []
        }
        
        summary = ""
        status = "comment"  # Default: approve, request_changes, comment
        
        # Extract summary (usually at the beginning)
        lines = review_text.split("\n")
        summary_lines = []
        current_category = None
        
        for line in lines:
            line_lower = line.lower().strip()
            
            # Detect category headers
            if "bug" in line_lower and ("##" in line or "**" in line):
                current_category = "bugs"
                continue
            elif "security" in line_lower and ("##" in line or "**" in line):
                current_category = "security"
                continue
            elif "performance" in line_lower and ("##" in line or "**" in line):
                current_category = "performance"
                continue
            elif ("code quality" in line_lower or "quality" in line_lower) and ("##" in line or "**" in line):
                current_category = "code_quality"
                continue
            elif "suggestion" in line_lower and ("##" in line or "**" in line):
                current_category = "suggestions"
                continue
            elif "summary" in line_lower and ("##" in line or "**" in line):
                current_category = "summary"
                continue
            
            # Detect status
            if "approve" in line_lower and current_category is None:
                if "request" not in line_lower and "change" not in line_lower:
                    status = "approve"
            elif "request changes" in line_lower or "request_changes" in line_lower:
                status = "request_changes"
            
            # Add to appropriate category
            if current_category == "summary" and line.strip():
                summary_lines.append(line.strip())
            elif current_category and current_category in categories and line.strip():
                # Remove markdown bullets and formatting
                clean_line = re.sub(r'^[-*]\s*', '', line.strip())
                clean_line = re.sub(r'\*\*', '', clean_line)
                if clean_line:
                    categories[current_category].append(clean_line)
            elif not current_category and line.strip() and not any(x in line_lower for x in ["##", "**", "---"]):
                summary_lines.append(line.strip())
        
        summary = " ".join(summary_lines[:5])  # First few lines as summary
        
        # Build structured JSON
        result = {
            "pr": {
                "url": f"https://github.com/{pr_data['owner']}/{pr_data['repo']}/pull/{pr_data['number']}",
                "title": pr_data.get("title", ""),
                "author": pr_data.get("author", ""),
                "number": pr_data["number"]
            },
            "review": {
                "summary": summary or review_text[:500],
                "status": status,
                "categories": categories
            },
            "metadata": {
                "model": MODEL,
                "timestamp": datetime.now().isoformat(),
                "reviewer": "nanoreview"
            }
        }
        
        return result
    except Exception as e:
        # Fallback to raw text if parsing fails
        return {
            "pr": {
                "url": f"https://github.com/{pr_data['owner']}/{pr_data['repo']}/pull/{pr_data['number']}",
                "title": pr_data.get("title", ""),
                "author": pr_data.get("author", ""),
                "number": pr_data["number"]
            },
            "review": {
                "summary": review_text[:500],
                "status": "comment",
                "raw_text": review_text
            },
            "metadata": {
                "model": MODEL,
                "timestamp": datetime.now().isoformat(),
                "reviewer": "nanoreview"
            }
        }


def format_review_markdown(review_text, pr_data):
    """Convert review to Markdown format"""
    pr_url = f"https://github.com/{pr_data['owner']}/{pr_data['repo']}/pull/{pr_data['number']}"
    
    md = f"""# Code Review: PR #{pr_data['number']}

**PR:** [{pr_data.get('title', 'N/A')}]({pr_url})  
**Author:** @{pr_data.get('author', 'N/A')}  
**Repository:** {pr_data['owner']}/{pr_data['repo']}  
**Reviewed:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  
**Model:** {MODEL}

---

{review_text}

---

*Generated by nanoreview*
"""
    return md


def save_review(review_data, output_file, format_type="markdown"):
    """Save review to file in specified format"""
    try:
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        if format_type == "json":
            content = json.dumps(review_data, indent=2)
        else:  # markdown
            content = review_data
        
        output_path.write_text(content, encoding='utf-8')
        return True, None
    except Exception as e:
        return False, str(e)


def auto_review(pr_url, output_format="markdown", output_file=None, verbose=True):
    """Non-interactive review mode - automatically review a PR"""
    global MODEL, PROVIDER
    
    init_provider()
    
    if verbose:
        print(f"{BOLD}nanoreview{RESET} | {DIM}{MODEL} ({PROVIDER}){RESET}")
        print(f"{BOLD}Auto-review mode{RESET}\n")
    
    # Load PR
    result = load_pr(pr_url)
    if result.startswith("error"):
        error_msg = f"{RED}Error: {result}{RESET}"
        if verbose:
            print(error_msg)
        return None
    
    if verbose:
        print(f"{GREEN}✓{RESET} {result}\n")
        print(f"{CYAN}Starting comprehensive review...{RESET}\n")
    
    # Prepare PR data for formatting
    pr_data = {
        "owner": PR["owner"],
        "repo": PR["repo"],
        "number": PR["number"],
        "title": PR["data"]["title"] if PR["data"] else "",
        "author": PR["data"]["user"]["login"] if PR["data"] else ""
    }
    
    # Comprehensive review prompt
    review_prompt = """Please perform a comprehensive code review of this PR.

Analyze the following aspects:
1. **Bugs**: Identify any actual bugs, potential runtime errors, or logic issues
2. **Security**: Check for security vulnerabilities, unsafe practices, or potential exploits
3. **Performance**: Look for performance bottlenecks, inefficient algorithms, or optimization opportunities
4. **Code Quality**: Evaluate code style, maintainability, readability, and adherence to best practices
5. **Suggestions**: Provide optional improvements or enhancements

For each issue found:
- Specify the file path and line number (if applicable)
- Provide a clear description
- Suggest a fix or improvement when possible

At the end, provide:
- An overall summary of the PR
- Your recommendation: approve, request changes, or comment

Use the available tools to examine the PR diff, changed files, and code content thoroughly."""
    
    messages = [{"role": "user", "content": review_prompt}]
    review_text_parts = []
    max_iterations = 20
    iteration = 0
    
    # Agentic loop
    while iteration < max_iterations:
        try:
            response = call_llm(messages, structured=True)
            texts, tool_calls = parse_response(response)
            
            # Collect review text
            for text in texts:
                review_text_parts.append(text)
                if verbose:
                    print(f"{CYAN}⏺{RESET} {render_md(text[:200])}{'...' if len(text) > 200 else ''}")
            
            if not tool_calls:
                break
            
            # Execute tool calls
            for tc in tool_calls:
                if verbose:
                    preview = str(list(tc["args"].values())[0])[:40] if tc["args"] else ""
                    print(f"{GREEN}⏺ {tc['name'].capitalize()}{RESET}({DIM}{preview}{RESET})")
                
                result = run_tool(tc["name"], tc["args"])
                tc["result"] = result
                
                if verbose and len(result) < 100:
                    print(f"  {DIM}⎿  {result[:60]}{RESET}")
            
            messages.append(format_assistant_message(response))
            tool_result_msgs = format_tool_results(tool_calls)
            
            if PROVIDER == "anthropic":
                messages.append(tool_result_msgs)
            else:
                messages.extend(tool_result_msgs)
            
            iteration += 1
            
        except urllib.error.HTTPError as e:
            error_msg = f"{RED}API Error: {e.code} {e.reason}{RESET}"
            if verbose:
                print(error_msg)
            break
        except urllib.error.URLError as e:
            error_msg = f"{RED}Network Error: Could not connect to API{RESET}"
            if verbose:
                print(error_msg)
            break
        except json.JSONDecodeError:
            error_msg = f"{RED}Error: Invalid response from API{RESET}"
            if verbose:
                print(error_msg)
            break
        except Exception as e:
            error_msg = f"{RED}Error: {type(e).__name__}{RESET}"
            if verbose:
                print(error_msg)
            break
    
    # Combine review text
    review_text = "\n\n".join(review_text_parts)
    
    if not review_text:
        if verbose:
            print(f"{RED}No review content generated{RESET}")
        return None
    
    # Format output
    if output_format == "json":
        formatted_review = format_review_json(review_text, pr_data)
        review_content = json.dumps(formatted_review, indent=2)
    else:  # markdown
        formatted_review = format_review_markdown(review_text, pr_data)
        review_content = formatted_review
    
    # Save to file if requested
    if output_file:
        success, error = save_review(review_content, output_file, output_format)
        if success:
            if verbose:
                print(f"\n{GREEN}✓ Review saved to {output_file}{RESET}")
        else:
            if verbose:
                print(f"\n{RED}Error saving review: {error}{RESET}")
    elif verbose:
        # Print formatted review
        print(f"\n{separator()}")
        print(f"{BOLD}Review Summary:{RESET}\n")
        if output_format == "json":
            print(json.dumps(formatted_review, indent=2))
        else:
            print(formatted_review)
    
    return formatted_review if output_format == "json" else review_content


# --- REPL ---


def main():
    global MODEL, PROVIDER
    
    # Check for CLI arguments (auto-review mode)
    if len(sys.argv) > 1:
        pr_url = sys.argv[1]
        
        # Parse optional arguments
        output_format = "markdown"
        output_file = None
        verbose = True
        
        i = 2
        while i < len(sys.argv):
            arg = sys.argv[i]
            if arg == "--format" and i + 1 < len(sys.argv):
                output_format = sys.argv[i + 1].lower()
                if output_format not in ["json", "markdown"]:
                    print(f"{RED}Error: Format must be 'json' or 'markdown'{RESET}")
                    return
                i += 2
            elif arg == "--output" and i + 1 < len(sys.argv):
                output_file = sys.argv[i + 1]
                i += 2
            elif arg == "--quiet":
                verbose = False
                i += 1
            else:
                print(f"{RED}Error: Unknown argument: {arg}{RESET}")
                print(f"Usage: {sys.argv[0]} <pr_url> [--format json|markdown] [--output file] [--quiet]")
                return
        
        # Run auto-review
        auto_review(pr_url, output_format, output_file, verbose)
        return
    
    # Interactive REPL mode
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
