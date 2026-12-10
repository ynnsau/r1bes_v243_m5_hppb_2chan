`timescale 1ns/1ps
module read_id_table_tb;
    bit clk, rst_n, flush, allocate, retire;
    logic [9:0] arid, rid;
    logic busy, valid;
    logic [1023:0] expected;
    int cycles;
    always #1.25 clk = !clk;

    wppp_lut table_dut(.axi4_mm_clk(clk), .axi4_mm_rst_n(rst_n), .flush_lut(flush),
        .write_lut(allocate), .read_lut(retire), .curr_arid(arid), .curr_araddr({48'h0,arid,6'b0}),
        .curr_rid(rid), .lut_in_use(busy), .lut_valid(valid), .push_page_addr_r());

    task automatic edge_check(input bit reset_n, clear, ar, r, input int a, b);
        logic [1023:0] set_mask, clear_mask;
        @(negedge clk);
        rst_n=reset_n; flush=clear; allocate=ar; retire=r; arid=10'(a); rid=10'(b);
        #1ps;
        if (cycles && ({busy,valid} !== {expected[arid],expected[rid]}))
            $fatal(1,"lookup mismatch at cycle %0d ARID=%0d RID=%0d",cycles,arid,rid);
        set_mask='0; clear_mask='0;
        set_mask[arid]=ar; clear_mask[rid]=r;
        expected=(reset_n && !clear) ? (expected | set_mask) & ~clear_mask : '0;
        @(posedge clk); #1ps;
        if (table_dut.id2addr_valids !== expected)
            $fatal(1,"bitmap mismatch at cycle %0d ARID=%0d RID=%0d",cycles,arid,rid);
        cycles++;
    endtask

    initial begin
        int gate, a, b;
        if (!$value$plusargs("GATE=%d",gate)) gate=3;
        if (gate<0 || gate>3) $fatal(1,"unexpected gate %0d",gate);
        edge_check(0,0,0,0,0,0);
        for (int i=0;i<1024;i++)
            edge_check(1,0,1,0,i,0);
        // Independently inspect both read ports and all 1,024 flip-flops after every edge.
        // Each odd multiplier permutes the ten-bit ID space.
        for (int i=0;i<1024;i++) begin
            a=(i*521+1)%1024;
            for (int j=0;j<1024;j++) begin
                b=(j*257+i)%1024;
                edge_check(1,0,gate[1],gate[0],a,b);
            end
        end
        // Give each indexed update every possible previous value at both touched
        // entries. This also exercises set-only on a clear bit and clear-only on a set bit.
        for (int i=0;i<1024;i++) begin
            b=(i+511)%1024;
            for (int prior=0;prior<4;prior++) begin
                edge_check(1,0,prior[1],!prior[1],i,i);
                edge_check(1,0,prior[0],!prior[0],b,b);
                edge_check(1,0,gate[1],gate[0],i,b);
            end
            for (int prior=0;prior<2;prior++) begin
                edge_check(1,0,prior[0],!prior[0],i,i);
                edge_check(1,0,gate[1],gate[0],i,i);
            end
        end
        for (int controls=0;controls<4;controls++)
            for (int i=0;i<1024;i++) begin
                edge_check(1,0,1,0,i,i);
                edge_check(1,1,controls[1],controls[0],i,i);
                edge_check(0,0,controls[1],controls[0],i,(i+1)%1024);
            end
        $display("EDGE_PASS table gate=%0d pairs=1048576 same_id=1024 checked_clocks=%0d",gate,cycles);
        $finish;
    end
endmodule
