"""Run the WPPP read-ID experiments in a private Questa library with per-case results."""
import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import os
import shutil
from pathlib import Path
import subprocess
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
GROUPS = ("all", "bounded", "table", "replay", "cause", "clear", "fabric", "soak", "long-stream", "board-stream")

# The two words after "pair" describe the fate of ID 874 followed by ID zero.
CAUSE_TAGS = {
    "control": (634,),
    "pair_late_late": (874,),
    "pair_late_stale": (874,),
    "pair_stale_late": (874,),
    "pair_stale_stale": (874,),
    "pair_extra_late": (874,),
    "pair_extra_stale": (874,),
    "wrong_index": (49, 634, 874, 959),
    "extra_gap": (0, 49, 634, 874, 959, 1023),
    "extra_boundary": (49, 634, 874, 959),
    "extra_abort": (49, 634, 874, 959),
    "extra_held": (0, 634, 959),
    "extra_offer": (634, 874),
    "miss_set": (49, 874),
    "miss_clear": (0, 49, 634, 874, 959, 1023),
    "late_return": (49, 634, 874, 959),
    "idle_flush": (634,),
    "flush_at_ar": (49, 959),
    "live_flush": (0, 49, 634, 874, 959, 1023),
    "duplicate_idle": (49, 959),
    "duplicate_reuse": (0, 634, 874, 1023),
}


def cases(group):
    rows = []
    if group in ("all", "bounded", "table"):
        for gate in range(4):
            rows.append((f"bitmap_{gate}", "read_id_table_tb", f"+GATE={gate}"))
    if group in ("all", "bounded", "replay"):
        with (HERE / "replay/SOURCES.tsv").open() as file:
            for source in csv.DictReader(file, delimiter="\t"):
                stem = Path(source["capture"]).stem
                for port in (0, 1):
                    trace = HERE / "replay" / f"{stem}_p{port}.trace"
                    if not trace.is_file():
                        raise FileNotFoundError(trace)
                    rows.append((trace.stem, "read_id_replay_tb", f"+TRACE={trace}"))
    if group in ("all", "bounded", "cause"):
        for mode, tags in CAUSE_TAGS.items():
            for tag in tags:
                rows.append((f"{mode}_{tag}", "read_id_cause_tb", f"+MODE={mode}", f"+TAG={tag}"))

    if group in ("all", "bounded", "clear"):
        for mode in ("drain_then_clear", "live_before_reuse", "live_after_reuse"):
            for tag in (0, 49, 634, 874, 959, 1023):
                rows.append((f"{mode}_{tag}", "read_id_clear_tb", f"+MODE={mode}", f"+TAG={tag}"))

    def fabric(name, profile, lines=64, total=8192, seed=1, *extra):
        rows.append((name, "read_id_fabric_tb", f"+PROFILE={profile}", f"+LINES={lines}",
                     f"+TOTAL={total}", f"+SEED={seed}", *extra))

    if group in ("all", "bounded", "fabric"):
        fabric("stream_sample", "stream", 128, 16384)
        fabric("stream_page_sample", "stream", 64, 16384)
        for length in (1, 8, 63, 64, 65, 127, 128):
            fabric(f"fragment_{length}", "fast", length)
        for profile in ("all_ids", "aw_stall", "w_stall", "aw_w_stall", "pause", "owners", "errors", "reset"):
            fabric(profile, profile, 8 if profile == "all_ids" else 64)
        for first, second in ((0, 1023), (1, 1022), (255, 256), (511, 512), (634, 874), (49, 959)):
            fabric(f"late_{first}_{second}", "delayed", 1, 4096, 3, f"+TAG0={first}", f"+TAG1={second}")
        for seed in range(1, 13):
            fabric(f"random_{seed}", "random", 128, 8192, seed)
    if group in ("all", "bounded", "soak"):
        for seed in (17, 41, 73, 101):
            fabric(f"soak_{seed}", "random", 128, 262144, seed)
    if group in ("all", "long-stream"):
        fabric("stream_24m", "stream", 128, 12 * 1024 * 1024)
    if group in ("all", "board-stream"):
        # The production translator splits an aligned 128-line host hint at the 4 KiB boundary.
        fabric("stream_24m_page_split", "stream", 64, 12 * 1024 * 1024)
    return rows


def tcl_token(value):
    if any(c in value for c in "{}\n\r"):
        raise ValueError(f"unsupported Tcl list token {value!r}")
    return "{" + value + "}"


