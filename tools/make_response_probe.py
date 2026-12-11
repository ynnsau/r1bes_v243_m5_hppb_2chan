#!/usr/bin/env python3
"""Build the WPPP response FIFO Signal Tap session from the release analyzer."""
import argparse
from pathlib import Path
import xml.etree.ElementTree as ET
from xml.dom import minidom

DESIGN = Path(__file__).resolve().parents[1] / "hardware_test_design"
BASE = DESIGN / "wppp_v3_stall.stp"
SESSION = DESIGN / "wppp_response_fifo.stp"
PRESETS = ("fifo_pressure", "engine_stop", "engine_enqueue")
FABRIC = ("intel_rtile_cxl_top_inst|intel_rtile_cxl_top_0|inst_cxl_type2_top|"
          "cxl_t2ip_sip_top|cxl_t2ip_sip_inst|bbs|bbs|")


def probes(port):
    """Return the bus or scalar, low-to-high indices, and programmable comparator group."""
    shim = FABRIC + f"u_axi2cci_shim{port}|"
    fifo = shim + "axi_rd_rsp_fifo|"
    engine = f"ed_top_wrapper_typ2_inst|wppprefetch_rw_inst_{port}|"
    yield shim + "axi_r_din_rvalid_clkd", (), "pressure"
    yield fifo + "fifo_read", (), None
    yield fifo + "fifo_count", tuple(range(10)), "count_msb"
    yield fifo + "fifo_w_ptr", tuple(range(9)), None
    yield fifo + "fifo_r_ptr", tuple(range(9)), None
    yield fifo + "valid", (0, 1), None
    yield shim + "axi_r_din_clkd.rid", tuple(range(12)), None
    yield engine + "hb_req_inst|curr_arid", tuple(range(10)), None
    yield engine + "hb_req_inst|ar_fire", (), None
    yield engine + "hb_resp_inst|read_lut", (), None
    yield engine + "hb_resp_inst|debug_last_clear_rid", tuple(range(10)), None
    yield engine + f"lut_inst|id2addr_valids[{(614, 621)[port]}]", (), None
    yield engine + "hb_req_inst|debug_busy_id_cycles[7]", (), "stop"
    yield engine + "hb_resp_inst|debug_unmapped_r", (), "stop"
    yield engine + "ncp_inst|curr_fifo_size", tuple(range(8)), None
    yield engine + "ncp_inst|resp2ncp_fifo|fifo_0|scfifo_component|auto_generated|dpfifo|full_dff", (), None


def match(name, enabled):
    pattern, gate = ("1", 1) if enabled else ("X", 0)
    return f"(mbpm('{pattern}', '{name}') && variable({gate}))"


def reduction(operator, terms):
    return f"alt_reduction({operator}, {{" + ", ".join(terms) + "})"


def build(preset):
    tree = ET.parse(BASE)
    signal_set = tree.find(".//signal_set")
    vectors = signal_set.find("signal_vec")
    triggers, data, storage = list(vectors)
    views = list(signal_set.find("presentation"))[:3]
    pressure = [[], []]
    stops = []
    old_inputs = [wire.attrib["name"] for wire in triggers]
    for port in range(2):
        for name, indices, group in probes(port):
            bits = [f"{name}[{i}]" for i in indices] if indices else [name]
            children = []
            for i, bit in enumerate(bits):
                wire = {"name": bit, "tap_mode": "classic", "type": "unknown"}
                attrs = dict(views[0][0].attrib, name=bit, data_index=str(len(data)),
                             storage_index=str(len(storage)))
                ET.SubElement(data, "wire", wire)
                ET.SubElement(storage, "wire", wire)
                if group in ("pressure", "stop") or (group == "count_msb" and i == 9):
                    attrs.update(dni_checkpoint="elaborated", dni_object_type="net",
                                 is_trigger_input="true", trigger_index=str(len(triggers)))
                    ET.SubElement(triggers, "wire", wire)
                    if group == "stop":
                        stops.append(bit)
                    else:
                        pressure[port].append(bit)
                children.append(attrs)
            for view in views:
                leaf = view[0].tag
                parent = view
                if len(children) > 1:
                    sample_bus = next(item for item in view if len(item))
                    parent = ET.SubElement(view, sample_bus.tag, dict(sample_bus.attrib,
                        name=f"{name}[{indices[-1]}..{indices[0]}]"))
                for attrs in reversed(children):
                    ET.SubElement(parent, leaf, attrs.copy())

    enabled = set()
    if preset == "fifo_pressure":
        enabled.update(bit for pair in pressure for bit in pair)
    elif preset == "engine_stop":
        enabled.update(stops)
    elif preset == "engine_enqueue":
        enabled.update(bit for bit in old_inputs if bit.endswith("|enq_ok"))
    else:
        raise ValueError(f"unknown trigger preset {preset}")
    for view in views:
        for node in view.iter():
            if node.get("is_trigger_input") == "true":
                node.set("level-0", "high" if node.get("name") in enabled else "dont_care")

    # All presets have the same comparators and OR/AND tree. Only match patterns,
    # enable bits and the circular-buffer position change at runtime.
    terms = [match(n, n in enabled) for n in old_inputs]
    for pair in pressure:
        terms.append("(" + reduction("alt_and", [match(n, n in enabled) for n in pair]) + ")")
    terms.extend(match(n, n in enabled) for n in stops)
    trigger = signal_set.find("trigger")
    position = "pre" if preset == "engine_enqueue" else "post"
    trigger.attrib.update(name=preset, position=position)
    trigger.find("power_up_trigger").set("position", position)
    level = trigger.find("events/level")
    level.find("expression").text = reduction("alt_or", terms)
    power = [f"(mbpm('X', '{wire.get('name')}') && variable(1))" for wire in triggers]
    level.find("power_up/power_up_expression").text = reduction("alt_true", power)
    changes = trigger.find("storage_qualifier_events/transitional")
    changes.text = "1" * len(storage)
    changes.find("pwr_up_transitional").text = changes.text
    ET.indent(tree, space="  ")
    # Write the trigger expression using the same XML CDATA encoding as Quartus.
    document = minidom.parseString(ET.tostring(tree.getroot()))
    for tag in ("expression", "power_up_expression"):
        for element in document.getElementsByTagName(tag):
            value = element.firstChild.data
            element.replaceChild(document.createCDATASection(value), element.firstChild)
    return document.documentElement.toxml() + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("preset", choices=PRESETS)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.resolve() == BASE or (args.output.resolve() == SESSION and args.preset != "fifo_pressure"):
        parser.error("use a separate file for a runtime capture preset")
    args.output.write_text(build(args.preset))
