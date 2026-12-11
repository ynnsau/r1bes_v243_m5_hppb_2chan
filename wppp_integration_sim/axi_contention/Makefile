QUESTA ?= ../../tools/questa.sh
JOBS ?= 4
MUX_RTL_ROOT ?= $(abspath ../..)
export MUX_RTL_ROOT
RUN_STAMP := $(shell date -u +%Y%m%dT%H%M%SZ)
AXI_CONTROL_LOG_DIR ?= logs/controls_$(RUN_STAMP)
AXI_REPRO_LOG_DIR ?= logs/repro_$(RUN_STAMP)
WORKFLOW_NOTIFY ?= 0
SIM_LOG_DIR ?= logs/manual
SIM_RUN_NAME ?= manual
SIM_WLF ?= 0
MUX_TOP = $(if $(filter +RUN_MUX_RESPONSE_% +RUN_MUX_REQUEST_%,$(SIM_PLUSARGS)),mux_response_tb,mux_engines_tb)
ifneq ($(filter +RUN_MUX_CXL_READ_CREDITS,$(SIM_PLUSARGS)),)
TOP = mux_cxl_read_tb
else ifneq ($(filter +RUN_MUX_CXL_WRITE_PAIR,$(SIM_PLUSARGS)),)
TOP = mux_cxl_write_tb
else
TOP = $(MUX_TOP)
endif
RUNNERS = ../../wppp_sim/tools
COMMON = --jobs $(JOBS) --notify $(WORKFLOW_NOTIFY) --notify-tool ../../tools/send_workflow_ping.py
CONTROLS = RUN_MUX_ENGINES RUN_MUX_READY_HPPB_ONLY RUN_MUX_RESPONSE_ROUTING \
    RUN_MUX_CREDIT_BOUNDARY RUN_MUX_FIFO_RESET RUN_MUX_REPEAT_BATCH RUN_MUX_RANDOM_1 RUN_MUX_RANDOM_2 RUN_MUX_RANDOM_3 \
    RUN_MUX_REQUEST_NESTED RUN_MUX_REQUEST_RESET RUN_MUX_RESPONSE_SPLIT RUN_MUX_CXL_WRITE_PAIR RUN_MUX_CXL_READ_CREDITS
REPRO = RUN_MUX_READY_BOTH RUN_MUX_AR_STALL RUN_MUX_AW_STALL RUN_MUX_FIFO_CREDIT RUN_MUX_FIFO_CREDIT_ALONE RUN_MUX_RESPONSE_R_STALL RUN_MUX_RESPONSE_B_STALL

.PHONY: sim-axi-contention sim-axi-controls sim-axi-repro compile sim
sim-axi-contention: sim-axi-controls sim-axi-repro

compile:
	$(QUESTA) -c -do "onerror {quit -code 2 -f}; do compile.tcl; quit -f"

sim-axi-controls: compile
	python3 $(RUNNERS)/run_regression.py $(COMMON) --suite-name wppp-hppb-axi --profile focused --log-dir $(AXI_CONTROL_LOG_DIR) $(CONTROLS)

sim-axi-repro: compile
	python3 $(RUNNERS)/run_regression.py $(COMMON) --suite-name wppp-hppb-axi-regressions --profile focused --log-dir $(AXI_REPRO_LOG_DIR) $(REPRO)

sim:
	@mkdir -p $(SIM_LOG_DIR)
	$(QUESTA) -c -do "set TOP_LEVEL $(TOP); set VSIM_PLUSARGS {$(SIM_PLUSARGS)}; set SIM_RUN_NAME {$(SIM_RUN_NAME)}; set SIM_LOG_DIR {$(SIM_LOG_DIR)}; set SIM_WLF $(SIM_WLF); do ../sim/sim.tcl; quit -f"
