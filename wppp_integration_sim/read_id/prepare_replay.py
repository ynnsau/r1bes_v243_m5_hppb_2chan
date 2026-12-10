"""Convert SPR4 SignalTap exports into compact per-port read-ID stimuli."""
import argparse
import csv
from itertools import groupby
from pathlib import Path


# A quiet stalled AR bus cannot reveal its next ID. The first accepted AR after each
# diagnostic clear identifies the held line and ID. Verify that physical address, too.
RECOVERY = {
    "post_stream_idle": "lut_restart",
    "drain_enabled": "lut_restart",
    "repeat_drain_enabled": "second_lut_restart",
}


def capture_rows(path):
    with path.open(newline="") as file:
        reader = csv.reader(file)
        for row in reader:
            if row and row[0].strip() == "Data:":
                break
        header = [s.strip().removeprefix("ed_top_wrapper_typ2_inst|") for s in next(reader)]
        rows = [dict(zip(header, map(str.strip, row), strict=True)) for row in reader
                if row and row[0].strip().isdigit() and 1 <= int(row[0]) <= 1024]
    if [int(row[header[0]]) for row in rows] != list(range(1, 1025)):
        raise ValueError(f"{path}: expected 1,024 consecutive clock samples")
    return rows


def encode(rows, port, recovery):
    axi = f"axi{port}_"
    hb = f"wppprefetch_rw_inst_{port}|"

    def bus(row, field):
        return int(row[axi + field], 16)

    def fire(row, channel):
        return bool(bus(row, channel + "valid") and bus(row, channel + "ready"))

    issues = [row for row in rows if fire(row, "ar")]
    returns = sum(fire(row, "r") for row in rows)
    preset, preset_zero = -1, 0
    if issues:
        next_id = bus(issues[0], "arid[11..0]")
    elif recovery:
        first = next(row for row in recovery if fire(row, "ar"))
        preset = next_id = bus(first, "arid[11..0]")
        held_addresses = {int(row[hb + "hb_req_inst|active_base_addr[51..6]"], 16) for row in rows}
        if held_addresses != {bus(first, "araddr[51..6]")} or returns:
            raise ValueError("stalled and restarted line do not match")
        # With no response the real classifier selects RID zero. This is an explicit
        # initial-state assumption for a window that starts after the lockup.
        preset_zero = int(rows[0][hb + "lut_valid"])
    else:
        # The allocator value is immaterial to an empty table on a fully idle port.
        next_id = 0

    records = []
    for row in rows:
        ar, r = int(fire(row, "ar")), int(fire(row, "r"))
        arid = bus(row, "arid[11..0]") if ar else next_id
        rid = bus(row, "rid[11..0]") if r else 0
        if (ar and arid != next_id) or arid >= 1024 or rid >= 1024:
            raise ValueError("unexpected owner or allocator ID in WPPP-only capture")
        flags = (int(row[hb + "lut_in_use"]) << 2 | int(row[hb + "lut_valid"]) << 1 |
                 int(row[hb + "hb_resp_inst|stage_out_valid"]))
        records.append((ar, r, arid, rid, bus(row, "rresp[1..0]") if r else 0, flags))
        if ar:
            next_id = (next_id + 1) % 1024
    return (preset, preset_zero, len(issues), returns), records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("capture", nargs="+", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    for source in args.capture:
        rows = capture_rows(source)
        recovery = None
        if source.stem in RECOVERY:
            recovery = capture_rows(source.with_name(RECOVERY[source.stem] + ".csv"))
        for port in (0, 1):
            initial, records = encode(rows, port, recovery)
            path = args.output / f"{source.stem}_p{port}.trace"
            with path.open("w") as file:
                print(*initial, file=file)
                for values, identical in groupby(records):
                    print(sum(1 for _ in identical), *values, file=file)


if __name__ == "__main__":
    main()
