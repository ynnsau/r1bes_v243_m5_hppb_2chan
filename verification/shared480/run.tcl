onerror {quit -code 2 -f}
set here $env(WPPP_EDGE_TB)
set simroot [file normalize [file join $here .. .. wppp_integration_sim]]
set fh [open [file join $simroot rtl rtl.f] r]
set sources {}
while {[gets $fh rel] >= 0} {
    if {[string match "../*" $rel]} {
        set path [file normalize [file join $simroot $rel]]
        if {[info exists env(WPPP_TEST_WRITE_DEPTH)]} {
            set version [file join $here size_variants writer_$env(WPPP_TEST_WRITE_DEPTH) [file tail $path]]
            if {[file exists $version]} {set path $version}
        }
        lappend sources $path
    }
}
close $fh
set fh [open cases.tcllist r]
set cases {}
set tops {}
while {[gets $fh line] >= 0} {
    lassign $line name top
    lappend cases $line
    if {$top ni $tops} {lappend tops $top}
}
close $fh
vlib work
vmap work work
foreach f {fitted_fifo_0.sv fitted_fifo_1.sv} {lappend sources [file join $env(WPPP_FITTED_MODELS) $f]}
lappend sources [file join $here port_fifo.sv]
set options {}
if {"shared_tb" in $tops || "translated_shared_tb" in $tops} {
    lappend sources [file join $here shared_tb.sv]
    set common [file normalize [file join $simroot .. hardware_test_design common]]
    set fifo [file join $common ip fifo fifo_hppb]
    lappend sources {*}[glob [file join $fifo fifo_* synth fifo_hppb_fifo_*.v]] [file join $fifo synth fifo_hppb.v] [file join $common hot_page_push hot_page_push.sv]
}
if {[info exists env(WPPP_TEST_RESPONSE_DEPTH)] && $env(WPPP_TEST_RESPONSE_DEPTH) eq "1024"} {
    lappend sources [file join $here banked_fifo.sv]
    lappend options +define+HYPOTHETICAL_RD_1024
}
foreach top $tops {
    if {$top ne "shared_tb"} {lappend sources [file join $here ${top}.sv]}
}
vlog -sv -work work {*}$options {*}$sources
foreach top $tops {
    vopt -noincr -L altera_mf_ver -L altera_lnsim_ver -L tennm_ver work.$top -o ${top}_opt
}
foreach item $cases {
    lassign $item name top
    puts "CASE_BEGIN $name"
    vsim -lib work -L altera_mf_ver -L altera_lnsim_ver -L tennm_ver -wlf /dev/null ${top}_opt {*}[lrange $item 2 end]
    onfinish stop
    run -all
    quit -sim
    puts "CASE_END $name"
}
quit -f
