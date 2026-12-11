# Documentation Map

This page defines where project facts belong. Use it before adding a new note
so architecture, issue state, run evidence, and procedure do not become
competing sources of truth.

## Start Here

- [`../README.md`](../README.md): stable project overview and primary commands.
- [`../PROJECT.md`](../PROJECT.md): dense WPPP implementation handoff and
  integration reference.
- [`../WORKFLOW.md`](../WORKFLOW.md): required acceptance gates, rerun criteria, and
  evidence policy.
- [`../README_LOCAL_MACHINE.md`](../README_LOCAL_MACHINE.md): ordered clean-checkout setup,
  generated-IP restoration, Slurm handoff/status, notifications, and recovery.
- [`../BUG.md`](../BUG.md): concise issue/status index.
- [`../CHANGE.md`](../CHANGE.md): reverse-chronological completed outcomes.
- [`../wppp_sim/README.md`](../wppp_sim/README.md): test catalog, commands,
  classification rules, and validation snapshots.
- [`../wppp_integration_sim/README.md`](../wppp_integration_sim/README.md):
  AXI integration boundary, fake CXL/MC responsibilities, tests, and planned
  extensions.
- [`../hardware_test_design/common/prefetch/README.md`](../hardware_test_design/common/prefetch/README.md):
  stable WPPP module contracts, assumptions, and active-versus-legacy map.
- [`WPPP_ATC_CSR.md`](WPPP_ATC_CSR.md): software-visible WPPP translation-cache
  controls, status, counters, CDC semantics, and programming sequence.
- The [testing and compilation runbook](../WORKFLOW_LOCAL_SPR5.md) covers the P0 simulation slot, exact-input receipt, independent SPR5 seeds and publishing.
- The [SPR5 compile-run index](spr5_compile_runs.md) lists report paths, the WPPP dashboard and the local time estimator.
- The [480-credit SPR4 result](wppp_shared480_spr4.md) connects the fitted image to the checksum, progress and per-port tests.
- The [response FIFO capture guide](wppp_response_fifo_signaltap.md) covers the
  two-port stream-sum probe and its three trigger presets.
- [`../tools/README.md`](../tools/README.md): deterministic compile and ping
  tooling interfaces.

## Document Ownership

| Document | Authoritative for | Do not use it as |
| --- | --- | --- |
| Root `README.md` | Stable architecture and entry points | A live run log |
| `PROJECT.md` | Engineering handoff and implementation detail | Issue chronology |
| `WORKFLOW.md` | Required steps and acceptance gates | Proof a specific run passed |
| `README_LOCAL_MACHINE.md` | Canonical SPR5 setup, execution, status, and recovery | Shared credentials |
| `BUG.md` | Issue ID, severity, state, and reproducer | A full RTL specification |
| `CHANGE.md` | Completed source/tool/test outcomes | Current open-risk list |
| `wppp_sim/README.md` | Test intent, interface, and maintained status | Production IP equivalence claim |
| `wppp_integration_sim/README.md` | AXI integration topology, endpoint contracts, and integration cases | Full CXL-protocol coverage |
| `wppp_integration_sim/axi_contention/README.md` | Active WPPP/HPPB traffic, FIFO credits, nested AXI regression and historical failures | Board root-cause attribution |
| Prefetch `README.md` | Stable module contracts and integration assumptions | Mutable regression evidence |
| `docs/WPPP_ATC_CSR.md` | WPPP ATC software-visible register contract | Internal RTL microarchitecture |
| `logs/validation/*/validation.json` | Complete simulation gate and input identity | Evidence for changed inputs |
| `logs/spr5_compile_*/job_result.json` | Terminal batch classification and source audit | Proof of notification delivery |
| `logs/*/report_archive.json` | Archived report identity and freshness | A timing result without classification |
| `logs/*/plan.json` | Exact invocation and source state | Final pass/fail result |
| `logs/*/result.json` or `summary.json` | Machine-readable run result | Long-term architecture prose |

When behavior changes, update the module contract, affected test catalog,
`BUG.md`, and `CHANGE.md` in the same change. Add transient command output only
to an ignored run directory.
