if {![info exists SIM_ROOT]} { set SIM_ROOT [pwd] }
set sim_root [file normalize $SIM_ROOT]
cd $sim_root

file mkdir build
if {[file exists build/work]} {
    vdel -lib build/work -all
}
vlib build/work
vmap work build/work

set sources {}
foreach list_file {rtl/rtl.f tb/tb.f} {
    set handle [open $list_file r]
    while {[gets $handle line] >= 0} {
        set line [string trim $line]
        if {$line ne "" && ![string match "//*" $line]} {
            lappend sources $line
        }
    }
    close $handle
}

puts "Compiling [llength $sources] WPPP integration simulation sources"
if {[catch {vlog -sv -work work +incdir+rtl +incdir+tb {*}$sources} message]} {
    puts stderr $message
    quit -code 2 -f
}

# Avoid concurrent automatic vopt writes to the shared work library.
set simulation_tops {wppp_integration_tb wppp_atc_integration_tb wppp_atc_credit_integration_tb wppp_engine_fifo_reset_tb}
if {[file exists tb/wppp_atc_directed_tb.sv]} {
    lappend simulation_tops wppp_atc_directed_tb wppp_atc_min_latency_tb wppp_atc_bank_stream_tb
}
foreach top $simulation_tops {
    if {[catch {
        vopt -noincr -L altera_mf_ver -L altera_lnsim_ver \
            work.$top -o ${top}_batch_opt
    } message]} {
        puts stderr $message
        quit -code 2 -f
    }
}
