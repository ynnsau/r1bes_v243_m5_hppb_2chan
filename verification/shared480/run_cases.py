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
    return rows


parallel_runner.GROUPS = ("all",)
parallel_runner.cases = cases
if __name__ == "__main__":
    parallel_runner.main()
