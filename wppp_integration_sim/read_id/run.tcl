onerror {quit -code 2 -f}
set here $env(WPPP_EDGE_TB)
set simroot [file normalize [file join $here ..]]
set fh [open [file join $simroot rtl rtl.f] r]
set sources {}
while {[gets $fh rel] >= 0} {
    if {[string match "../*" $rel]} {lappend sources [file normalize [file join $simroot $rel]]}
}
close $fh
set fh [open cases.tcllist r]
set cases {}
set tops {}
while {[gets $fh line]>=0} {
    lassign $line name top
    lappend cases $line
    if {$top ni $tops} {lappend tops $top}
}
close $fh
vlib work
vmap work work
foreach top $tops {lappend sources [file join $here ${top}.sv]}
vlog -sv -work work {*}$sources
foreach top $tops {
    vopt -noincr -L altera_mf_ver -L altera_lnsim_ver work.$top -o ${top}_opt
}
foreach item $cases {
    lassign $item name top
    puts "CASE_BEGIN $name"
    vsim -lib work -L altera_mf_ver -L altera_lnsim_ver -wlf /dev/null ${top}_opt {*}[lrange $item 2 end]
    onfinish stop
    run -all
    quit -sim
    puts "CASE_END $name"
}
quit -f
