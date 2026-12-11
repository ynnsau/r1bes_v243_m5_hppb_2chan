import re
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import make_response_probe as probe


class ResponseProbeTests(unittest.TestCase):
    def test_session_matches_generator_and_every_tap_is_indexed(self):
        self.assertEqual(probe.SESSION.read_text(), probe.build("fifo_pressure"))
        session = ET.parse(probe.SESSION)
        vectors = session.find(".//signal_vec")
        triggers, data, storage = [[w.get("name") for w in vector] for vector in vectors]
        self.assertEqual((len(set(data)), len(set(triggers))), (434, 18))
        self.assertEqual(data, storage)
        for view in list(session.find(".//presentation"))[:3]:
            leaves = [n for n in view.iter() if "data_index" in n.attrib]
            self.assertEqual(len(leaves), len(data))
            for node in leaves:
                name = node.get("name")
                self.assertEqual(data[int(node.get("data_index"))], name)
                self.assertEqual(storage[int(node.get("storage_index"))], name)
                if name in triggers:
                    self.assertEqual(triggers[int(node.get("trigger_index"))], name)
        self.assertEqual(session.find(".//transitional").text.strip(), "1" * len(data))

    def test_runtime_presets_keep_one_hardware_equation(self):
        equations = []
        for preset in probe.PRESETS:
            tree = ET.fromstring(probe.build(preset))
            expr = tree.find(".//events/level/expression").text
            triggers = {w.get("name") for w in tree.find(".//trigger_input_vec")}
            pairs = re.findall(r"mbpm\('([1X])', '([^']+)'\) && variable\(([01])\)", expr)
            self.assertEqual(len(pairs), len(triggers))
            self.assertEqual({n for _, n, _ in pairs}, triggers)
            self.assertTrue(all((pattern == "1") == (gate == "1") for pattern, _, gate in pairs))
            enabled = {name for _, name, gate in pairs if gate == "1"}
            if preset == "fifo_pressure":
                for p in range(2):
                    shim = probe.FABRIC + f"u_axi2cci_shim{p}|"
                    write = shim + "axi_r_din_rvalid_clkd"
                    msb = shim + "axi_rd_rsp_fifo|fifo_count[9]"
                    expected = f"alt_reduction(alt_and, {{{probe.match(write, True)}, {probe.match(msb, True)}}})"
                    self.assertIn(expected, expr)
                    self.assertTrue({write, msb} <= enabled)
                self.assertEqual(len(enabled), 4)
            elif preset == "engine_stop":
                self.assertEqual(len(enabled), 4)
                self.assertTrue(all(n.endswith(("debug_busy_id_cycles[7]", "debug_unmapped_r")) for n in enabled))
            else:
                self.assertEqual(len(enabled), 2)
                self.assertTrue(all(n.endswith("|enq_ok") for n in enabled))
            equations.append(re.sub(r"'[1X]'|variable\([01]\)", "_", expr))
        self.assertEqual(len(set(equations)), 1)
