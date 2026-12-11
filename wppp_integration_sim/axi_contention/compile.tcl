set root [file normalize $env(MUX_RTL_ROOT)]
if {[catch {exec git -C $root rev-parse --short HEAD} rev]} {set rev "unversioned"}
puts "WPPP/HPPB RTL root $root ($rev)"
set common [file join $env(MUX_RTL_ROOT) hardware_test_design common]
set fifo [file join $common ip fifo fifo_hppb]
file mkdir build
if {[file exists build/work]} {vdel -lib build/work -all}
vlib build/work
vmap work build/work
set sources [list [file join $common include types.sv]]
# Current WPPP simulations share the existing FIFO/LUT timing models. Early
# revisions used different depths, so use their generated simulation HDL.
if {[file exists [file join $env(MUX_RTL_ROOT) wppp_sim rtl behavioral_ip.sv]]} {
    lappend sources [file join $env(MUX_RTL_ROOT) wppp_sim rtl behavioral_ip.sv]
} else {
    foreach ip [list [file join $common ip fifo fifo_32w_73d] \
                     [file join $common ip fifo fifo_128w_588d] \
                     [file join $env(MUX_RTL_ROOT) hardware_test_design ip bram w4096_d64]] {
        lappend sources {*}[glob [file join $ip * sim *.v]] [file join $ip sim [file tail $ip].v]
    }
}
foreach name {wppp_lut wppp_hb_req wppp_hb_resp wppp_filter_check wppp_ncp wpprefetch_rw_pipe_v2} {
    lappend sources [file join $common prefetch ${name}.sv]
}
lappend sources [file join $common axi_arbiter axi_arbiter.sv] \
    [file join $common hot_page_push hot_page_push.sv] \
    {*}[glob [file join $fifo fifo_* synth fifo_hppb_fifo_*.v]] \
    [file join $fifo synth fifo_hppb.v] mux_tree.sv mux_engines_tb.sv mux_response_tb.sv
set tops {mux_engines_tb mux_response_tb}
if {[file exists [file join $root wppp_integration_sim axi_contention mux_cxl_write_tb.sv]]} {
    lappend sources mux_cxl_write_tb.sv
    lappend tops mux_cxl_write_tb
}
if {[file exists [file join $root wppp_integration_sim axi_contention mux_cxl_read_tb.sv]]} {
    lappend sources mux_cxl_read_tb.sv
    lappend tops mux_cxl_read_tb
}
vlog -sv -work work {*}$sources
foreach top $tops {
    vopt -noincr -L altera_mf_ver -L altera_lnsim_ver work.$top -o ${top}_batch_opt
}