def summarize(log, output, selected):
    passes = {row[0]: [] for row in selected}
    failed = set()
    completed = set()
    active = None
    for raw in log.read_text().splitlines():
        line = raw.removeprefix("# ")
        if line.startswith("CASE_BEGIN "):
            name = line.split()[1]
            if active or name not in passes or name in completed:
                raise RuntimeError(f"unexpected simulator start: {line}")
            active = name
        elif line.startswith("CASE_END "):
            if active != line.split()[1]:
                raise RuntimeError(f"unpaired simulator end: {line}")
            completed.add(active)
            active = None
        elif active and line.startswith("EDGE_PASS "):
            passes[active].append(line)
        elif line.startswith(("** Error:", "** Fatal:")):
            failed.add(active or "compile")
    with output.open("w", newline="") as file:
        writer = csv.writer(file, delimiter="\t", lineterminator="\n")
        writer.writerow(("case", "status", "evidence"))
        for name, events in passes.items():
            passed = name in completed and len(events) == 1 and name not in failed
            writer.writerow((name, "pass" if passed else "fail", " ".join(events)))
            if not passed:
                failed.add(name)
    return failed


def batch_weight(row):
    # Give each uninterrupted stream its own worker and spread the seeded soaks
    # and million-pair sweeps across the remaining workers.
    name, top, *_ = row
    if name.startswith("stream_24m"):
        return 10000
    if name.startswith("soak_"):
        return 160
    if top == "read_id_table_tb":
        return 70
    if top == "read_id_fabric_tb":
        return 6
    return 1


def partition(rows, workers):
    batches = [[] for _ in range(min(workers, len(rows)))]
    loads = [0] * len(batches)
    for row in sorted(rows, key=batch_weight, reverse=True):
        slot = min(range(len(loads)), key=loads.__getitem__)
        batches[slot].append(row)
        loads[slot] += batch_weight(row)
    return batches


def run_batch(directory, rows):
    stamp = lambda: datetime.now(ZoneInfo("America/Chicago")).isoformat(timespec="seconds")
    started = stamp()
    with (directory / "cases.tcllist").open("w") as file:
        for row in rows:
            print(*(tcl_token(value) for value in row), file=file)
    log = directory / "questa.log"
    with log.open("w") as output:
        result = subprocess.run([str(REPO / "tools/questa.sh"), "-c", "-do", str(HERE / "run.tcl")],
                                cwd=directory, env=dict(os.environ, WPPP_EDGE_TB=str(HERE)),
                                stdout=output, stderr=subprocess.STDOUT, check=False)
    failed = summarize(log, directory / "summary.tsv", rows)
    return directory, started, stamp(), result.returncode, failed


def run_parallel(out, rows, workers):
    batches = partition(rows, workers)
    worker_root = out / "workers"
    worker_root.mkdir()
    directories = [worker_root / f"{i+1:02}" for i in range(len(batches))]
    for directory in directories:
        directory.mkdir()
    print(f"Running {len(rows)} cases in {len(batches)} private Questa libraries: {out}", flush=True)
    with ThreadPoolExecutor(max_workers=len(batches)) as pool:
        reports = list(pool.map(run_batch, directories, batches))

    # Preserve whole transcripts, so parallel messages cannot interleave two cases.
    failed = set()
    outcomes = {}
    with (out / "questa.log").open("wb") as merged, (out / "workers.tsv").open("w", newline="") as file:
        writer = csv.writer(file, delimiter="\t", lineterminator="\n")
        writer.writerow(("worker", "started", "completed", "exitcode", "cases"))
        for (directory, started, finished, code, errors), batch in zip(reports, batches, strict=True):
            writer.writerow((directory.name, started, finished, code, len(batch)))
            merged.write(f"WORKER {directory.name}\n".encode())
            with (directory / "questa.log").open("rb") as log:
                shutil.copyfileobj(log, merged)
            merged.write(b"\n")
            with (directory / "summary.tsv").open() as summary:
                for row in csv.DictReader(summary, delimiter="\t"):
                    outcomes[row["case"]] = row
            failed.update(errors)
            if code:
                failed.add("worker-" + directory.name)
    with (out / "summary.tsv").open("w", newline="") as summary:
        writer = csv.DictWriter(summary, fieldnames=("case", "status", "evidence"),
                                delimiter="\t", lineterminator="\n")
        writer.writeheader()
        for name, *_ in rows:
            writer.writerow(outcomes[name])
    return failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", choices=GROUPS, default="all")
    stamp = datetime.now(ZoneInfo("America/Chicago")).strftime("%Y%m%dT%H%M%S%z")
    parser.add_argument("--out", type=Path, default=HERE / "logs" / f"{stamp}-{os.getpid()}")
    parser.add_argument("--jobs", type=int, default=1, help="Parallel Questa workers with private libraries")
    parser.add_argument("--only", nargs="+", help="Run these named cases from the selected group")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    selected = cases(args.group)
    if args.only:
        missing = set(args.only) - {row[0] for row in selected}
        if missing:
            parser.error("Unknown cases: " + ", ".join(sorted(missing)))
        selected = [row for row in selected if row[0] in args.only]
    if not selected:
        parser.error("No cases selected")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    if args.jobs == 1 or len(selected) == 1:
        _, _, _, code, failed = run_batch(out, selected)
        if code:
            failed.add("simulator")
    else:
        failed = run_parallel(out, selected, args.jobs)
    passed = sum(row[0] not in failed for row in selected)
    print(f"{passed}/{len(selected)} cases passed: {out}", flush=True)
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
