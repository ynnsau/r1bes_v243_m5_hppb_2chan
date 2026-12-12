"""Check the fitted FIFO inputs before replaying direct and translated traffic."""
import hashlib
import json
import os
from pathlib import Path
import parallel_runner

here = Path(__file__).resolve().parent


def cases(group):
    rows = []
    for pattern in ("always", "two_of_three", "half", "stop8192", "split", "asymmetric"):
        for latency in (155, 605, 900):
            name = f"{pattern}_{latency}"
            rows.append((name, "traffic_tb", f"+NAME={name}", f"+PATTERN={pattern}",
                         f"+DELAY={latency}", "+GOAL=8192", "+CREDIT=0", "+PHASE=0", "+EXPECT=complete"))
    for wave, delay in (("cold_burst", 155), ("stream128", 605), ("burst8192", 155)):
        for phase in (0, 257):
            for extra in (0, 139):
                name = f"{wave}_phase{phase}_extra{extra}"
                rows.append((name, "traffic_tb", f"+NAME={name}", "+PATTERN=board",
                             f"+DELAY={delay}", "+GOAL=8192", "+CREDIT=0", f"+PHASE={phase}",
                             "+EXPECT=complete", f"+EVEN_EXTRA={extra}", f"+WAVE={here / (wave+'.ready')}"))
    for pattern in ("board", "fast", "pause", "delayed_migration", "asymmetric"):
        for delay, extra in ((155, 0), (91, 139), (605, 0)):
            name = f"mixed_{pattern}_{delay}_extra{extra}"
            rows.append((name, "shared_tb", f"+NAME={name}", f"+PATTERN={pattern}", f"+DELAY={delay}",
                         f"+EVEN_EXTRA={extra}", f"+WAVE={here/'cold_burst.ready'}", "+POLICY=rtl", "+CREDIT=0"))
    for pattern in ("pause", "delayed_migration"):
        name = f"translated_{pattern}"
        rows.append((name, "translated_shared_tb", f"+NAME={name}", f"+PATTERN={pattern}",
                     "+DELAY=91", "+EVEN_EXTRA=139", "+POLICY=rtl", "+CREDIT=0"))
    return rows


def verify_inputs():
    models = Path(os.environ.get("WPPP_FITTED_MODELS", here)).resolve()
    expected = json.loads((here / "sources.json").read_text())["fitted_baseline_inputs"]
    for name, digest in expected.items():
        path = (models if name.startswith("fitted_fifo_") else here) / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise SystemExit(f"Missing or changed replay input {path}. See verification/shared480/README.md")
    os.environ["WPPP_FITTED_MODELS"] = str(models)
    print(f"Verified {len(expected)} replay inputs. Fitted models in {models}", flush=True)



parallel_runner.GROUPS = ("all",)
parallel_runner.cases = cases
if __name__ == "__main__":
    verify_inputs()
    parallel_runner.main()
