BUILD_DIR ?= build
SIM_DIR := sim
TOP_LEVEL ?= wppp_integration_tb
QUESTA ?= ../tools/questa.sh
SIM_COMPILE ?= 1
SIM_PLUSARGS ?=
SIM_RUN_NAME ?= manual
SIM_LOG_DIR ?= logs/manual
SIM_WLF ?= 0
JOBS ?= 4
WORKFLOW_NOTIFY ?= 1
WORKFLOW_NOTIFY_CMD ?= ../tools/send_workflow_ping.py
REGRESSION_RUNNER ?= python3 ../wppp_sim/tools/run_regression.py
RUN_STAMP ?= $(shell date -u +%Y%m%dT%H%M%SZ)
RUN_STAMP := $(RUN_STAMP)
SMOKE_LOG_DIR ?= logs/smoke_$(RUN_STAMP)
FOCUSED_LOG_DIR ?= logs/focused_$(RUN_STAMP)
FULL_LOG_DIR ?= logs/full_$(RUN_STAMP)
STRESS_LOG_DIR ?= logs/stress_$(RUN_STAMP)
ATC_LOG_DIR ?= logs/atc_$(RUN_STAMP)
ATC_DIRECTED_LOG_DIR ?= logs/atc_directed_$(RUN_STAMP)
SIM_DURATION_HISTORY ?= logs/.duration_history.json
SIM_COMPRESS_PASS_LOGS ?= 1
SIM_RERUN_FAILURES ?= 1
SIM_FAILURE_WLF ?= 0

SMOKE_TESTS := \
	RUN_INT_HOST_RW \
	RUN_INT_SINGLE_HINT

FOCUSED_TESTS := \
	$(SMOKE_TESTS) \
	RUN_INT_HINT_BATCH \
	RUN_INT_HOST_AND_HINT

FULL_TESTS := \
	$(FOCUSED_TESTS) \
	RUN_INT_HPPB_INACTIVE

STRESS_TESTS := \
	RUN_INT_DB_BACKPRESSURE \
	RUN_INT_NCP_BACKPRESSURE \
	RUN_INT_OUT_OF_ORDER \
	RUN_INT_HINT_SEQUENCE

ATC_TESTS := \
	RUN_INT_CSR64 RUN_INT_ATC_FEATURE_IDS RUN_INT_ATC_VECTOR_STREAM RUN_INT_ATC_COLD_HIT RUN_INT_ATC_HELD_HINT RUN_INT_ATC_ENGINE_STALL RUN_INT_ENGINE_FIFO_RESET RUN_INT_ATC_CREDIT_PRESSURE

ATC_DIRECTED_TESTS := \
	RUN_ATC_CAPACITY RUN_ATC_VECTOR_SPLITS RUN_ATC_BANK_STREAM \
	RUN_ATC_MIN_LATENCY \
	RUN_ATC_HIT_LATENCY \
	RUN_ATC_TIMER_REUSE \
	RUN_ATC_READY_RACE \
	RUN_ATC_FILL_PHASES \
	RUN_ATC_PAGES \
	RUN_ATC_MSHR \
	RUN_ATC_REPLACEMENT \
	RUN_ATC_RANGE \
	RUN_ATC_FLUSH \
	RUN_ATC_PRESSURE \
	RUN_ATC_STATS_CDC \
	RUN_ATC_HINT_ABI RUN_ATC_HINT_ACCEPT RUN_ATC_FEATURE_IDS \
	RUN_ATC_MAX_HINT

SIM_COMPILE_DO = $(if $(filter 1,$(SIM_COMPILE)),source $(SIM_DIR)/compile.tcl;,)

.PHONY: all compile sim sim-fast sim-atc sim-atc-directed sim-smoke sim-focused sim-full sim-stress list-sim-tiers clean help

all: sim-smoke

compile:
	$(QUESTA) -c -do "set SIM_ROOT [pwd]; source $(SIM_DIR)/compile.tcl; quit -f"

sim:
	@mkdir -p $(SIM_LOG_DIR)
	$(QUESTA) -c -do "set SIM_ROOT [pwd]; $(SIM_COMPILE_DO) set TOP_LEVEL $(TOP_LEVEL); set VSIM_PLUSARGS {$(SIM_PLUSARGS)}; set SIM_RUN_NAME {$(SIM_RUN_NAME)}; set SIM_LOG_DIR {$(SIM_LOG_DIR)}; set SIM_WLF $(SIM_WLF); do $(SIM_DIR)/sim.tcl; quit -f"

sim-fast: SIM_COMPILE=0
sim-fast: sim

