"""Deployment-safe Python AST mutation testing harness for TicketFlow backend.

All mutations are applied strictly inside an isolated temporary copy of ``backend/``
with ``.env`` files excluded so live cloud services (Supabase, Azure, Razorpay,
Gmail SMTP, OpenAI) are never touched and the git working tree stays untouched.
"""

from __future__ import annotations

import argparse
import ast
import copy
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from pathlib import Path
import queue
from typing import Any, Callable, Optional


REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
DEFAULT_CONFIG = REPO_ROOT / "scripts" / "mutation_config.json"
DEFAULT_OUT_DIR = REPO_ROOT / "docs" / "mutation-testing"

IGNORE_PATTERNS = shutil.ignore_patterns(
    ".env",
    ".env.*",
    ".venv",
    "venv",
    "__pycache__",
    "*.pyc",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    "private_uploads",
    "*-firebase.json",
    "ticketflow-firebase.json",
)


@dataclass
class MutantSite:
    """Single deterministic AST mutation candidate."""

    index: int
    operator: str
    line: int
    col: int
    original: str
    mutated: str
    apply: Callable[[ast.AST], ast.AST]


@dataclass
class MutantResult:
    """Execution result for a single mutant."""

    mutant_id: str
    target_id: str
    subsystem: str
    source_file: str
    line: int
    operator: str
    original: str
    mutated: str
    status: str  # KILLED | SURVIVED | TIMEOUT | ERROR
    duration_sec: float
    detail: str


def _safe_unparse(node: ast.AST) -> str:
    try:
        text = ast.unparse(node)
    except Exception:
        return "<unparseable>"
    return " ".join(text.split())[:120]


