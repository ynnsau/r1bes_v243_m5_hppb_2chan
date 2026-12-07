`timescale 1ns/1ps
module mux_response_tb;
    logic clk = 0, rst_n = 0;
    always #5 clk = ~clk;
    axi_ports hp(), wp(), ctl(), mem();
    mux_tree tree(clk,rst_n,wp,hp,ctl,mem);
    localparam logic [11:0] LOCAL_ID = 'h035;
    string testname;
    bit r_stall, b_stall, lost;

    task automatic check(input logic condition, string why);
        if (condition !== 1'b1) $fatal(1,"%s: %s",testname,why);
    endtask

    task automatic init_leaf(virtual axi_ports leaf);
        leaf.arvalid=0; leaf.awvalid=0; leaf.wvalid=0;
        leaf.rready=1; leaf.bready=1;
        leaf.arid=LOCAL_ID; leaf.awid=LOCAL_ID;
        leaf.aruser=3; leaf.awuser=5; leaf.wlast=1; leaf.wstrb='1;
    endtask

    // Create three genuine outstanding reads and writes with colliding local
    // IDs. Complete address and data handshakes before fabricating any response.
    task automatic issue(virtual axi_ports leaf, logic [11:0] wire_id);
        logic got_ar, got_aw;
        got_ar=0; got_aw=0;
        leaf.araddr=64'h10000+64*wire_id;
        leaf.awaddr=64'h20000+64*wire_id;
        leaf.arvalid=1; leaf.awvalid=1;
        while (!got_ar || !got_aw) begin
            @(posedge clk);
            if (mem.arvalid && mem.arready) begin
                check(leaf.arready && !got_ar && mem.arid===wire_id && mem.araddr===leaf.araddr,"AR tag");
                got_ar=1;
            end
            if (mem.awvalid && mem.awready) begin
                check(leaf.awready && !got_aw && mem.awid===wire_id && mem.awaddr===leaf.awaddr,"AW tag");
                got_aw=1;
            end
            @(negedge clk);
            if (got_ar) leaf.arvalid=0;
            if (got_aw) leaf.awvalid=0;
        end
        leaf.wvalid=1; leaf.wdata={32{4'h5,wire_id}};
        @(posedge clk);
        check(leaf.wready && mem.wvalid && mem.wdata===leaf.wdata && mem.wlast, "W owner");
        @(negedge clk);
        leaf.wvalid=0;
    endtask

    task automatic respond(virtual axi_ports leaf, logic [11:0] wire_id, logic [2:0] owners,
                           bit block_r, bit block_b);
        int mem_r, mem_b, leaf_r, leaf_b;
        mem_r=0; mem_b=0; leaf_r=0; leaf_b=0;
        leaf.rready=!block_r; leaf.bready=!block_b;
        mem.rid=wire_id; mem.bid=wire_id; mem.rdata={32{4'ha,wire_id}};
        mem.ruser=1; mem.buser='ha; mem.rresp=2; mem.bresp=3; mem.rlast=1;
        mem.rvalid=1; mem.bvalid=1;
        for (int i=0; i<10; i++) begin
            @(posedge clk);
            if (mem.rvalid && mem.rready) mem_r++;
            if (mem.bvalid && mem.bready) mem_b++;
            if (wp.rvalid || ctl.rvalid || hp.rvalid) begin
                check({wp.rvalid,ctl.rvalid,hp.rvalid}===owners && leaf.rid===LOCAL_ID &&
                      leaf.rdata===mem.rdata && leaf.rlast && leaf.ruser && leaf.rresp===2,"R routing/payload");
                if (leaf.rready) leaf_r++;
            end
            if (wp.bvalid || ctl.bvalid || hp.bvalid) begin
                check({wp.bvalid,ctl.bvalid,hp.bvalid}===owners && leaf.bid===LOCAL_ID &&
                      leaf.buser===4'ha && leaf.bresp===3,"B routing/payload");
                if (leaf.bready) leaf_b++;
            end
            @(negedge clk);
            if (mem_r) mem.rvalid=0;
            if (mem_b) mem.bvalid=0;
            if (i==2) begin leaf.rready=1; leaf.bready=1; end
        end
        check(mem_r==1 && mem_b==1 && leaf_r<=1 && leaf_b<=1,"duplicate or missing fabric handshake");
        check((block_r || leaf_r==1) && (block_b || leaf_b==1),"unexpected missing return");
        if ((block_r && leaf_r==0) || (block_b && leaf_b==0)) begin
            lost=1;
            $display("ID %h downstream R/B=%0d/%0d selected leaf R/B=%0d/%0d",wire_id,mem_r,mem_b,leaf_r,leaf_b);
        end
    endtask

    initial begin
        if ($test$plusargs("RUN_MUX_RESPONSE_ROUTING")) testname="RUN_MUX_RESPONSE_ROUTING";
        else if ($test$plusargs("RUN_MUX_RESPONSE_R_STALL")) testname="RUN_MUX_RESPONSE_R_STALL";
        else if ($test$plusargs("RUN_MUX_RESPONSE_B_STALL")) testname="RUN_MUX_RESPONSE_B_STALL";
        else $fatal(1,"select a mux response case");
        r_stall=testname=="RUN_MUX_RESPONSE_R_STALL";
        b_stall=testname=="RUN_MUX_RESPONSE_B_STALL";
        init_leaf(wp); init_leaf(ctl); init_leaf(hp);
        mem.rvalid=0; mem.bvalid=0; mem.awready=1; mem.arready=1; mem.wready=1;
        repeat (5) @(negedge clk);
        rst_n=1;
        issue(wp,'h035); issue(ctl,'h835); issue(hp,'hc35);
        respond(hp,'hc35,3'b001,r_stall,b_stall);
        respond(ctl,'h835,3'b010,0,0);
        respond(wp,'h035,3'b100,0,0);
        if (lost) $display("WPPP_REPRODUCED: %s",testname);
        else $display("WPPP_TEST_PASS: %s",testname);
        $finish;
    end
    initial begin #5000; $fatal(1,"mux response timeout"); end
endmodule
