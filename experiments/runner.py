"""Run one isolated solver at a time and retain each attempted configuration."""
import hashlib
import json
import os
import platform
import sqlite3
import subprocess
import time
from functools import lru_cache

import psutil

from common import DATA, INSTANCES, LIMIT, OUTPUT, RESULTS, ROOT, digest, seed, write_json

executable_name = "tsp.exe" if os.name == "nt" else "tsp"
EXE = OUTPUT / "build" / executable_name
if not EXE.is_file():
    # Older output directories shared the workspace solver.
    EXE = ROOT / "build" / executable_name
SAMPLES = 256
SALTS = (0x243F6A8885A308D3, 0x13198A2E03707344, 0xA4093822299F31D0, 0x082EFA98EC4E6C89)
TRACE_FIELDS = ["evaluated", "current_length", "best_length", "temperature", "worse", "accepted_worse"]


def pin_cpu():
    proc = psutil.Process()
    if not hasattr(proc, "cpu_affinity"):
        return None
    core = proc.cpu_affinity()[0]
    proc.cpu_affinity([core])
    return core


def settings(instance, algorithm, repeat=0, budget=100_000, mode="eval",
             p0=0.8, ratio=0.01, trace_step=0, regime="eval", memory=LIMIT, explicit_seed=None):
    return dict(instance_id=instance, algorithm=algorithm, repeat=repeat,
                seed=seed(instance, repeat, regime) if explicit_seed is None else explicit_seed,
                seed_regime=regime, budget_type=mode, search_budget=budget, p0=p0,
                ratio=ratio, samples=SAMPLES, memory_limit_bytes=memory, trace_step=trace_step)


def command(config, path=None):
    c = config
    return [str(EXE), str(path or DATA / "processed" / f'{c["instance_id"]}.txt'), c["algorithm"],
            *map(str, (c["budget_type"], c["search_budget"], c["seed"], c["p0"],
                       c["ratio"], c["samples"], c["memory_limit_bytes"], c["trace_step"]))]


def validate_route(route, length, matrix):
    n = len(matrix)
    if len(route) != n + 1 or route[0] != route[-1] or sorted(route[:-1]) != list(range(n)):
        raise ValueError("Solver returned an invalid permutation or open route")
    total = sum(matrix[a][b] for a, b in zip(route, route[1:]))
    if total != length:
        raise ValueError(f"Independent path verification failed: {total} != {length}")


@lru_cache(maxsize=None)
def matrix_of(instance):
    path = DATA / "processed" / f"{instance}.txt"
    with path.open(encoding="ascii") as f:
        n = int(next(f))
        rows = [list(map(int, line.split())) for line in f]
    if len(rows) != n or any(len(row) != n for row in rows):
        raise ValueError(path)
    return rows