def _is_docstring(parent: ast.AST, node: ast.AST) -> bool:
    if not isinstance(parent, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
        return False
    body = getattr(parent, "body", [])
    return bool(body) and body[0] is node and isinstance(node, ast.Expr) and isinstance(
        node.value, ast.Constant
    ) and isinstance(node.value.value, str)


def _is_print_call(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in {"print", "logging", "debug", "info", "warning", "error"}
    )


def _is_large_data_assign(node: ast.AST) -> bool:
    if not isinstance(node, ast.Assign):
        return False
    val = node.value
    if isinstance(val, (ast.List, ast.Tuple, ast.Set)) and len(val.elts) > 10:
        return True
    if isinstance(val, ast.Dict) and len(val.keys) > 10:
        return True
    return False


def _replace_node_at_path(tree: ast.AST, path: tuple[Any, ...], new_node: ast.AST) -> ast.AST:
    cloned = copy.deepcopy(tree)
    curr: Any = cloned
    for step in path[:-1]:
        if isinstance(step, tuple):
            attr, idx = step
            curr = getattr(curr, attr)[idx]
        else:
            curr = getattr(curr, step)
    last = path[-1]
    if isinstance(last, tuple):
        attr, idx = last
        getattr(curr, attr)[idx] = new_node
    else:
        setattr(curr, last, new_node)
    ast.fix_missing_locations(cloned)
    return cloned


def _iter_logic_nodes(root: ast.AST):
    """Yield (node, path) for mutable logic AST nodes, skipping annotations/imports/data tables."""
    stack: list[tuple[ast.AST, Optional[ast.AST], tuple[Any, ...]]] = [(root, None, ())]
    while stack:
        node, parent, path = stack.pop()
        if parent is not None and _is_docstring(parent, node):
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        if _is_print_call(node) or _is_large_data_assign(node):
            continue

        yield node, parent, path

        skip_fields = {"annotation", "returns", "type_comment"}
        for field, value in reversed(list(ast.iter_fields(node))):
            if field in skip_fields:
                continue
            if isinstance(value, ast.AST):
                stack.append((value, node, path + (field,)))
            elif isinstance(value, list):
                for idx in range(len(value) - 1, -1, -1):
                    item = value[idx]
                    if isinstance(item, ast.AST):
                        stack.append((item, node, path + ((field, idx),)))


def collect_mutants(source_text: str) -> list[MutantSite]:
    """Discover single-order AST mutation candidates in Python source text."""
    tree = ast.parse(source_text)
    sites: list[MutantSite] = []
    counter = 0

    binop_map: dict[type[ast.operator], tuple[type[ast.operator], str]] = {
        ast.Add: (ast.Sub, "-"),
        ast.Sub: (ast.Add, "+"),
        ast.Mult: (ast.FloorDiv, "//"),
        ast.Div: (ast.Mult, "*"),
        ast.FloorDiv: (ast.Div, "/"),
        ast.Mod: (ast.FloorDiv, "//"),
    }
    cmp_map: dict[type[ast.cmpop], tuple[type[ast.cmpop], str]] = {
        ast.Lt: (ast.LtE, "<="),
        ast.LtE: (ast.Lt, "<"),
        ast.Gt: (ast.GtE, ">="),
        ast.GtE: (ast.Gt, ">"),
        ast.Eq: (ast.NotEq, "!="),
        ast.NotEq: (ast.Eq, "=="),
        ast.In: (ast.NotIn, "not in"),
        ast.NotIn: (ast.In, "in"),
        ast.Is: (ast.IsNot, "is not"),
        ast.IsNot: (ast.Is, "is"),
    }

    for node, parent, path in _iter_logic_nodes(tree):
        line = getattr(node, "lineno", 0)
        col = getattr(node, "col_offset", 0)
        if not path:
            continue

        # 1. AOR: Arithmetic Operator Replacement
        if isinstance(node, ast.BinOp) and type(node.op) in binop_map:
            new_op_cls, _sym = binop_map[type(node.op)]
            orig_str = _safe_unparse(node)
            mut_node = copy.deepcopy(node)
            mut_node.op = new_op_cls()
            mut_str = _safe_unparse(mut_node)
            counter += 1

            def _apply_binop(t: ast.AST, p=path, mn=mut_node) -> ast.AST:
                return _replace_node_at_path(t, p, copy.deepcopy(mn))

            sites.append(MutantSite(counter, "AOR", line, col, orig_str, mut_str, _apply_binop))

        # 2. ROR: Relational Operator Replacement
        elif isinstance(node, ast.Compare):
            for idx, op in enumerate(node.ops):
                if type(op) in cmp_map:
                    new_op_cls, _sym = cmp_map[type(op)]
                    orig_str = _safe_unparse(node)
                    mut_node = copy.deepcopy(node)
                    mut_node.ops[idx] = new_op_cls()
                    mut_str = _safe_unparse(mut_node)
                    counter += 1

                    def _apply_cmp(t: ast.AST, p=path, mn=mut_node) -> ast.AST:
                        return _replace_node_at_path(t, p, copy.deepcopy(mn))

                    sites.append(MutantSite(counter, "ROR", line, col, orig_str, mut_str, _apply_cmp))

        # 3. LCR: Logical Connector Replacement (and <-> or)
        elif isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.And, ast.Or)):
            new_op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
            orig_str = _safe_unparse(node)
            mut_node = copy.deepcopy(node)
            mut_node.op = new_op
            mut_str = _safe_unparse(mut_node)
            counter += 1

            def _apply_boolop(t: ast.AST, p=path, mn=mut_node) -> ast.AST:
                return _replace_node_at_path(t, p, copy.deepcopy(mn))

            sites.append(MutantSite(counter, "LCR", line, col, orig_str, mut_str, _apply_boolop))

        # 4. UOI: Branch Condition Negation & Unary Not Removal
        elif isinstance(node, ast.If):
            orig_cond = _safe_unparse(node.test)
            mut_node = copy.deepcopy(node)
            if isinstance(mut_node.test, ast.UnaryOp) and isinstance(mut_node.test.op, ast.Not):
                mut_node.test = mut_node.test.operand
            else:
                mut_node.test = ast.UnaryOp(op=ast.Not(), operand=mut_node.test)
            mut_cond = _safe_unparse(mut_node.test)
            counter += 1

            def _apply_if(t: ast.AST, p=path, mn=mut_node) -> ast.AST:
                return _replace_node_at_path(t, p, copy.deepcopy(mn))

            sites.append(
                MutantSite(counter, "UOI", line, col, f"if {orig_cond}", f"if {mut_cond}", _apply_if)
            )

        # 5. CRR: Boolean & Numeric Boundary Constant Replacement
        elif isinstance(node, ast.Constant):
            # Avoid mutating dict/subscript string keys or regex/SQL text; focus on booleans & numbers
            if isinstance(node.value, bool):
                new_val = not node.value
                mut_node = ast.Constant(value=new_val)
                counter += 1

                def _apply_bool(t: ast.AST, p=path, mn=mut_node) -> ast.AST:
                    return _replace_node_at_path(t, p, copy.deepcopy(mn))

                sites.append(
                    MutantSite(counter, "CRR", line, col, repr(node.value), repr(new_val), _apply_bool)
                )
            elif isinstance(node.value, int) and not isinstance(node.value, bool):
                # Skip negative signs wrapped by UnaryOp(USub) or tiny slice index 0/1 inside Subscript
                if isinstance(parent, ast.Slice):
                    continue
                new_val = 1 if node.value == 0 else node.value + 1
                mut_node = ast.Constant(value=new_val)
                counter += 1

                def _apply_int(t: ast.AST, p=path, mn=mut_node) -> ast.AST:
                    return _replace_node_at_path(t, p, copy.deepcopy(mn))

                sites.append(
                    MutantSite(counter, "CRR", line, col, repr(node.value), repr(new_val), _apply_int)
                )
            elif isinstance(node.value, float):
                new_val = 1.0 if node.value == 0.0 else round(node.value + 0.1, 4)
                mut_node = ast.Constant(value=new_val)
                counter += 1

                def _apply_float(t: ast.AST, p=path, mn=mut_node) -> ast.AST:
                    return _replace_node_at_path(t, p, copy.deepcopy(mn))

                sites.append(
                    MutantSite(counter, "CRR", line, col, repr(node.value), repr(new_val), _apply_float)
                )

        # 6. Return Mutation: return <val> -> return None (when not already None or bool)
        elif isinstance(node, ast.Return) and node.value is not None:
            if isinstance(node.value, ast.Constant) and node.value.value is None:
                continue
            orig_str = _safe_unparse(node)
            mut_node = ast.Return(value=ast.Constant(value=None))
            mut_str = _safe_unparse(mut_node)
            counter += 1

            def _apply_ret(t: ast.AST, p=path, mn=mut_node) -> ast.AST:
                return _replace_node_at_path(t, p, copy.deepcopy(mn))

            sites.append(MutantSite(counter, "SDL", line, col, orig_str, mut_str, _apply_ret))

    return sites