sim-atc: compile
	@$(REGRESSION_RUNNER) \
		--suite-name wppp-atc-integration \
		--profile focused \
		--jobs $(JOBS) \
		--log-dir $(ATC_LOG_DIR) \
		--history-file $(SIM_DURATION_HISTORY) \
		--make-command "make TOP_LEVEL=wppp_atc_integration_tb" \
		--compress-pass-logs $(SIM_COMPRESS_PASS_LOGS) \
		--rerun-failures $(SIM_RERUN_FAILURES) \
		--failure-wlf $(SIM_FAILURE_WLF) \
		--notify $(WORKFLOW_NOTIFY) \
		--notify-tool $(WORKFLOW_NOTIFY_CMD) \
		$(ATC_TESTS)

sim-atc-directed: compile
	@$(REGRESSION_RUNNER) \
		--suite-name wppp-atc-directed \
		--profile full \
		--jobs $(JOBS) \
		--log-dir $(ATC_DIRECTED_LOG_DIR) \
		--history-file $(SIM_DURATION_HISTORY) \
		--make-command "make TOP_LEVEL=wppp_atc_directed_tb" \
		--compress-pass-logs $(SIM_COMPRESS_PASS_LOGS) \
		--rerun-failures $(SIM_RERUN_FAILURES) \
		--failure-wlf $(SIM_FAILURE_WLF) \
		--notify $(WORKFLOW_NOTIFY) \
		--notify-tool $(WORKFLOW_NOTIFY_CMD) \
		$(ATC_DIRECTED_TESTS)

sim-smoke: compile
	@$(REGRESSION_RUNNER) \
		--suite-name wppp-integration \
		--profile smoke \
		--jobs $(JOBS) \
		--log-dir $(SMOKE_LOG_DIR) \
		--history-file $(SIM_DURATION_HISTORY) \
		--compress-pass-logs $(SIM_COMPRESS_PASS_LOGS) \
		--rerun-failures $(SIM_RERUN_FAILURES) \
		--failure-wlf $(SIM_FAILURE_WLF) \
		--notify $(WORKFLOW_NOTIFY) \
		--notify-tool $(WORKFLOW_NOTIFY_CMD) \
		$(SMOKE_TESTS)

sim-focused: compile
	@$(REGRESSION_RUNNER) \
		--suite-name wppp-integration \
		--profile focused \
		--jobs $(JOBS) \
		--log-dir $(FOCUSED_LOG_DIR) \
		--history-file $(SIM_DURATION_HISTORY) \
		--compress-pass-logs $(SIM_COMPRESS_PASS_LOGS) \
		--rerun-failures $(SIM_RERUN_FAILURES) \
		--failure-wlf $(SIM_FAILURE_WLF) \
		--notify $(WORKFLOW_NOTIFY) \
		--notify-tool $(WORKFLOW_NOTIFY_CMD) \
		$(FOCUSED_TESTS)

sim-full: compile
	@$(REGRESSION_RUNNER) \
		--suite-name wppp-integration \
		--profile full \
		--jobs $(JOBS) \
		--log-dir $(FULL_LOG_DIR) \
		--history-file $(SIM_DURATION_HISTORY) \
		--compress-pass-logs $(SIM_COMPRESS_PASS_LOGS) \
		--rerun-failures $(SIM_RERUN_FAILURES) \
		--failure-wlf $(SIM_FAILURE_WLF) \
		--notify $(WORKFLOW_NOTIFY) \
		--notify-tool $(WORKFLOW_NOTIFY_CMD) \
		$(FULL_TESTS)

sim-stress: compile
	@$(REGRESSION_RUNNER) \
		--suite-name wppp-integration \
		--profile full \
		--jobs $(JOBS) \
		--log-dir $(STRESS_LOG_DIR) \
		--history-file $(SIM_DURATION_HISTORY) \
		--compress-pass-logs $(SIM_COMPRESS_PASS_LOGS) \
		--rerun-failures $(SIM_RERUN_FAILURES) \
		--failure-wlf $(SIM_FAILURE_WLF) \
		--notify $(WORKFLOW_NOTIFY) \
		--notify-tool $(WORKFLOW_NOTIFY_CMD) \
		$(STRESS_TESTS)

list-sim-tiers:
	@echo "sim-atc     : production-format cold miss, delayed fill, and BRAM hit"
	@echo "sim-atc-directed : translation, pressure, replacement, flush, ABI and CDC"
	@echo "sim-smoke   : host pass-through and one end-to-end hint"
	@echo "sim-focused : smoke plus eight-hint dual-engine and concurrent host traffic"
	@echo "sim-full    : focused plus explicit inactive-HPPB isolation check"
	@echo "sim-stress  : DB/NCP backpressure, out-of-order responses, and hint sequencing"

clean:
	rm -rf $(BUILD_DIR) modelsim.ini transcript

help: list-sim-tiers
	@echo ""
	@echo "Single test: make sim SIM_PLUSARGS=+RUN_INT_SINGLE_HINT"
	@echo "Disable pings: append WORKFLOW_NOTIFY=0"