def invoke(config, path=None):
    t = time.perf_counter()
    with subprocess.Popen(command(config, path), stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace") as process:
        watch_status = None
        if config["algorithm"] == "hk":
            watcher = psutil.Process(process.pid)
            deadline = t + config["search_budget"] / 1000 + 2
            while process.poll() is None:
                try:
                    too_large = watcher.memory_info().rss > config["memory_limit_bytes"]
                except psutil.NoSuchProcess:
                    break
                if too_large or time.perf_counter() > deadline:
                    watch_status = "memory_limit_actual" if too_large else "timeout"
                    process.kill()
                    break
                time.sleep(0.015)
        try:
            stdout, stderr = process.communicate(timeout=65)
        except subprocess.TimeoutExpired:
            process.kill()
            stdout, stderr = process.communicate()
            watch_status = "timeout"
    if watch_status or process.returncode:
        result = dict(status=watch_status or "process_error", runtime_ms=None,
                      peak_memory_mb=None, evaluated_candidates=None, initialization_evaluations=None,
                      initial_length=None, best_length=None, initial_route=[], best_route=[], trace=[])
    else:
        try:
            result = json.loads(stdout)
        except ValueError:
            result = dict(status="invalid_output", runtime_ms=None, peak_memory_mb=None,
                          evaluated_candidates=None, initialization_evaluations=None,
                          initial_length=None, best_length=None, initial_route=[], best_route=[], trace=[])
    result.update(return_code=process.returncode, stderr=stderr or None,
                  invocation_ms=(time.perf_counter() - t) * 1000)
    if watch_status or result["status"] == "invalid_output":
        result["partial_stdout"] = stdout or None
    return result


class Campaign:
    def __init__(self):
        self.core = pin_cpu()
        self.binary = digest(EXE)
        self.matrices = {name: digest(DATA / "processed" / f"{name}.txt") for name in INSTANCES}
        self.results = RESULTS / "raw"
        self.results.mkdir(parents=True, exist_ok=True)
        cache = OUTPUT / "build"
        cache.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(cache / "runs.sqlite3")
        self.db.execute("CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, record TEXT NOT NULL)")
        self.log = RESULTS / "logs" / "campaign.jsonl"
        self.log.parent.mkdir(parents=True, exist_ok=True)
        self.solver_runs = self.cached_runs = 0

    def record_event(self, **event):
        with self.log.open("a", encoding="utf-8") as f:
            print(json.dumps(dict(utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **event)),
                  file=f)

    def solve(self, config):
        name = config["instance_id"]
        identity = {**config, "solver_sha256": self.binary, "matrix_sha256": self.matrices[name]}
        run_id = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        cached = self.db.execute("SELECT record FROM runs WHERE id = ?", (run_id,)).fetchone()
        if cached:
            self.cached_runs += 1
            return json.loads(cached[0])
        result = invoke(config)
        size, optimum, _ = INSTANCES[name]
        elapsed = result["runtime_ms"]
        record = dict(**identity, run_id=run_id, city_count=size, optimal_length=optimum, **result)
        record["budget_overrun_ms"] = (max(0.0, elapsed - config["search_budget"])
                                       if config["budget_type"] == "time" and elapsed is not None else None)
        record["peak_memory_metric"] = "PeakWorkingSetSize" if os.name == "nt" else "ru_maxrss"
        record["proof_completed"] = config["algorithm"] == "hk" and result["status"] == "ok"
        record["rng_seeds"] = dict(zip(("start", "candidate", "temperature", "acceptance"),
                                       (config["seed"] ^ salt for salt in SALTS)))
        for prefix in ("initial", "best"):
            route, value = result[f"{prefix}_route"], result[f"{prefix}_length"]
            if route or value is not None:
                try:
                    validate_route(route, value, matrix_of(name))
                    if value < optimum or (record["proof_completed"] and prefix == "best" and value != optimum):
                        raise ValueError(f"Unexpected validated length {value} (official {optimum})")
                except ValueError as error:
                    record.update(status="validation_error", validation_error=str(error), proof_completed=False)
                    break
        with self.db:
            self.db.execute("INSERT INTO runs VALUES (?, ?)", (run_id, json.dumps(record)))
        self.solver_runs += 1
        return record

    def phase(self, phase, configs):
        path = self.results / f"{phase}.jsonl"
        source = {name: getattr(self, name) for name in ("solver_runs", "cached_runs")}
        t = time.perf_counter()
        self.record_event(event="phase_start", phase=phase)
        rows = []
        temp = path.with_suffix(".jsonl.tmp")
        with temp.open("w", encoding="utf-8") as f:
            for index, config in enumerate(configs, 1):
                row = self.solve(config)
                rows.append(row)
                print(json.dumps(row), file=f)
                if index % 100 == 0:
                    print(f"{phase}: {index} rows", flush=True)
        temp.replace(path)
        self.record_event(event="phase_end", phase=phase, records=len(rows),
                          elapsed_s=time.perf_counter() - t,
                          **{key: getattr(self, key) - old for key, old in source.items()})
        print(f"{phase}: {len(rows)} records in {time.perf_counter()-t:.1f}s", flush=True)
        return rows


def log_environment(core, solver_hash):
    import importlib.metadata as md
    import sys
    cpu = platform.processor()
    windows = None
    if os.name == "nt":
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            cpu = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as key:
            windows = {field: winreg.QueryValueEx(key, field)[0] for field in ("DisplayVersion", "CurrentBuild", "UBR")}
    compilation = RESULTS / "logs" / "build.txt"
    write_json(RESULTS / "logs" / "environment.json", {
        "cpu": cpu, "logical_cores": psutil.cpu_count(), "physical_cores": psutil.cpu_count(logical=False),
        "affinity_logical_core": core, "ram_bytes": psutil.virtual_memory().total, "os": platform.platform(),
        "windows_version": windows, "python": sys.version, "solver_sha256": solver_hash,
        "compiler_evidence": compilation.read_text("utf-8", errors="replace").splitlines() if compilation.exists() else None,
        "compiler_flags": "/std:c++17 /O2 /DNDEBUG /EHsc /W4 /MT" if os.name == "nt" else "-std=c++17 -O3 -DNDEBUG",
        "packages": {pkg: md.version(pkg) for pkg in
                     ("numpy", "pandas", "psutil")},
        "memory": "OS process peak working set, binary MiB, includes parsing and process image",
        "held_karp_watchdog": "15 ms polled RSS, hard process commit cap when available; deadline + 2 s process guard",
        "trace_fields": TRACE_FIELDS,
    })