def _sanitized_env(target_id: str) -> dict[str, str]:
    """Return an offline, deployment-safe environment for isolated pytest runs."""
    env = os.environ.copy()
    for key in list(env.keys()):
        if key.startswith(("SUPABASE_", "OPENAI_", "GEMINI_", "GROQ_", "GMAIL_", "TWILIO_", "AZURE_")):
            env.pop(key, None)
    env.update(
        {
            "APP_ENV": "test",
            "DATABASE_URL": "postgresql://mock:mock@localhost:5432/ticketflow_mock",
            "FIREBASE_SERVICE_ACCOUNT_PATH": "",
            "FIREBASE_SERVICE_ACCOUNT_JSON": "",
            "RAZORPAY_KEY_ID": "rzp_test_mock_key",
            "RAZORPAY_KEY_SECRET": "mock_razorpay_secret",
            "RAZORPAY_WEBHOOK_SECRET": "mock_webhook_secret",
            "RATE_LIMIT_ENABLED": "true" if target_id == "rate_limiter" else "false",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
    )
    return env


def _run_pytest(
    python_exe: str,
    cwd: Path,
    tests: list[str],
    env: dict[str, str],
    timeout_sec: float,
    stop_fast: bool = True,
) -> tuple[str, float, str]:
    cmd = [
        python_exe,
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        "-o",
        "asyncio_default_fixture_loop_scope=function",
        "--tb=short",
    ]
    if stop_fast:
        cmd.append("-x")
    cmd.extend(tests)

    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        dt = time.perf_counter() - t0
        if proc.returncode == 0:
            return "PASSED", dt, ""
        # Extract the short assertion/failure summary line
        lines = [ln.strip() for ln in (proc.stdout + "\n" + proc.stderr).splitlines() if ln.strip()]
        summary = " | ".join(lines[-3:])[:220]
        return "FAILED", dt, summary
    except subprocess.TimeoutExpired:
        dt = time.perf_counter() - t0
        return "TIMEOUT", dt, f"Exceeded {timeout_sec:.1f}s timeout"


def run_mutation_suite(
    config_path: Path,
    out_dir: Path,
    python_exe: str,
    selected_targets: Optional[set[str]] = None,
    selected_batches: Optional[set[str]] = None,
    max_mutants: Optional[int] = None,
    workers: int = 4,
) -> dict[str, Any]:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    timeout_mult = float(config.get("timeout_multiplier", 4.0))
    min_timeout = float(config.get("min_timeout_seconds", 15.0))
    targets = config["targets"]
    if selected_batches:
        targets = [t for t in targets if t.get("batch") in selected_batches]
    if selected_targets:
        targets = [t for t in targets if t["id"] in selected_targets]

    out_dir.mkdir(parents=True, exist_ok=True)
    all_results: list[MutantResult] = []
    target_summaries: list[dict[str, Any]] = []
    worker_count = max(1, workers)

    with tempfile.TemporaryDirectory(prefix="ticketflow_mut_") as tmp_root:
        worker_dirs: list[Path] = []
        db_dir = REPO_ROOT / "database"
        fe_api = REPO_ROOT / "frontend" / "lib" / "api.ts"
        for idx in range(worker_count):
            worker_root = Path(tmp_root) / f"worker_{idx}"
            sandbox_backend = worker_root / "backend"
            shutil.copytree(BACKEND_DIR, sandbox_backend, ignore=IGNORE_PATTERNS)
            if db_dir.exists():
                shutil.copytree(db_dir, worker_root / "database", ignore=IGNORE_PATTERNS)
            if fe_api.exists():
                dest_fe = worker_root / "frontend" / "lib" / "api.ts"
                dest_fe.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(fe_api, dest_fe)
            for env_file in sandbox_backend.glob(".env*"):
                if env_file.name != ".env.example":
                    env_file.unlink(missing_ok=True)
            worker_dirs.append(sandbox_backend)

        primary_sandbox = worker_dirs[0]
        print(
            f"[sandbox] Prepared {worker_count} isolated worker copies under {tmp_root} (.env excluded)",
            flush=True,
        )

        for target in targets:
            tid = target["id"]
            src_rel = target["source"]
            tests = target["tests"]
            src_path = primary_sandbox / src_rel
            env = _sanitized_env(tid)

            missing_tests = [t for t in tests if not (primary_sandbox / t).exists()]
            if not src_path.exists() or missing_tests:
                print(f"[skip] {tid}: missing source or tests ({missing_tests})", flush=True)
                target_summaries.append(
                    {
                        "target_id": tid,
                        "subsystem": target["subsystem"],
                        "source_file": src_rel,
                        "tests": tests,
                        "baseline_status": "SKIPPED",
                        "total": 0,
                        "killed": 0,
                        "timeout": 0,
                        "survived": 0,
                        "error": 0,
                        "mutation_score_pct": 0.0,
                    }
                )
                continue

            base_status, base_dt, base_detail = _run_pytest(
                python_exe, primary_sandbox, tests, env, timeout_sec=60.0, stop_fast=False
            )
            if base_status != "PASSED":
                print(
                    f"[abort-target] {tid} baseline failed ({base_dt:.2f}s): {base_detail}",
                    flush=True,
                )
                target_summaries.append(
                    {
                        "target_id": tid,
                        "subsystem": target["subsystem"],
                        "source_file": src_rel,
                        "tests": tests,
                        "baseline_status": f"FAILED ({base_detail})",
                        "total": 0,
                        "killed": 0,
                        "timeout": 0,
                        "survived": 0,
                        "error": 0,
                        "mutation_score_pct": 0.0,
                    }
                )
                continue

            timeout_sec = max(min_timeout, base_dt * timeout_mult)
            orig_source = src_path.read_text(encoding="utf-8")
            orig_tree = ast.parse(orig_source)
            sites = collect_mutants(orig_source)
            if max_mutants is not None:
                sites = sites[:max_mutants]

            print(
                f"[target] {tid} ({src_rel}): baseline {base_dt:.2f}s, "
                f"{len(sites)} mutants, timeout={timeout_sec:.1f}s, workers={worker_count}",
                flush=True,
            )

            counts = {"KILLED": 0, "TIMEOUT": 0, "SURVIVED": 0, "ERROR": 0}
            target_results: list[Optional[MutantResult]] = [None] * len(sites)
            pool_q: queue.Queue[Path] = queue.Queue()
            for wdir in worker_dirs:
                pool_q.put(wdir)

            def _eval_mutant(pos: int, site: MutantSite) -> tuple[int, MutantResult]:
                mid = f"MUT-{tid.upper()}-{site.index:03d}"
                try:
                    mut_tree = site.apply(orig_tree)
                    mut_code = ast.unparse(mut_tree)
                    compile(mut_code, str(src_rel), "exec")
                except Exception as exc:
                    return pos, MutantResult(
                        mid, tid, target["subsystem"], src_rel, site.line,
                        site.operator, site.original, site.mutated,
                        "ERROR", 0.0, f"Compile/unparse error: {exc}",
                    )

                wdir = pool_q.get()
                w_src = wdir / src_rel
                try:
                    w_src.write_text(mut_code, encoding="utf-8")
                    run_status, dt, detail = _run_pytest(
                        python_exe, wdir, tests, env, timeout_sec=timeout_sec, stop_fast=True
                    )
                finally:
                    w_src.write_text(orig_source, encoding="utf-8")
                    pool_q.put(wdir)

                if run_status == "FAILED":
                    m_status = "KILLED"
                elif run_status == "TIMEOUT":
                    m_status = "TIMEOUT"
                else:
                    m_status = "SURVIVED"
                return pos, MutantResult(
                    mid, tid, target["subsystem"], src_rel, site.line,
                    site.operator, site.original, site.mutated,
                    m_status, round(dt, 3), detail,
                )

            with ThreadPoolExecutor(max_workers=worker_count) as executor:
                futures = [executor.submit(_eval_mutant, i, site) for i, site in enumerate(sites)]
                completed_cnt = 0
                for fut in as_completed(futures):
                    pos, res = fut.result()
                    target_results[pos] = res
                    counts[res.status] += 1
                    completed_cnt += 1
                    if completed_cnt % 50 == 0 and completed_cnt < len(sites):
                        print(f"    ... {tid}: {completed_cnt}/{len(sites)} evaluated", flush=True)

            for res in target_results:
                if res is not None:
                    all_results.append(res)

            total = len(sites)
            effective_total = total - counts["ERROR"]
            killed_strict = counts["KILLED"]
            score = round((killed_strict / total) * 100.0, 2) if total else 0.0
            print(
                f"  -> {tid}: {killed_strict}/{total} killed ({score:.2f}%), "
                f"survived={counts['SURVIVED']}, timeout={counts['TIMEOUT']}, error={counts['ERROR']}",
                flush=True,
            )
            target_summaries.append(
                {
                    "target_id": tid,
                    "subsystem": target["subsystem"],
                    "source_file": src_rel,
                    "tests": tests,
                    "baseline_status": "PASSED",
                    "baseline_sec": round(base_dt, 3),
                    "total": total,
                    "killed": counts["KILLED"],
                    "timeout": counts["TIMEOUT"],
                    "survived": counts["SURVIVED"],
                    "error": counts["ERROR"],
                    "mutation_score_pct": score,
                }
            )

    return {
        "targets": target_summaries,
        "mutants": [asdict(r) for r in all_results],
    }


def _write_summary_outputs(
    out_dir: Path, target_summaries: list[dict[str, Any]], all_results: list[dict[str, Any]]
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    total_all = sum(s["total"] for s in target_summaries)
    error_all = sum(s["error"] for s in target_summaries)
    killed_strict = sum(s["killed"] for s in target_summaries)
    survived_all = sum(s["survived"] for s in target_summaries)
    eff_all = total_all - error_all
    overall_score = round((killed_strict / total_all) * 100.0, 2) if total_all else 0.0

    summary = {
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "overall": {
            "total_mutants": total_all,
            "effective_mutants": eff_all,
            "killed": killed_strict,
            "timeout": sum(s["timeout"] for s in target_summaries),
            "survived": survived_all,
            "error": error_all,
            "mutation_score_pct": overall_score,
        },
        "targets": target_summaries,
        "mutants": all_results,
    }

    json_path = out_dir / "mutation-summary.json"
    json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    csv_path = out_dir / "mutation-results.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            [
                "Mutant ID",
                "Target ID",
                "Subsystem",
                "Source File",
                "Line",
                "Operator",
                "Original",
                "Mutated",
                "Status",
                "Duration (s)",
                "Detail",
            ]
        )
        for r in all_results:
            writer.writerow(
                [
                    r["mutant_id"],
                    r["target_id"],
                    r["subsystem"],
                    r["source_file"],
                    r["line"],
                    r["operator"],
                    r["original"],
                    r["mutated"],
                    r["status"],
                    r["duration_sec"],
                    r["detail"],
                ]
            )

    print(f"\n[done] Overall Mutation Score: {killed_strict}/{total_all} ({overall_score:.2f}%)", flush=True)
    print(f"[done] JSON: {json_path}", flush=True)
    print(f"[done] CSV : {csv_path}", flush=True)
    return summary


