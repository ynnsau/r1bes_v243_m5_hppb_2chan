from contextlib import nullcontext, redirect_stdout
from dataclasses import replace
import io
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import prepare_ip
from check_quartus_ip import Inspection


class PrepareIPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'tools').mkdir()
        self.before = Inspection(1, 'incomplete', str(self.root / 'hardware_test_design/cxltyp2_ed.qsf'),
                                 1, 1, 1, [], ['ip/fifo/fifo.qip'], [], ['ip/fifo.ip'])
        self.ready = replace(self.before, status='ready', missing_qips=[], generation_inputs=[])

    def invoke(self, argv, inspections, run_result=None):
        with patch.object(prepare_ip, '__file__', str(self.root / 'tools/prepare_ip.py')), \
             patch.object(prepare_ip, 'inspect', side_effect=inspections), \
             patch.object(prepare_ip, 'check_environment', return_value='Version 25.3'), \
             patch.dict(os.environ, {'SLURM_JOB_ID': '123'}), \
             patch.dict(sys.modules, {'workflow_guard': types.SimpleNamespace(quartus_lock=lambda _: nullcontext())}), \
             patch.object(prepare_ip.subprocess, 'run', return_value=run_result) as run, \
             redirect_stdout(io.StringIO()):
            rc = prepare_ip.main(argv)
            return rc, run

    def test_plan_is_read_only(self):
        rc, run = self.invoke(['--plan'], [self.before])
        self.assertEqual(rc, 0)
        run.assert_not_called()
        self.assertFalse((self.root / 'logs').exists())

    def test_nonzero_generator_never_passes_even_if_inventory_ready(self):
        rc, run = self.invoke(['--generate'], [self.before, self.before, self.ready],
                              types.SimpleNamespace(returncode=1))
        self.assertEqual(rc, 1)
        self.assertEqual(run.call_args.kwargs['cwd'], self.root / 'hardware_test_design')

    def test_incomplete_inventory_never_passes_even_if_generator_returns_zero(self):
        rc, _ = self.invoke(['--generate'], [self.before, self.before, self.before],
                            types.SimpleNamespace(returncode=0))
        self.assertEqual(rc, 1)

    def test_ready_inventory_is_idempotent(self):
        rc, run = self.invoke(['--generate'], [self.ready, self.ready, self.ready])
        self.assertEqual(rc, 0)
        run.assert_not_called()

    def test_generation_rejects_non_slurm_environment(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, 'Slurm allocation'):
                prepare_ip.check_environment()

    def test_generation_rejects_wrong_quartus_version(self):
        with patch.dict(os.environ, {'SLURM_JOB_ID': '123', 'SLURM_CPUS_PER_TASK': '4',
                                     'SLURM_MEM_PER_NODE': '16384'}, clear=True), \
             patch.object(prepare_ip.socket, 'gethostname', return_value='janux-spr5'), \
             patch.object(prepare_ip.shutil, 'which', return_value='/fake/tool'), \
             patch.object(prepare_ip.subprocess, 'check_output', return_value='Quartus Version 26.1'):
            with self.assertRaisesRegex(RuntimeError, '25.3'):
                prepare_ip.check_environment()

    def test_generation_rejects_insufficient_allocation(self):
        for cpus, memory in [('3', '16384'), ('4', '8192')]:
            with self.subTest(cpus=cpus, memory=memory), \
                 patch.dict(os.environ, {'SLURM_JOB_ID': '123', 'SLURM_CPUS_PER_TASK': cpus,
                                         'SLURM_MEM_PER_NODE': memory}, clear=True), \
                 patch.object(prepare_ip.socket, 'gethostname', return_value='janux-spr5'):
                with self.assertRaisesRegex(RuntimeError, '4 CPUs and 16 GiB'):
                    prepare_ip.check_environment()

    def test_generation_rejects_mixed_tool_installations(self):
        with patch.dict(os.environ, {'SLURM_JOB_ID': '123', 'SLURM_CPUS_PER_TASK': '4',
                                     'SLURM_MEM_PER_NODE': '16384'}, clear=True), \
             patch.object(prepare_ip.socket, 'gethostname', return_value='janux-spr5'), \
             patch.object(prepare_ip.shutil, 'which', side_effect=[
                 '/software/25.3/quartus/bin/quartus_sh', '/software/26.1/qsys/bin/qsys-generate']), \
             patch.object(prepare_ip.subprocess, 'check_output', return_value='Quartus Version 25.3'):
            with self.assertRaisesRegex(RuntimeError, 'same installation'):
                prepare_ip.check_environment()


if __name__ == '__main__':
    unittest.main()
