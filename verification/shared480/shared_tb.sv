`timescale 1ns/1ps
module shared_port #(parameter int PORT=0, parameter bit TRANSLATED=0)(
    input bit clk, output bit done,
    input wire prepared, atc_valid, input wire [63:0] atc_address,
    input wire [15:0] atc_count, output wire hint_ready
);
    import mig_params::ACTUAL_MIG_GRP_SIZE;
    localparam int PAGES=ACTUAL_MIG_GRP_SIZE/2, WP_GOAL=8192, HP_GOAL=PAGES*64, CTRL_GOAL=PORT==0 ? 4 : 0;
    localparam int TOTAL=WP_GOAL+HP_GOAL+CTRL_GOAL;
    localparam logic [63:0] HINT='h300000, SRC='h100000, DST='h200000, CTRL='h400000;
    axi_ports pre(), wp(), hp(), ctl(), inner(), mem();
    bit rst=1, direct_enqueue, new_pair, allow_wp;
    logic [63:0] src[PAGES],dst[PAGES];
    int hinted;
    wire enqueue = TRANSLATED ? atc_valid : direct_enqueue;
    wire [63:0] hint_addr = TRANSLATED ? atc_address : HINT + hinted*64;
    wire [15:0] hint_len = TRANSLATED ? atc_count : 16'd64;
    wire [63:0] pushes,migrations;
    // The release engines, merge order and 256-line HPPB reservations match the board.
    hot_page_push #(.MIG_GRP_SIZE(PAGES)) migration(
        .axi4_mm_clk(clk),.axi4_mm_rst_n(!rst),.src_addr(src),.dst_addr(dst),
        .new_addr_available(new_pair),.csr_aruser('0),.csr_awuser('0),
        .mig_done_cnt(migrations),.hppb_axi_r_ch(hp),.hppb_axi_w_ch(hp));
    wppprefetch_rw_pipeline_v2 prefetch(
        .axi4_mm_clk(clk),.axi4_mm_rst_n(!rst),.wppp_axi_r_ch(pre),.wppp_axi_w_ch(wp),
        .csr_aruser('0),.csr_awuser('0),.start_address_i('0),.enable_prefetch_i(1'b1),
        .address_lower_i('0),.address_upper_i(34'h1000000),.enqueue_valid_i(enqueue),
        .enqueue_address_i(hint_addr),.enqueue_num_of_cl_i(hint_len),
        .clst_d1_tvalid(1'b0),.clst_d1_tdata('0),.csr_flush_lut(1'b0),.addr_seen(1'b0),
        .abort_op(1'b0),.frvalid(1'b1),.frdata(1'b1),.hint_fifo_ready(hint_ready),.prefetch_ok_cnt(pushes));
    assign wp.arvalid=pre.arvalid && allow_wp;
    assign pre.arready=wp.arready && allow_wp;
    assign wp.arid=pre.arid;
    assign wp.araddr=pre.araddr;
    assign wp.aruser=pre.aruser;
    assign wp.rready=pre.rready;
    assign pre.rvalid=wp.rvalid;
    assign pre.rid=wp.rid;
    assign pre.rresp=wp.rresp;
    assign pre.ruser=wp.ruser;
    assign pre.rlast=wp.rlast;
    assign pre.rdata=wp.rdata;
    axi_arbiter #(.ARB_BIT_POS(10)) inner_merge(.axi4_mm_clk(clk),.axi4_mm_rst_n(!rst),
        .axi_r_ch(inner),.axi_w_ch(inner),.p0_axi_r_ch(ctl),.p0_axi_w_ch(ctl),.p1_axi_r_ch(hp),.p1_axi_w_ch(hp));
    cxl_axi_arbiter outer_merge(.axi4_mm_clk(clk),.axi4_mm_rst_n(!rst),.axi_r_ch(mem),.axi_w_ch(mem),
        .p0_axi_r_ch(wp),.p0_axi_w_ch(wp),.p1_axi_r_ch(inner),.p1_axi_w_ch(inner));

    bit in_valid;
    bit [11:0] in_id;
    bit [15:0] in_tag;
    wire valid,ram_we,pop;
    wire [11:0] rid; wire [15:0] tag;
`ifdef HYPOTHETICAL_RD_1024
    localparam int DEPTH=1024;
`else
    localparam int DEPTH=512;
`endif
    wire [$clog2(DEPTH)-1:0] wp_ram,rp_ram,ram_address;
    wire [$clog2(DEPTH):0] used; wire [1:0] stages;
