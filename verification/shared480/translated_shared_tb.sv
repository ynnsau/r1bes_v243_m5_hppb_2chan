`timescale 1ns/1ps
// One translator serves both physical ports. The standalone integration
// bench covers eight-slot decoding. Here we inject the decoded VA stream.
module translated_shared_tb;
    localparam int GOAL=8192;
    localparam logic [63:0] START='h300000, OFFSET=64'h1_0000_0000;
    bit clk, rst_n, prepared, send, sel;
    bit [63:0] va;
    bit [15:0] lines;
    wire busy, valid, engine;
    wire [63:0] pa, stats[0:16];
    wire [15:0] count;
    wire [1:0] done, ready;
    int delivered[2], fragments;
    always #1.25 clk=!clk;

    wppp_translation_stage atc(
        .clk, .rst_n, .hint_valid_i(send), .hint_invalid_i(1'b0),
        .hint_sel_i(sel), .hint_address_i(va), .hint_count_i(lines),
        .translation_offset_i(OFFSET), .pa_range_start_i('0), .pa_range_span_i(64'h1000000),
        .flush_req_i(1'b0), .engine0_ready_i(ready[0]), .engine1_ready_i(ready[1]),
        .hint_valid_o(valid), .hint_sel_o(engine), .hint_address_o(pa), .hint_count_o(count),
        .flush_busy_o(busy), .stats_o(stats)
    );
    for (genvar p=0;p<2;p++) begin : ports
        shared_port #(.PORT(p),.TRANSLATED(1)) worker(
            .clk, .done(done[p]), .prepared, .atc_valid(valid && engine==p),
            .atc_address(pa), .atc_count(count), .hint_ready(ready[p])
        );
    end
    always @(posedge clk) if (valid) begin
        if (!prepared || engine!==sel || pa!==START+64*delivered[engine] ||
            count==0 || count>17 || (pa[11:6]+int'(count)>64))
            $fatal(1,"invalid translated fragment port=%b pa=%h lines=%0d",engine,pa,count);
        delivered[engine]+=count;
        fragments++;
    end

    task automatic issue(input bit port_id, input int first, n);
        @(negedge clk);
        sel=port_id; va=START+OFFSET+64*first; lines=16'(n); send=1;
        @(negedge clk);
        send=0;
    endtask
    initial begin
        repeat(8) @(negedge clk);
        rst_n=1;
        wait (busy===0);
        issue(0,0,GOAL);
        wait (stats[4]==GOAL/64);
        repeat(4) @(negedge clk);
        prepared=1;
        // Allow migration and address reads to start, except in the
        // delayed-migration schedule where WPPP intentionally starts first.
        repeat(165) @(negedge clk);
        for (int i=0;i<GOAL;i+=17) begin
            int n;
            n=(GOAL-i<17) ? GOAL-i : 17;
            for (int p=0;p<2;p++) begin
                issue(1'(p),i,n);
                wait(delivered[p]>=i+n);
                if (delivered[p]!=i+n) $fatal(1,"wrong translated length");
            end
        end
        wait (&done);
        if (stats[0]!==fragments || stats[1]!==128 || stats[3]!==128 || stats[4]!==128)
            $fatal(1,"wrong hit/miss/fill counts");
        for (int i=5;i<=11;i++) if (stats[i]!==0) $fatal(1,"ATC error counter %0d",i);
        $display("EDGE_PASS translated both_ports=2 lines_per_port=8192 fragments=%0d", fragments);
        $finish;
    end
    initial begin
        repeat (150000) @(posedge clk);
        $fatal(1,"translated shared-port timeout");
    end
endmodule
