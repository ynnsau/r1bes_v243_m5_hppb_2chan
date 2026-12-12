# Change Log

Reverse-chronological outcomes for WPPP source, verification, and workflow
changes. Open issue state belongs in `BUG.md`; detailed test contracts belong
in the relevant simulation README.

## 2026-12-12

### MERCI feature-ID packets on the 2 GiB N+9 ATC

[CSRs 105–107](docs/WPPP_ATC_CSR.md#merci-feature-ids) enable a packet of
sixteen unsigned feature IDs and set the virtual row-zero address, table
bound and fixed row size. Sizes 1 through 16 cache lines use two registered
partial products. The reset format remains eight VA/count records. Both
formats use the original VA-to-PA offset, caches, FIFOs, engines and credits.

The [two added simulation cases](wppp_integration_sim/README.md#explicit-contracts)
cover the decoder and a cold/warm replay with the CSR slave and both engines.

## 2026-12-11

### Build A on the 2 GiB N+9 ATC

The passive WPPP snoop waits for the host bridge to accept both the address
and data before sampling a hint packet. A write held for nine clocks used to
produce two packets. Two separately accepted writes with identical data
still count twice. The one-packet buffer can drop a write while busy.
[CSRs 96–104](docs/WPPP_ATC_CSR.md#build-a-bandwidth-checks) count accepted
packets, busy drops, missing data on an accepted address and physical write
activity on both ports. The output arbiters, credits, FIFO IP and HPPB are
unchanged.

The [integration and directed tests](wppp_integration_sim/README.md) add
held host writes, including cold and warm lookups, and check the ordering
and contents of all eight lanes. The maintained gate now covers 114 cases.

### Shared read credits

The final read arbiters share 480 outstanding reads among the clients of each
physical CXL port. The two ports account independently for accepted reads and
accepted replies. P0 reproduced the prior 512-slot overwrite on `d92856c`.
With the RTL fix, a replay of the same SPR4 readiness pattern delivered all
8,192 lines per port. The [AXI boundary](wppp_integration_sim/axi_contention/README.md)
and [host hint pressure](wppp_integration_sim/README.md) tests are part of the
maintained simulation gate.

SPR5 fit seeds 1, 2 and 3 reached −0.903, −0.872 and −1.091 ns core setup WNS.
Seed 2 was published under the approved shortfall-under-1-ns criterion.
On SPR4 the former failing burst completed, both long stream sums matched
their references and both engines drained. [Fit and board validation](docs/wppp_shared480_spr4.md) ·
[Updated test and compile workflow](WORKFLOW_LOCAL_SPR5.md)

## 2026-12-09

The v3 engine now retires out-of-range remainders, counts matched read errors,
and backpressures R before its response FIFO fills. The NCP writer and final
CXL merge allow either external AW/W handshake order. Regression cases cover
a window change under AR stall, all RRESP codes, partial-write reset, WPPP/HPPB
contention, and 640 distinct cachelines behind two blocked write ports.

The [SPR4 capture guide](docs/wppp_v3_stall_signaltap.md) accompanies an
opt-in 278-bit SignalTap configuration compatible with the original v3 and
repaired engine hierarchy.

## 2026-12-07

### P0 N+8 HPPB and ATC timing experiment

HPPB captures the complete write packet from the FIFO head before issuing AW. A successful AW pops that head and returns one read credit. A stalled W holds its data. With a ready sink and a queued line, the next packet can be captured on the previous W handshake. The AXI credit-boundary test changes AWUSER while AW is stalled and checks both the old and the subsequent transfer.

P0 v3 reads a per-set MLAB replacement pointer and registers the eight victim-way enables on fill acceptance. On the next edge these enables select the RAM byte lanes. Consecutive fills to one set forward the next victim. The bank test also checks independent wrap in alternating sets.

The QSF records P0's Quartus 25.3.1 version stamp so the terminal source audit can compare the complete project against the simulation receipt.

### Eight-cycle ATC warm hit

The 1 GiB cache captures complete bank rows before tag comparison and registers one winner per pair of ways. The translator samples the offset subtraction with the lookup. The timer payload and per-bank replacement pointers use synchronous inferred M20K RAMs. The directed gate checks the N+8 engine transfer, flush at every response boundary, and sustained bank traffic including replacement forwarding and duplicate-tag priority.

## 2026-12-06

### ATC timer read-ahead

The miss timer stores each resolved VPN/PPN with the MSHR release identity and reads the next slot through a registered RAM output. This removes the separate MSHR PPN table and the expiry-cycle payload selection. Flush suppresses a due offer and invalidates the timer. Acceptance remains allocation+440 and cache commit +441 in the production configuration.

SPR5 simulation job 410601 passed all 50 functional cases with one maintained XFAIL. It checked all 1,025 fill payloads and due edges across timer wrap, flush on both read-ahead and expiry, and the one-slot timer. The preceding miss-table-only fit was handed off as job 410602 after simulation job 410600.

### ATC miss-table write timing

On the AXI-fixed six-cycle design, a miss reserves its way immediately and writes the wide payload one edge later through registered one-hot set and way masks. The one-cycle timer forwards the pending payload. Directed simulation covers flush on that write edge and exact data return at the shortest supported service delay.

### HPPB FIFO and shared AXI fixes

HPPB now reserves a FIFO slot for each accepted read until its line is dequeued for writing. The nested muxes hold stalled AR/AW grants and send R/B backpressure from the tagged leaf. In the original contention workload, all 320 HPPB lines and all 240 WPPP pushes completed with their expected data. The single-beat port keeps its existing fixed priority for fresh grants.

SPR5 job 410553 passed the full simulation gate with 49 functional cases, one known range-head XFAIL and 64 workflow-tool tests. All 19 WPPP/HPPB cases passed, including the seven former failures and nine new cases. In separate source copies, job 410552 restored six faults individually and verified that each triggered the corresponding assertion. [Validation receipt](/research/yans3/gitdoc/wppp_hppb_axi_repro/logs/validation/20261207T030515Z_2312568/validation.json) · [Fault checks](/research/yans3/gitdoc/wppp_hppb_axi_repro/logs/axi_fault_injection_410552/checks.json) · [Test catalog](wppp_integration_sim/axi_contention/README.md)

### Concurrent WPPP and HPPB simulation

SPR5 reproduced the migration FIFO overrun, stalled AR/AW payload changes and synthetic response loss on the original debug revision `942641f` (job 410544) and the last pre-ATC revision `b4784c1` (job 410546). An isolated FIFO credit trial (job 410545) completed the five-page migration alongside 240 cacheline pushes. The full simulation gate passed in job 410547, including three new functional controls and seven separately classified defect reproducers. [Results and test catalog](wppp_integration_sim/axi_contention/README.md)

### Six-cycle WPPP hit

The two-bank 1 GiB variant precomputes page-fragment bounds during lookup,
registers the range decision, and hands a warm fragment to a ready engine at
N+6. Cache fills broadcast data and select a way with byte enables. The MSHR
hash and tag comparison run during lookup, with live validity at admission.
Miss allocation to fill acceptance is 440 cycles. The previous two-bank
fit (410528) measured −2.393 ns setup WNS on the 400 MHz core clock.

### Five-cycle geometry comparison

WPPP ATC 1 GiB timing experiment. This variant uses two banks of 16,384
sets and eight ways. Both 1 GiB variants use the same two new response stages.
An outstanding lookup remembers a matching fill across both stages. The
directed regression checks five cycles from an accepted warm lookup to the
engine, flush cancellation, and same-set replacement across VA bit 27.
Compare the two final SPR5 fits at the same 400 MHz constraint.

## 2026-10-15

Issue: make the SPR5 workflow reproducible and recoverable

Source baseline: `2165fd8` (`codex/wppp-atc-ready`), which records the validated
ATC implementation and formerly untracked setup/test files. This branch is
now available in the main workspace; the earlier compile worktree is preserved.

1. Added a complete `sim-validate` receipt tied to before/after source-content
   manifests. Compile submission requires matching successful evidence and
   archives the tested receipt, source manifest, and exact source bytes.
2. Added queued-job reservations and shared OS locking across submission,
   compilation, direct Quartus runs, and IP restoration. Start/end source
   audits reject edits, additions, deletions, or mode changes. Bounded status
   and release commands fail closed when scheduler state is unknown.
3. Archived each run's fresh and stale reports separately with SHA256 hashes.
   Only fresh archived reports can establish a passing flow or measured WNS;
   archival failure is a failed run. Live Quartus logs now flush each line.
4. Added a read-only IP preparation plan and resource/version-checked Slurm
   restoration command. Real restoration in job 239099 passed all 29 IP/QIP
   assignments. Eighty generated metadata changes were archived and restored;
   required synthesis outputs remain local and ignored.
5. Unified the default setup WNS gate at zero across Make, the direct runner,
   and Slurm submission. Compilation still hands back immediately and owns
   its terminal pings; no PFG, publication, or board procedure was added.
6. Rewrote the ordered setup/recovery runbook and reconciled simulator,
   ATC-coverage, validation-gate, and log-directory instructions. Documented
   new-flush acknowledgement before accepting a completed CSR status level.

Setup evidence: `logs/workflow_gap_fill_20261015/`. Full validation receipts
are under `logs/validation/`; they identify the exact tested source contents.
Slurm job 239119 passed the complete gate: 29 functional RTL cases, one
maintained XFAIL, and 64 workflow-tool tests. The source-bound receipt is
`logs/validation/20261015T204141Z_1457499/validation.json`. A separate clean
clone of `fe8cdcd` passed all 64 tool tests, resolved both simulation file
lists entirely from tracked files, and produced the expected missing-IP
restoration plan. No new FPGA compile or board operation was launched.

Issue: validate the fixed-offset CMD-P translation-cache emulator on SPR5

Source baseline: `origin/wppp_atc` at `b92f049`.

1. Reproduced and fixed `WPPP-ATC-TIMER-009`: a timer slot released and reused
   on the same cycle now retains the new allocation, avoiding an orphaned MSHR.
2. Reproduced and fixed `WPPP-ATC-READY-010`: the held translated fragment and
   selected engine now transfer ownership on the same edge. A ready withdrawal
   cannot lose a registered enqueue pulse.
3. Reproduced and fixed `WPPP-ATC-FILL-011`: an accepted-fill VPN remains a
   coalescing candidate through RAM commit, preventing a lookup already in the
   RAM pipeline from allocating a duplicate translation.
4. Aligned production hint words with the draft's `{VA[47:0], count[15:0]}`
   field order and zero-address sentinel. Added explicit old packed-format
   compatibility; retained the separate legacy direct-PA mode. Counts through
   65,535 are supported, with alignment and 48-bit range-overflow rejection.
5. Retained the user-selected fixed-offset mapping model. Modeled translation
   service is now 440 cycles (1.1 us at 400 MHz); non-power-of-two wrap and
   auxiliary flush cover every timer slot. Invalid offset alignment is rejected.
6. Added twelve directed generated-IP tests at full cache geometry. They check
   the three races, page splitting, a 1,025-page maximum hint, MSHR saturation,
   coalescing, replacement, PA/VA/offset rejection, flush, FIFO pressure, hint
   encoding, and coherent statistics CDC. Timer timing was measured at 440
   cycles to insertion acceptance and 441 to RAM commit.
7. Added a SPR5 Slurm entry point and full FPGA Edition simulator selection.
   The module's default Starter Edition cannot acquire a license on SPR5.
   Simulation tops are preoptimized serially before parallel workers start.
   Compilation is limited to the allocated 20 CPUs. Simulation notifications
   are disabled by the Slurm wrapper; the compile batch job owns its pings.
8. Regenerated 26 missing project IP descriptor outputs with Quartus 25.3.
   All 29 IP/QIP assignments passed the collateral check; fresh quick
   elaboration passed in Slurm job 238939. Generated metadata churn was
   archived rather than mixed into the source change.
9. Questa FPGA Edition 2025.3 validation: seven standalone cases, five legacy
   integration cases, four integration stress cases, twelve directed ATC
   cases, and the production cold-miss/fill/hit integration case passed. The
   existing direct-engine range-head reproducer remained `XFAIL`. The initial
   16 workflow-tool unit tests passed. All thirteen ATC cases passed again after
   the RAM-inference correction in Slurm 238969, with source hashes verified.
10. Characterized preexisting downstream response loss separately: with NCP
    writes stalled, a 512-line warm hint issued/received 512 reads but dropped
    256 responses at the full 256-entry FIFO; 256 correct writes completed
    after release. Recorded `WPPP-NCP-OVERFLOW-012` and the best-effort delivery
    limit without changing engine flow control or counting this as a pass.
11. Corrected `WPPP-ATC-RAM-013`: the replacement-pointer arrays now permit
    unspecified RAM collision reads, which the existing same-set insertion
    bypass already hides. An isolated Quartus 25.3 comparison inferred MLABs
    and reduced each bank's synthesis estimate from 38,057 to 2,971 ALMs and
    49,278 to 126 registers. The original full run (Slurm 238957) was stopped
    before fit to avoid implementing the unintended register expansion.
12. Full-project synthesis passed with the corrected RAM inference under
    Slurm 238972: 418,419 of 912,800 estimated ALMs (46%). Fit/timing remain
    pending at handoff. The initial restart (238971) hit a stale reporting
    database; archiving the interrupted database restored the flow without
    source changes. Per the user's updated workflow, compilation is handed
    off with completion job 239046 to archive reports, audit source hashes,
    and send the final status ping. No 400 MHz timing closure is claimed yet.
13. Future compilation uses immediate `sbatch` handoff with job-owned status
    pings, following the reference repo's notification model. Simulation
    remains under Slurm. Pings put the actual result before long Git context
    so mobile truncation cannot hide the status. A handoff Pushover message
    was delivered successfully; no board work was performed. All 25 final
    workflow-tool tests passed, including eight compilation-handoff tests and
    the notification truncation regression.

Evidence (ignored local run artifacts):

The following historical evidence paths belong to the preserved
`/research/yans3/gitdoc/r1bes_v243_m5_hppb_2chan_wppp_atc_dev` worktree.
They are not fresh-run results from the maintained checkout above.

- `wppp_sim/logs/full_20261015T192431Z/summary.json`
- `wppp_sim/logs/repro_20261015T192435Z/summary.json`
- `wppp_integration_sim/logs/full_20261015T192828Z/summary.json`
- `wppp_integration_sim/logs/stress_20261015T192834Z/summary.json`
- `wppp_integration_sim/logs/atc_directed_rr_final_20261015/summary.json`
- `wppp_integration_sim/logs/atc_integration_rr_final_20261015/summary.json`
- `wppp_integration_sim/logs/atc_{timer,ready,fill}_baseline_20261015/`
- `wppp_integration_sim/logs/atc_long_ncp_baseline_20261015/`
- `logs/ip_regen_20261015/` and `logs/quartus_quick_atc_20261015/result.json`
- `logs/rr_inference_20261015/`
- `logs/quartus_full_atc_20261015_sources/audit.json` (stopped baseline)
- `logs/quartus_full_atc_rr_final_fresh_20261015_sources/handoff.json`
- `logs/validation_20261015/summary.json` (aggregate; completion job updates result)
- `logs/validation_20261015/final_handoff_tools.log` (25 workflow-tool tests)

The emulator has one fixed-offset address space and a 4 KiB hint page. PASID,
ATS, arbitrary page mappings, downstream drain, CXL-protocol validation, and
on-board testing are outside this implementation/validation scope.

## 2026-08-20

Issue: replace inferred WPPP ATC storage with generated IP

1. Replaced each cache bank's eight inferred 64-bit way memories with one
   generated 512-bit by 16,384-entry dual-port RAM. Byte enables update one
   way on insertion or all ways during the row-swept flush.
2. Aligned lookup tag and valid through two edges to match the RAM's registered
   read address and output. Mixed-port writes retain `OLD_DATA` behavior.
3. Replaced the handmade 81-bit decoded-hint queue with the generated 32-entry
   registered show-ahead FIFO and its synchronous clear. A full FIFO drops a
   simultaneous incoming hint even when a pop occurs, as permitted by the
   design contract, and the existing drop counter records it.
4. Derived exact 0-through-32 flush occupancy from `{full, usedw[4:0]}` without
   adding a second software-visible counter.
5. Added a production-format fake-CXL/fake-MC ATC integration top and directed
   cold-miss, 128-cycle fill, repeated-hit, device-read, and CPU-write case.
   Simulation compiles the generated wrappers/cores and loads their Quartus
   26.1 `altera_mf_ver` and `altera_lnsim_ver` primitive libraries.

## 2026-08-19

Issue: first WPPP translation-cache implementation

1. Replaced the production WPPP connection to the HPPB residency bitmap with a
   dedicated translation stage. HPPB remains an independent AXI client and no
   longer supplies WPPP admission state.
2. Added the 64-bit `{reserved[5:0], count[15:0], VA[47:6]}` decoder. Count zero
   is the unused-slot marker, software is limited to 128 cachelines, and the
   selector continues to advance through all eight physical slots.
3. Added an inferred-RAM translation cache with four banks, 16K sets per bank,
   eight ways, 40-bit PPNs, per-set round-robin replacement, and a row-swept
   POR/CSR flush that preserves block-RAM inference.
4. Added 4 KiB page splitting, fixed `PA = VA - offset` translation, full-width
   post-translation PA range checking, and engine-ready holding. Cache fills
   remain independent of PA push eligibility.
5. Added a 32-set/eight-way coalescing MSHR and a 128-cycle timing wheel. Every
   miss is counted and dropped, matching misses share one service/insertion,
   and MSHR-set and timer-capacity failures have separate counters.
6. Added CSR 66–95 controls/status/statistics. Twenty-six 64-bit statistics are
   transferred coherently from 400 MHz to 125 MHz every 64 fast cycles; cache
   flush never clears counters.
7. Extended the existing WPPP engine hint FIFO from `{14,50}` to `{16,52}` and
   exposed FIFO admission, drop, full-cycle, and full-episode information.
8. Kept the existing integration tests honest by selecting explicit legacy
   decoder/direct-stage parameters in their wrapper. They continue to cover
   the prior fake-CXL/fake-MC direct-PA path and do not claim cache coverage.
9. Questa 2025.3 compiled the final 13-source standalone and 19-source
   integration file lists with zero errors, and the default new-mode
   translation stage elaborated with zero errors.
10. Re-ran all maintained legacy/direct-path cases after integration: seven
    standalone cases, five fake-CXL/fake-MC functional cases, and four
    integration stress cases passed. The range-head known-defect reproducer
    retained its expected `XFAIL` classification. Evidence is under
    `wppp_sim/logs/full_20260819T180931Z`,
    `wppp_integration_sim/logs/full_20260819T180941Z`,
    `wppp_integration_sim/logs/stress_20260819T180951Z`, and
    `wppp_sim/logs/repro_20260819T181004Z`.
    Functional cache-mode directed tests and Quartus compilation remain for
    the next verification handoff.
11. Review closed a same-set fill/lookup hazard by holding a lookup while an
    insertion is entering or occupying the cache-bank write pipeline, avoiding
    a stale miss and redundant translation allocation. CSR 67 now also reads
    as zero after its write-trigger event instead of retaining the written bit.
    Both simulation trees recompiled and their smoke tiers passed afterward.

## 2026-08-18

Issue: AXI-level fake CXL IP / fake MC WPPP integration simulation

1. Added `wppp_integration_sim` as a separate suite, preserving every existing
   standalone expected-pass case and known-defect reproducer.
2. Extracted the existing AFU hint-page observer into the reusable production
   `wppp_hint_snoop` module, retained its behavior in `afu_top`, and added the
   new source to the Quartus project file list.
3. Wrapped the production hint snoop, HPPB page-table filter, both v2 WPPP
   engines, and both final AXI arbiters at the AXI boundary. Full CXL protocol,
   CSR, and active-HPPB behavior remain intentionally outside the wrapper.
4. Added an AXI-level fake CXL IP that routes WPPP device-biased reads to a
   shared fake device MC and terminates NCP writes in two host/CPU-side sinks.
   Ordinary host memory traffic passes through the same wrapper and fake MC.
5. Tied HPPB table updates and request ports inactive, reset its previously
   uninitialized `hppb_tbl_update_reg`, and added continuous failure checks for
   any HPPB AXI activity during WPPP tests.
6. Documented the project contract that hint AW and W are presented and
   accepted synchronously; the integration host driver enforces paired traffic
   and checks that its ready signals do not diverge.
7. Added smoke, focused, and full parallel integration profiles with the same
   JSON evidence, compressed logs, verbose failure rerun, and aggregate user
   pings as the standalone workflow.
8. Validated all five integration cases with Questa FSE 2025.3: host
   pass-through, a four-line hint, an eight-hint/two-engine 16-line batch,
   concurrent host and WPPP traffic, and inactive-HPPB isolation all passed.
9. Kept `WPPP-AR-DEQUEUE-001` open and its standalone XFAIL intact. The
   integration batch uses two-line entries so an expected-pass workflow does
   not conceal or redefine the known one-line/final-AR defect.
10. Added integration cases for DB-read backpressure, independently stalled NCP
    AW/W with BVALID held low through the transfer, reverse-order DB responses
    on both engines, and sparse multi-line hint sequencing. All changes are
    confined to the testbench, workflow, and documentation; production RTL is
    unchanged.
11. Ran the DB-backpressure case first and stopped on its deterministic failure,
    as requested. Three reads handshook; the fourth request (`id=3`,
    `addr=0x00000061800800c0`) was visible before the stall and disappeared one
    clock later while ARREADY remained low. The integration repro classified
    this as `XFAIL`; the other three new cases remain unexecuted in this run.
12. Added a page-filter contract describing bitmap geometry, synchronous lookup
    latency, update-time hint suppression, address-alias and cross-page
    assumptions, and the unverified upper-half shift expression.
13. Completed the remaining integration stress cases: NCP backpressure,
    reverse-order DB responses, and sparse multi-line hint sequencing all
    passed with zero checker errors.
14. Fixed `WPPP-AR-DEQUEUE-001` in production `wppp_hb_req`. FIFO heads now
    transfer into a stable active-hint context, final retirement is tied to the
    AR handshake, and a pending-AR hold preserves VALID/ID/address when READY
    is low even if prefetch enable subsequently drops.
15. Promoted the standalone one-line/final-AR and full-integration DB
    backpressure checks from expected-fail characterization to maintained
    expected-pass regressions. No new BRAM or FIFO IP was required.
16. Verified the fix with Questa FSE 2025.3: all seven standalone full-tier
    cases, all five integration full-tier cases, and all four integration
    stress cases passed. The separate range-head reproducer remained `XFAIL`,
    and all 16 workflow-tool unit tests passed.

Issue: WPPP workflow migration and baseline characterization

Source baseline: `5616643` (`mig_merged_26`)

Implementation commit: recorded by the enclosing commit

1. Documented the active two-engine WPPP hint/read/LUT/NCP path, its
   integration with AFU hint snooping and HPPB page-table filtering, and the
   distinction between active v2 modules and retained legacy implementations.
2. Added a standalone Questa harness using production WPPP RTL plus bounded
   behavioral models for the two generated FIFOs and ID/address RAM.
3. Added smoke, focused, and full expected-pass profiles with JSON plans,
   per-test results, aggregate summaries, passing-log compression, duration
   history, and one verbose failure rerun.
4. Added six maintained expected-pass tests covering the basic copy path,
   out-of-order responses, read/write backpressure, queued hints, LUT flush,
   and 10-bit ID wrap.
5. Added separately classified expected-fail reproducers for
   `WPPP-AR-DEQUEUE-001` and `WPPP-RANGE-HOL-002`.
6. Added a local single-project Quartus runner. Quick elaboration requires a
   fresh synthesis report; full compilation requires fresh flow/STA reports
   and enforces `coreclkout_hip` setup WNS of at least `-0.900 ns` by default.
7. Added best-effort aggregate workflow pings through Pushover, SMTP, or local
   sendmail, plus a status-preserving command wrapper. No credential was added
   to the repository.
8. Migrated the reference repository's documentation ownership style into a
   stable overview, engineering handoff, procedural workflow, local runbook,
   issue index, change log, simulation catalog, and module contract.
9. Added a read-only Quartus IP collateral checker and generation planner. It
   resolves all QSF IP/QSYS/QIP assignments, follows generated QIP file
   references, and prevents quick/full Make targets from starting with known
   missing collateral.
10. Local Questa 2025.3 validation passed all six expected-pass tests; both
   known-defect cases classified `XFAIL`. Workflow unit tests also passed.
11. A real Quartus 25.3 quick elaboration was attempted and correctly
   classified `compile_fail` (exit 3): seven generated QIPs, 36 QIP-referenced
   synthesis/constraint files, and AFU-banking include/package context are
   absent from the current project state. No tracked file changed during the
   attempt. Full compile was not run, and this entry does not claim Quartus
   elaboration or timing success.