`ifdef HYPOTHETICAL_RD_1024
    banked_fifo #(.PORT(PORT)) shim(.clk,.rst,.in_valid,.in_id,.in_tag,.ready(mem.rready),
`else
    port_fifo #(.PORT(PORT)) shim(.clk,.rst,.in_valid,.in_id,.in_tag,.ready(mem.rready),
`endif
        .out_valid(valid),.out_id(rid),.out_tag(tag),.wp(wp_ram),.rp(rp_ram),.count(used),
        .stage(stages),.pop,.ram_we,.ram_addr(ram_address));
    assign mem.rvalid=valid;
    assign mem.rid=rid;
    assign mem.rdata={32{tag}};
    assign mem.rresp=0;
    assign mem.rlast=1;
    assign mem.ruser=0;
    assign mem.bresp=0;
    assign mem.buser=0;

    string name,policy,pattern,wave_file;
    int budget,delay_cycles,even_extra;
    logic [2:0] wave[1024];
    logic [11:0] ids[TOTAL],aw_ids[WP_GOAL+HP_GOAL];
    logic [63:0] addresses[TOTAL],aw_addresses[WP_GOAL+HP_GOAL];
    int payloads[WP_GOAL+HP_GOAL],due[TOTAL];
    bit seen[TOTAL],received[TOTAL],written[TOTAL];
    int cycle,issued,arrived,taken,aw,w,b,retired,wp_issued,wp_reads,wp_writes,hp_issued,hp_reads,hp_writes,control_issued,control_reads;
    int max_pending,max_hp,max_used,max_wp_debt,overlap,write_stalls,max_overlap_pending;
    int next_even, next_odd=1, first_ar, last_write, order_changes, prev_tag=-1;
    int slot_tag[DEPTH],written_at[DEPTH],popped_at[DEPTH],old_for_new[TOTAL],slot_for_new[TOTAL];
    bit follow_overwrite;
    task automatic ck(input logic yes,input string why);
        if (yes!==1) $fatal(1,"%s port=%0d cycle=%0d AR=%0d R=%0d W=%0d: %s",name,PORT,cycle,issued,taken,retired,why);
    endtask
    always @(posedge clk) begin : monitor
        int n;
        if (!rst && !done) begin
            cycle++;
            ck(outer_merge.read_outstanding == issued-taken, "CSR 95 pending count");
            ck(!outer_merge.credit_fault && !prefetch.unmatched_return, "CSR 95 fault");
            ck(ram_we===in_valid && ram_address===wp_ram,"fit write pins");
            if (enqueue) begin ck(hint_ready,"unexpected fragment"); hinted+=hint_len; end
            if (mem.arvalid && mem.arready) begin
                if (issued==0) first_ar=cycle;
                ck(issued<TOTAL && mem.arlen==0,"unexpected AR");
                ids[issued]=mem.arid; addresses[issued]=mem.araddr;
                if (!mem.arid[11]) begin
                    ck(mem.arid==wp_issued%1024 && mem.araddr==HINT+64*wp_issued,"WPPP address or ID");
                    wp_issued++;
                end else if (mem.arid[10]) begin
                    ck(mem.araddr==SRC+64*int'(mem.arid[9:0]),"HPPB address or ID"); hp_issued++;
                end else begin
                    ck(control_issued<CTRL_GOAL && mem.araddr==CTRL+64*control_issued && mem.arid[9:0]==control_issued,"control address or ID"); control_issued++;
                end
                due[issued]=cycle+delay_cycles+((issued%2==0)?even_extra:0);
                issued++;
            end
`ifdef HYPOTHETICAL_RD_1024
            for (int bank_index=0;bank_index<2;bank_index++)
                if (shim.popped[bank_index]) popped_at[{shim.rd[bank_index],1'(bank_index)}]=cycle;
            if (ram_we && follow_overwrite) begin
                n=slot_tag[ram_address];
                if (n>=0 && !received[n] && popped_at[ram_address]<written_at[ram_address] &&
                    shim.used[ram_address[0]]>=512) begin
                    old_for_new[in_tag]=n; slot_for_new[in_tag]=ram_address;
                end
                slot_tag[ram_address]=in_tag; written_at[ram_address]=cycle;
            end
`endif
            if (ram_we) begin
                n=in_tag; ck(n<issued && !seen[n] && ids[n]==in_id,"CCI arrival");
                seen[n]=1; arrived++;
                if (n%2==0) next_even+=2; else next_odd+=2;
                if (n<prev_tag) order_changes++;
                prev_tag=n;
            end
            if (valid && mem.rready) begin
                n=tag; ck(!$isunknown({tag,rid}) && n<issued && seen[n] && !received[n] && ids[n]==rid,
                    $sformatf("response tag=%0d RID=%h expected=%h seen=%b repeated=%b used=%0d",n,rid,ids[n],seen[n],received[n],used));
                if (follow_overwrite && old_for_new[n]>=0 && !received[old_for_new[n]]) begin
                    ck(seen[old_for_new[n]] && max_pending>1024 && overlap>0,"missing evidence of aggregate overcommit");
                    $display("WIDE_LOSS name=%s port=%0d cycle=%0d old_tag=%0d old_id=%0d new_tag=%0d new_id=%0d slot=%0d peak_pending=%0d peak_ram=%0d peak_hp_reserved=%0d original_reached_AXI=0 pops_between=0",
                        name,PORT,cycle,old_for_new[n],ids[old_for_new[n]],n,ids[n],slot_for_new[n],max_pending,max_used,max_hp);
                    done=1;
                end
                received[n]=1; taken++;
                if (!rid[11]) begin ck(wp.rvalid && wp.rready,"WPPP return routing"); wp_reads++; end
                else if (rid[10]) begin ck(hp.rvalid && hp.rready,"HPPB return routing"); hp_reads++; end
                else begin ck(ctl.rvalid && ctl.rready,"control return routing"); control_reads++; end
            end
            if (mem.awvalid && mem.awready) begin
                ck(aw<WP_GOAL+HP_GOAL,"extra AW"); aw_ids[aw]=mem.awid; aw_addresses[aw]=mem.awaddr; aw++;
            end
            if (mem.wvalid && mem.wready) begin
                ck(w<WP_GOAL+HP_GOAL && mem.wlast && mem.wstrb==='1,"unexpected W");
                payloads[w]=mem.wdata[15:0];
                ck(mem.wdata==={32{mem.wdata[15:0]}},"bad W payload"); w++;
            end
            if (mem.bvalid && mem.bready) begin ck(b<retired && mem.bid==aw_ids[b],"B order"); b++; end
            if (retired<aw && retired<w) begin
                n=payloads[retired];
                ck(n<TOTAL && received[n] && !written[n] && ids[n]==aw_ids[retired],"mismatched AW and W");
                written[n]=1;
                if (ids[n][11]) begin
                    ck(ids[n][10] && aw_addresses[retired]==addresses[n]-SRC+DST,"migration write address"); hp_writes++;
                end else begin ck(aw_addresses[retired]==addresses[n],"WPPP push address"); wp_writes++; end
                retired++; last_write=cycle;
            end
            if (issued-taken>max_pending) max_pending=issued-taken;
            ck(issued-taken<=480,"combined outstanding reads exceeded the production budget");
            if (wp_issued-wp_writes>max_wp_debt) max_wp_debt=wp_issued-wp_writes;
            if (used>max_used) max_used=used;
            if (migration.reserved_lines>max_hp) max_hp=migration.reserved_lines;
            if (wp_issued>wp_reads && hp_issued>hp_reads) begin
                overlap++; if (issued-taken>max_overlap_pending) max_overlap_pending=issued-taken;
            end
            if (valid && !mem.rready) write_stalls++;
            if (policy=="shared") ck(issued-taken<=budget,"shared response budget exceeded");
            else if (policy=="wponly") ck(wp_issued-wp_writes<=budget,"WPPP-only write budget exceeded");
        end
    end
    task automatic drive;
        int n;
        bit even_due,odd_due;
        allow_wp=1;
        mem.arready=1;
        case(pattern)
          "pause": {mem.awready,mem.wready}={2{cycle<700 || cycle>=8892}};
          "delayed_migration": {mem.awready,mem.wready}={2{cycle>=8192}};
          "board": {mem.awready,mem.wready}=wave[cycle%1024][1:0];
          "fast": {mem.awready,mem.wready}=2'b11;
          "asymmetric": {mem.awready,mem.wready}={2{PORT==1 || cycle>=8192}};
          default: $fatal(1,"bad write schedule");
        endcase
        ctl.arvalid=(control_issued<CTRL_GOAL && cycle>=25);
        ctl.arid=12'(control_issued); ctl.araddr=CTRL+64*control_issued;
        new_pair=(cycle==(pattern=="delayed_migration" ? 1100 : 12));
        direct_enqueue = !TRANSLATED && cycle>=(pattern=="delayed_migration" ? 8 : 170)
                         && hinted<WP_GOAL && hint_ready;
        even_due=(next_even<issued && due[next_even]<=cycle+1);
        odd_due=(next_odd<issued && due[next_odd]<=cycle+1);
        if (even_due && odd_due)
            n=(due[next_even]<due[next_odd] || (due[next_even]==due[next_odd] && next_even<next_odd)) ? next_even : next_odd;
        else n=even_due ? next_even : next_odd;
        in_valid=even_due || odd_due;
        if (in_valid) begin in_id=ids[n]; in_tag=16'(n); end
        mem.bvalid=(b<retired); mem.bid=(b<retired) ? aw_ids[b] : '0;
    endtask
    initial begin
        ck($value$plusargs("NAME=%s",name) && $value$plusargs("POLICY=%s",policy) &&
           $value$plusargs("CREDIT=%d",budget) && $value$plusargs("PATTERN=%s",pattern) &&
           $value$plusargs("DELAY=%d",delay_cycles),"missing arguments");
        follow_overwrite=$test$plusargs("FOLLOW_OVERWRITE");
        ck(policy=="rtl" && budget==0,"external throttles must be disabled");
        foreach(slot_tag[i]) begin slot_tag[i]=-1; popped_at[i]=-1; written_at[i]=-1; end
        foreach(old_for_new[i]) old_for_new[i]=-1;
        void'($value$plusargs("EVEN_EXTRA=%d",even_extra));
        if (pattern=="board") begin ck($value$plusargs("WAVE=%s",wave_file),"ready input"); $readmemh(wave_file,wave); end
        for(int i=0;i<PAGES;i++) begin src[i]=SRC+i*4096; dst[i]=DST+i*4096; end
        ctl.rready=1; ctl.bready=1; ctl.awvalid=0; ctl.wvalid=0; ctl.arvalid=0; ctl.aruser=0;
        mem.arready=0; mem.awready=0; mem.wready=0; mem.bvalid=0; mem.bid=0;
        repeat(6) @(negedge clk);
        if (TRANSLATED) wait(prepared);
        rst=0;
        while (!done && cycle<120000) begin
            @(negedge clk);
            drive();
            #0.2;
            if (migrations==1 && pushes==WP_GOAL && b==WP_GOAL+HP_GOAL &&
                taken==TOTAL && !valid && !used && !stages) begin
                ck(!follow_overwrite && issued==TOTAL && arrived==TOTAL && wp_reads==WP_GOAL && wp_writes==WP_GOAL &&
                   hp_reads==HP_GOAL && hp_writes==HP_GOAL && control_reads==CTRL_GOAL && overlap>0,"end-to-end totals");
                if (TRANSLATED) ck(max_pending==480 && write_stalls>0 && hinted==WP_GOAL,
                                   "translated pressure, drain or hint count");
                ck(max_hp<=256 && (!even_extra || order_changes>0),"missing traffic or HPPB bound");
                for(int j=0;j<TOTAL;j++) ck(seen[j] && received[j] && written[j]==(!ids[j][11] || ids[j][10]),"line identity at drain");
                $display("MIX name=%s port=%0d budget=%0d wp_W=%0d hp_W=%0d ctrl_R=%0d AR=%0d R=%0d W=%0d peak_pending=%0d peak_ram=%0d peak_hp_reserved=%0d peak_while_both=%0d peak_wp_debt=%0d overlap=%0d r_stall=%0d clocks=%0d reordered=%0d",name,PORT,budget,wp_writes,hp_writes,control_reads,issued,taken,retired,max_pending,max_used,max_hp,max_overlap_pending,max_wp_debt,overlap,write_stalls,last_write-first_ar+1,order_changes);
                done=1;
            end
        end
        ck(done,"mixed test timed out");
    end
endmodule
module shared_tb;
    bit clk;
    wire a,b;
    always #1.25 clk=!clk;
    shared_port #(.PORT(0)) port0(.clk,.done(a),.prepared(1'b1),.atc_valid(1'b0),.atc_address('0),.atc_count('0));
    shared_port #(.PORT(1)) port1(.clk,.done(b),.prepared(1'b1),.atc_valid(1'b0),.atc_address('0),.atc_count('0));
    initial begin wait(a && b); $display("EDGE_PASS shared_port_budget both_ports=2"); $finish; end
endmodule
