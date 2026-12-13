"""Measure audit scheduling and prompt bytes on synthetic data, with no network calls."""

import argparse
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
from statistics import median
import sys
import tempfile
import time
from unittest.mock import patch


def measure(auto):
    keys = [f"ref{i:02d}" for i in range(60)]
    calls = {"gemini": [], "gpt": []}

    class SimulatedPair:
        errors, gemini, gpt = [], "gemini-test", "gpt-test"

        def __init__(self, args):
            pass

        def __call__(self, role, prompt):
            # Alternating latency: a slow GPT batch, then a slow Gemini batch.
            index = len(calls[role])
            calls[role].append(len(prompt.encode()))
            time.sleep(0.080 if index % 2 == int(role == "gemini") else 0.020)
            return '{"results":[]}'

    def simulate_scan(*args, **kwargs):
        time.sleep(0.24)

    with tempfile.TemporaryDirectory() as tmp:
        src, bib, aux = (Path(tmp) / name for name in ("main.tex", "refs.bib", "main.aux"))
        src.write_text("\n\n".join(
            f"Observation {i}. " + "We compare two conditions under the same protocol. " * 8
            + r"The result follows from \cite{" + key + "}."
            for i, key in enumerate(keys + keys)), encoding="utf-8")
        bib.write_text("\n".join("@article{" + key + ",title={Paper " + key +
                                 " on experimental design},author={Example, A.},year={2020}}"
                                 for key in keys + [f"unused{i}" for i in range(20)]))
        aux.write_text(r"\citation{" + ",".join(keys) + "}")
        args = argparse.Namespace(command="audit", directory=Path(tmp) / "audit", source=[src],
                                  bib=[bib], evidence=[], aux=[aux], bbl=[], dry_run=False,
                                  no_scan=False, timeout=60, batch_size=5, full_context=False)
        with patch.object(auto, "Pair", SimulatedPair), patch.object(auto.scan, "run", simulate_scan), \
                patch.object(auto, "find_cli", return_value="unused"), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            start = time.perf_counter()
            status = auto.run(args)
            elapsed = time.perf_counter() - start
        assert status == 1, "No simulated verification should pass"
        assert len(calls["gemini"]) == 12 and calls["gemini"] == calls["gpt"]
    return elapsed, sum(map(sum, calls.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    sys.path.insert(0, str(args.repo / "skills/fish-writing/scripts"))
    import auto

    runs = [measure(auto) for _ in range(3)]
    print(json.dumps({"median_simulated_seconds": round(median(t for t, _ in runs), 3),
                      "model_calls": 24, "prompt_utf8_bytes": runs[-1][1]}))
