"""One fresh Antigravity or Codex process per request. No shell or shared chat."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


def find_cli(name):
    """Desktop apps may not inherit a terminal's PATH."""
    candidates = [shutil.which(name), Path.home() / ".local/bin" / name]
    if name == "codex" and sys.platform == "darwin":
        candidates.extend(Path(base) / "ChatGPT.app/Contents/Resources/codex-cli/bin/codex"
                          for base in ("/Applications", Path.home() / "Applications"))
    if name == "agy" and os.name == "nt" and os.getenv("LOCALAPPDATA"):
        candidates.append(Path(os.environ["LOCALAPPDATA"]) / "agy/bin/agy.exe")
    for candidate in candidates:
        if candidate and Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return str(Path(candidate).absolute())
    raise RuntimeError(f"{name} not found. See references/automation.md.")


def execute(argv, folder, timeout, payload=""):
    # Never echo provider stderr. It may include the entire manuscript or account.
    try:
        proc = subprocess.run(argv, cwd=folder, input=payload.encode("utf-8"),
                              capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"{Path(argv[0]).name} timed out after {timeout}s") from exc
    except OSError as exc:
        raise RuntimeError(f"Cannot start {Path(argv[0]).name}") from exc
    if proc.returncode:
        diagnostic = (proc.stderr + proc.stdout).lower()
        if any(token in diagnostic for token in (b"authenticat", b"login", b"sign in")):
            reason = "check login"
        elif any(token in diagnostic for token in (b"rate limit", b"quota", b"429")):
            reason = "quota or rate limit"
        else:
            reason = "check CLI version, model, connection and login"
        raise RuntimeError(f"{Path(argv[0]).name} exited {proc.returncode}, {reason}")
    return proc.stdout.decode("utf-8", errors="replace")


def gemini_model(agy, requested=None):
    if requested:
        if not re.fullmatch(r"gemini-[\w.-]+", requested):
            raise ValueError("--gemini-model must be a Gemini slug from agy models")
        return requested
    with tempfile.TemporaryDirectory() as tmp:
        available = execute([agy, "models"], tmp, 45)
    for line in available.splitlines():
        slug = line.strip().split()
        if slug and re.fullmatch(r"gemini-\d[\w.-]*", slug[0]):
            return slug[0]
    raise RuntimeError("No Gemini model listed. Check agy login --status and agy models.")


def visited_urls(data):
    """Keep URL fields only, never the user's search terms, snippets or full trace."""
    urls = set()
    if isinstance(data, list):
        for value in data:
            urls.update(visited_urls(value))
    elif isinstance(data, dict):
        for field, value in data.items():
            if field.lower() in ("url", "uri", "source_url") and isinstance(value, str):
                if value.startswith("https://"):
                    urls.add(value)
            elif isinstance(value, (dict, list)):
                urls.update(visited_urls(value))
    return urls


def antigravity(binary, model, prompt, tmp, timeout, audit):
    denied = ["command(*)", "write_file(*)", "read_file(*)", "mcp(*)",
              "execute_url(*)", "download_url(*)"]
    if not audit:
        denied.append("read_url(*)")
    settings = {"permissions": {"deny": denied}, "toolPermission": "request-review"}
    argv = [binary, "--input-format", "stream-json", "--output-format", "stream-json",
            "--disable-slash-commands", "--sandbox", "--model", model,
            "--settings", json.dumps(settings), "--print-timeout", f"{timeout}s"]
    message = {"event": "user", "message": {"content": prompt}}
    output = execute(argv, tmp, timeout, json.dumps(message, ensure_ascii=False) + "\n")
    try:
        events = [json.loads(line) for line in output.splitlines() if line.strip()]
        results = [event["result"] for event in events if event.get("event") == "result"]
        selected = [event["init"]["model"] for event in events if event.get("event") == "init"]
        if selected != [model] or len(results) != 1 or results[0]["status"] != "SUCCESS":
            raise RuntimeError("agy did not confirm the requested model and a successful turn")
        steps = [event["step_update"] for event in events if event.get("event") == "step_update"]
        lookup = visited_urls([s.get("tool_info") for s in steps
                               if s.get("state") == "DONE" and not s.get("error") and
                               s.get("tool_name") in {"search_web", "read_url_content"}])
        return results[0]["response"], lookup
    except (AttributeError, ValueError, KeyError, TypeError) as exc:
        raise RuntimeError("Invalid agy stream. Check agy --version.") from exc


def codex(binary, model, prompt, tmp, timeout, audit):
    output = Path(tmp) / "reply.txt"
    argv = [binary]
    if audit:
        argv.append("--search")
    else:
        argv += ["-c", 'web_search="disabled"']
    argv += ["exec", "--ephemeral", "--ignore-user-config", "--skip-git-repo-check",
             "--disable", "shell_tool", "--disable", "apps", "--disable", "plugins",
             "--disable", "multi_agent", "--json",
             "--sandbox", "read-only", "--color", "never", "--output-last-message", str(output)]
    if model:
        argv += ["--model", model]
    events = execute(argv + ["-"], tmp, timeout, prompt)
    if not output.is_file() or output.is_symlink():
        raise RuntimeError("Codex did not return a final response")
    try:
        lookup = set()
        for line in events.splitlines():
            event = json.loads(line) if line.strip() else {}
            item = event.get("item", {})
            if (event.get("type") != "item.completed" or item.get("type") != "web_search"
                    or item.get("error") or item.get("status") in ("failed", "incomplete")):
                continue
            lookup.update(visited_urls(item.get("results")))
            action = item.get("action") or {}
            if action.get("type") in ("open_page", "find_in_page") and not action.get("error"):
                lookup.update(visited_urls({"url": action.get("url")}))
    except (ValueError, AttributeError) as exc:
        raise RuntimeError("Invalid Codex event stream") from exc
    return output.read_text(encoding="utf-8"), lookup


class Pair:
    def __init__(self, args):
        self.agy, self.codex = find_cli("agy"), find_cli("codex")
        self.gemini = gemini_model(self.agy, args.gemini_model)
        self.gpt = args.gpt_model
        if self.gpt and not re.fullmatch(r"gpt-[\w.-]+", self.gpt):
            raise ValueError("Choose a GPT model for --gpt-model")
        self.timeout = args.timeout
        self.audit = args.command == "audit"
        self.errors = []

    def __call__(self, role, prompt):
        if role not in ("gemini", "gpt"):
            raise ValueError("Unknown role")
        print(f"Requesting {role} · {self.gemini if role == 'gemini' else self.gpt or 'Codex default'}",
              file=sys.stderr, flush=True)
        try:
            with tempfile.TemporaryDirectory(prefix="fish-review-") as tmp:
                fn, binary, model = ((antigravity, self.agy, self.gemini) if role == "gemini"
                                     else (codex, self.codex, self.gpt))
                reply, lookup = fn(binary, model, prompt, tmp, self.timeout, self.audit)
                if not isinstance(reply, str) or not reply.strip():
                    raise RuntimeError(f"{role} returned no text")
                if self.audit:
                    return reply.strip(), lookup
                return reply.strip()
        except (RuntimeError, OSError, UnicodeError) as exc:
            self.errors.append(role)
            print(f"{role} failed: {exc}", file=sys.stderr)
            raise RuntimeError(f"{role} request failed") from exc