def merge_summaries(input_files: list[Path], out_dir: Path) -> dict[str, Any]:
    """Merge multiple batch mutation-summary.json files (latest entry per target_id wins)."""
    by_target: dict[str, dict[str, Any]] = {}
    mutants_by_target: dict[str, list[dict[str, Any]]] = {}
    for path in input_files:
        data = json.loads(path.read_text(encoding="utf-8"))
        for t in data.get("targets", []):
            t_copy = dict(t)
            tot = t_copy.get("total", 0)
            k = t_copy.get("killed", 0)
            t_copy["mutation_score_pct"] = round((k / tot) * 100.0, 2) if tot else 0.0
            by_target[t_copy["target_id"]] = t_copy
            mutants_by_target[t_copy["target_id"]] = []
        for m in data.get("mutants", []):
            mutants_by_target.setdefault(m["target_id"], []).append(m)

    merged_targets = list(by_target.values())
    merged_mutants = [m for tid in by_target for m in mutants_by_target.get(tid, [])]
    return _write_summary_outputs(out_dir, merged_targets, merged_mutants)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run isolated AST mutation tests for TicketFlow backend.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--targets", nargs="*", help="Optional subset of target IDs to run.")
    parser.add_argument("--batches", nargs="*", help="Optional subset of batch names (e.g. B1 B2).")
    parser.add_argument("--max-mutants", type=int, default=None, help="Cap mutants per file.")
    parser.add_argument("--workers", type=int, default=4, help="Parallel isolated worker sandboxes.")
    parser.add_argument("--merge", nargs="+", type=Path, help="Merge summary JSON files into --output-dir.")
    args = parser.parse_args()

    if args.merge:
        merge_summaries(args.merge, args.output_dir)
        return 0

    selected = set(args.targets) if args.targets else None
    batches = set(args.batches) if args.batches else None
    summary = run_mutation_suite(
        config_path=args.config,
        out_dir=args.output_dir,
        python_exe=args.python,
        selected_targets=selected,
        selected_batches=batches,
        max_mutants=args.max_mutants,
        workers=args.workers,
    )
    _write_summary_outputs(args.output_dir, summary["targets"], summary["mutants"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
