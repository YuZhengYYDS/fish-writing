"""Exercise the CLI and both transport protocols without a network or signed-in CLIs."""

import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/fish-writing/scripts"
sys.path.insert(0, str(SCRIPTS))
import citations
import providers


class Providers(unittest.TestCase):
    def test_agy_single_turn(self):
        init = {"event": "init", "init": {"model": "gemini-test"}}
        done = {"event": "result", "result": {"status": "SUCCESS", "response": "answer"}}
        tool = {"event": "step_update", "step_update": {"tool_name": "search_web", "state": "DONE"}}

        def run(*events):
            with patch.object(providers, "execute", return_value="\n".join(map(json.dumps, events))) as proc:
                value = providers.antigravity("agy", "gemini-test", "private source", ".", 60, True)
                cmd, _, _, stdin = proc.call_args.args
                self.assertNotIn("private source", str(cmd))
                self.assertEqual(json.loads(stdin)["message"]["content"], "private source")
                self.assertIn("--sandbox", cmd)
                self.assertNotIn("--continue", cmd)
                return value

        self.assertEqual(run(init, tool, done), ("answer", True))
        self.assertEqual(run(init, done), ("answer", False))
        for events in ((done,), (init, done, done), (init, {"event": "result", "result": {"status": "ERROR"}})):
            with self.assertRaises(RuntimeError):
                run(*events)

    def test_transport_does_not_echo_source(self):
        with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess(
                ["provider"], 1, stdout=b"", stderr=b"account or private text")):
            with self.assertRaises(RuntimeError) as exc:
                providers.execute(["provider"], ".", 1, "private text")
        self.assertNotIn("private", str(exc.exception))

    def test_location_disagreement(self):
        a = "gemini | date | manuscript Section 1 | p. 758 (Section 2) | notes"
        b = "gpt | date | manuscript Section 2 | Proceedings p. 758, Section 1 | notes"
        self.assertTrue(citations.conflicting_locations(a, b))
        self.assertFalse(citations.conflicting_locations(a, b.replace("Section 1", "Section 2")))
        self.assertTrue(citations.conflicting_locations("第 3 页", "第 4 页"))


# Stand-in executables read the real CLI arguments and stdin. No Internet required.
FAKE = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
cmd = Path(sys.argv[0]).name
args = sys.argv[1:]
if "--version" in args:
    print("test")
elif "login" in args:
    sys.exit(0)
elif "models" in args:
    print("claude-other ignored\ngemini-4-test example")
elif cmd == "hallucinator-cli":
    assert "TEST_SOURCE" in Path("refs.bib").read_text()
    Path("raw.txt").write_text("Scanner output")
    Path("results.json").write_text(json.dumps([{"references": [{"status": "verified",
      "effective_status": "verified", "doi_info": {"doi": "10.1234/abc", "valid": True}}]}]))
else:
    prompt = sys.stdin.read()
    assert "TEST_SOURCE" in prompt and "TEST_SOURCE" not in str(args)
    assert "PRIVATE_NEIGHBOR" not in prompt
    assert not Path("main.tex").exists()
    audit = "original_inspected" in prompt
    if audit:
        assert "SECRET_REVIEW" not in prompt
        reply = json.dumps({"results":[{"key":"A","status":"verified","work_id":"doi:10.1234/abc",
            "evidence":"https://doi.org/10.1234/abc","claim":"Section 3","original_inspected":True,
            "pinpoint":"Section 2","notes":"SECRET_REVIEW checked"}]})
    elif cmd == "agy":
        reply = "CRITIQUE"
    else:
        assert "CRITIQUE" in prompt
        reply = "PROPOSAL"
    if cmd == "agy":
        if os.getenv("EDIT_BIB"):
            Path(os.environ["EDIT_BIB"]).write_text("PRIVATE_NEIGHBOR")
        print(json.dumps({"event":"init","init":{"model":"gemini-4-test"}}))
        if not os.getenv("NO_LOOKUP"):
            print(json.dumps({"event":"step_update","step_update":{"state":"DONE","tool_name":"search_web"}}))
        print(json.dumps({"event":"result","result":{"status":"SUCCESS","response":reply}}))
    else:
        assert "--ephemeral" in args and "read-only" in args and "shell_tool" in args
        assert ("--search" in args) == audit
        Path(args[args.index("--output-last-message")+1]).write_text(reply)
        print(json.dumps({"type":"item.completed","item":{"type":"web_search"}}))
'''


@unittest.skipIf(os.name == "nt", "POSIX executable fixtures")
class EndToEnd(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = dict(os.environ, HOME=str(self.root), PATH=str(self.root) + os.pathsep + os.environ["PATH"])
        for name in ("codex", "agy", "hallucinator-cli"):
            exe = self.root / name
            exe.write_text(FAKE, encoding="utf-8")
            exe.chmod(0o700)
        for name in ("WRITING_GUIDE.md", "PAPER_MAP.md", "main.tex"):
            (self.root / name).write_text("TEST_SOURCE")
        (self.root / "ignored.tex").write_text("PRIVATE_NEIGHBOR")
        (self.root / "main.aux").write_text(r"\citation{A}")
        (self.root / "refs.bib").write_text("@book{A,title={TEST_SOURCE},doi={10.1234/abc}}")
        self.audit = ["audit", "run", "--source", "main.tex", "--aux", "main.aux", "--bib", "refs.bib"]

    def cli(self, *args, code=0, script=SCRIPTS / "auto.py"):
        result = subprocess.run([sys.executable, str(script), *args], cwd=self.root, env=self.env,
                                capture_output=True, text=True)
        self.assertEqual(code, result.returncode, result.stdout + result.stderr)
        return result

    def test_review_and_install(self):
        self.cli("--antigravity", script=ROOT / "install.py")
        installed = self.root / ".gemini/config/skills/fish-writing"
        (installed / "extra.txt").write_text("keep")
        self.cli("--antigravity", script=ROOT / "install.py", code=2)
        self.cli("--antigravity", "--update", script=ROOT / "install.py")
        self.assertEqual(len(list(self.root.glob(".gemini/config/fish-writing-backups/*/previous/extra.txt"))), 1)
        self.cli("doctor", script=installed / "scripts/auto.py")
        self.cli("review", "first", "--source", "main.tex", script=installed / "scripts/auto.py")
        self.assertIn("PROPOSAL", (self.root / "first/REPORT.md").read_text())
        self.assertEqual(len(list((self.root / "first").glob("round-*.md"))), 4)
        self.assertEqual((self.root / "main.tex").read_text(), "TEST_SOURCE")

    def test_dry_run_and_independent_records(self):
        self.cli(*self.audit, "--dry-run")
        self.assertFalse((self.root / "run").exists())
        self.cli(*self.audit)
        for name in ("gemini", "gpt", "scan"):
            with (self.root / "run" / (name + ".tsv")).open() as stream:
                self.assertEqual(next(csv.DictReader(stream, delimiter="\t"))["status"], "verified")
        self.cli(*self.audit, code=2)

    def test_no_lookup(self):
        self.env["NO_LOOKUP"] = "1"
        self.cli(*self.audit, code=1)
        self.assertIn("pending", (self.root / "run/gemini.tsv").read_text())

    def test_scanner_receives_original_snapshot(self):
        self.env["EDIT_BIB"] = str(self.root / "refs.bib")
        self.cli(*self.audit, code=2)
        self.assertIn("过期", (self.root / "run/REPORT.md").read_text())
        self.assertIn("verified", (self.root / "run/scan.tsv").read_text())


if __name__ == "__main__":
    unittest.main()
