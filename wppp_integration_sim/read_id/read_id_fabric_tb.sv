`timescale 1ns/1ps

// The two ports use separate endpoint models, address spaces, owner tags and random streams.
module read_id_fabric_port #(parameter int PORT=0)(input bit clk, output bit done);
    localparam int LINES_PER_PORT = 1 << 23;
    localparam logic [63:0] BASE = 64'h82_0000_0000 + PORT * 64'h2000_0000;
    axi_ports wp(), hp(), ctl(), inner(), extbus();
    bit rst_n, enabled, abort_input, hint_valid, flush_id_table;
    logic [63:0] hint_address, successes, aborts;
    logic [15:0] hint_length;
    logic hint_ready;
    wppprefetch_rw_pipeline_v2 dut(
        .axi4_mm_clk(clk),.axi4_mm_rst_n(rst_n),.wppp_axi_r_ch(wp.ar_req),.wppp_axi_w_ch(wp.aw_req),
        .csr_aruser('0),.csr_awuser('0),.start_address_i(BASE),.enable_prefetch_i(enabled),
        .address_lower_i('0),.address_upper_i(34'h20000000),.enqueue_valid_i(hint_valid),
        .enqueue_address_i(hint_address),.enqueue_num_of_cl_i(hint_length),
        .clst_d1_tvalid('0),.clst_d1_tdata('0),.csr_flush_lut(flush_id_table),.addr_seen('0),
        .abort_op(abort_input),.frvalid('1),.frdata('1),.hint_fifo_ready(hint_ready),
        .hint_fifo_drop_count(),.hint_fifo_full_cycle_count(),.hint_fifo_full_episode_count(),
        .get_next_addr(),.addr_issued(),.curr_working_address(),.farvalid(),.faraddr(),
        .prefetch_rw_curr_state(),.prefetch_abt_cnt(aborts),.prefetch_ok_cnt(successes));
    axi_arbiter #(.ARB_BIT_POS(10)) hp_merge(.axi4_mm_clk(clk),.axi4_mm_rst_n(rst_n),
        .axi_r_ch(inner.ar_req),.axi_w_ch(inner.aw_req),.p0_axi_r_ch(ctl.ar_resp),
        .p0_axi_w_ch(ctl.aw_resp),.p1_axi_r_ch(hp.ar_resp),.p1_axi_w_ch(hp.aw_resp));
    cxl_axi_arbiter outer_merge(.axi4_mm_clk(clk),.axi4_mm_rst_n(rst_n),
        .axi_r_ch(extbus.ar_req),.axi_w_ch(extbus.aw_req),.p0_axi_r_ch(wp.ar_resp),
        .p0_axi_w_ch(wp.aw_resp),.p1_axi_r_ch(inner.ar_resp),.p1_axi_w_ch(inner.aw_resp));

    string profile="random";
    int seed=1, goal=8192, line_count=64, delayed_tag, aux_goal;
    logic [31:0] prng;
    function automatic logic [31:0] next_random(input logic [31:0] state);
        logic [31:0] x;
        x=state^(state<<13); x=x^(x>>17); return x^(x<<5);
    endfunction
    function automatic logic [63:0] address(input int seq);
        return BASE + 64*(seq % LINES_PER_PORT);
    endfunction
    function automatic logic [511:0] line(input int seq);
        logic [511:0] value;
        for (int i=0;i<8;i++) value[64*i+:64]=address(seq)^(64'h9e3779b97f4a7c15*(i+1))^
                                                (64'hdbe6d5d5fe4cce2f*(seq/LINES_PER_PORT));
        return value;
    endfunction
    task automatic check(input logic ok,input string message);
        if (ok!==1'b1) $fatal(1,"port=%0d profile=%s seed=%0d cycle=%0d reads=%0d returned=%0d: %s",
                              PORT,profile,seed,cycle,reads,returns,message);
    endtask

    typedef struct packed {logic [11:0] id; int seq; int earliest_return;} request_t;
    request_t pending[$], current_r, held;
    bit presenting_r, holding, delay_done, released, pause_done, reset_done;
    bit [1023:0] external_live;
    int expected_aw[$], expected_w[$], aw_accepted[$], w_accepted[$];
    logic [11:0] b_queue[$];
    bit presenting_b;
    int cycle, reads, returns, issued_lines, aw, w, b, read_errors, good;
    int ctl_reads, hp_reads, aux_returns, aux_collisions, held_grants;
    int simultaneous, reordered, max_live, live_count, max_fifo, full_clocks, r_wait, max_r_wait;
    int consecutive_r_wait, quiet, pause_reads, paused_offers, high_water_stops, rcode[4];
    int aw_first, w_first, recovery_at, pause_at;
    bit ar_was_held, aw_was_held, w_was_held, r_was_held;
    logic [75:0] old_ar, old_aw;
    logic [576:0] old_w;
    logic [526:0] old_r;

    int resets, edges_before_reset, abandoned;

    task automatic new_epoch();
        pending.delete(); expected_aw.delete(); expected_w.delete(); aw_accepted.delete(); w_accepted.delete();
        b_queue.delete(); presenting_r=0; presenting_b=0; holding=0;
        external_live='0; live_count=0;
        reads=0; returns=0; aw=0; w=0; b=0; good=0; read_errors=0; issued_lines=0;
        ctl_reads=0; hp_reads=0; aux_returns=0;
        ar_was_held=0; aw_was_held=0; w_was_held=0; r_was_held=0;
        consecutive_r_wait=0;
    endtask

    always @(posedge clk) begin : monitor
        request_t accepted;
        bit ar_fire, r_fire, wp_ar, wp_r, aw_fire, w_fire;
        int seq, pair_aw, pair_w;
        cycle++;
        if (!rst_n) begin
            new_epoch();
        end else if (!done) begin
            ar_fire=extbus.arvalid && extbus.arready; r_fire=extbus.rvalid && extbus.rready;
            wp_ar=ar_fire && !extbus.arid[11]; wp_r=r_fire && !extbus.rid[11];
            aw_fire=extbus.awvalid && extbus.awready; w_fire=extbus.wvalid && extbus.wready;
            check(dut.lut_inst.id2addr_valids===external_live,"local busy bits diverged from external transactions");
            check(dut.write_lut===wp_ar && dut.read_lut===wp_r,"internal vs external allocation or retirement");
            if (wp_ar) check(extbus.arid===wp.arid && extbus.araddr===wp.araddr,"external AR owner or payload");
            if (wp_r) check(extbus.rid===wp.rid && dut.curr_rid===extbus.rid[9:0],"external R did not reach matching ID");
            if (ar_was_held) check(extbus.arvalid && {extbus.arid,extbus.araddr}===old_ar,"AR changed during backpressure");
            if (aw_was_held) check(extbus.awvalid && {extbus.awid,extbus.awaddr}===old_aw,"AW changed during backpressure");
            if (w_was_held) check(extbus.wvalid && {extbus.wlast,extbus.wstrb,extbus.wdata}===old_w,"W changed during backpressure");
            if (r_was_held) check(extbus.rvalid && {extbus.rid,extbus.rresp,extbus.rlast,extbus.rdata}===old_r,"endpoint changed R during backpressure");
            ar_was_held=extbus.arvalid && !extbus.arready; old_ar={extbus.arid,extbus.araddr};
            aw_was_held=extbus.awvalid && !extbus.awready; old_aw={extbus.awid,extbus.awaddr};
            w_was_held=extbus.wvalid && !extbus.wready; old_w={extbus.wlast,extbus.wstrb,extbus.wdata};
            r_was_held=extbus.rvalid && !extbus.rready; old_r={extbus.rid,extbus.rresp,extbus.rlast,extbus.rdata};
            if (hint_valid) begin check(hint_ready,"driver attempted a full FIFO"); issued_lines+=hint_length; end
            if (wp.arvalid && (hp.arvalid || ctl.arvalid)) aux_collisions++;
            if (outer_merge.merge.ar_hold_p1) held_grants++;
            if (dut.hb_req_inst.queue_full) full_clocks++;
            if (dut.genblk1.ncp_inst.curr_fifo_size>max_fifo) max_fifo=dut.genblk1.ncp_inst.curr_fifo_size;
            if (dut.hb_req_inst.ar_pending && !enabled) paused_offers++;
            if (wp_ar && wp_r) simultaneous++;
            if (r_was_held) begin
                r_wait++; consecutive_r_wait++;
                if (consecutive_r_wait>max_r_wait) max_r_wait=consecutive_r_wait;
            end else consecutive_r_wait=0;
            if (ar_fire) begin
                accepted.id=extbus.arid;
                // The first isolated SPR4 responses arrived about 80 clocks after AR.
                accepted.earliest_return=cycle+80;
                if (wp_ar) begin
                    check(reads<issued_lines && extbus.araddr===address(reads) &&
                          extbus.arid===12'(reads%1024),"wrong/extra AR or ID at wrap");
                    check(!external_live[extbus.arid[9:0]],"reallocated outstanding ID");
                    external_live[extbus.arid[9:0]]=1; live_count++;
                    accepted.seq=reads++;
                    if (profile=="stream" && PORT==0 && (reads%1048576)==0)
                        $display("STREAM_PROGRESS port=0 accepted_AR=%0d R=%0d W=%0d",reads,returns,w);
                    if (profile=="delayed" && accepted.seq==delayed_tag && !delay_done) begin
                        held=accepted; holding=1;
                    end else pending.push_back(accepted);
                end else begin
                    if (extbus.arid[10]) begin
                        check(hp.arvalid && hp.arready && extbus.arid[9:0]===10'(hp_reads),"HPPB AR routing");
                        accepted.seq=hp_reads++;
                    end else begin
                        check(ctl.arvalid && ctl.arready && extbus.arid[9:0]===10'(ctl_reads),$sformatf("control AR routing external=%h control=%b/%b id=%h expected=%0d hp=%b/%b",extbus.arid,ctl.arvalid,ctl.arready,ctl.arid,ctl_reads,hp.arvalid,hp.arready));
                        accepted.seq=ctl_reads++;
                    end
                    pending.push_back(accepted);
                end
            end
            if (r_fire) begin
                check(presenting_r,"response without pending stimulus");
                presenting_r=0;
                if (wp_r) begin
                    check(external_live[extbus.rid[9:0]],"R with no matching AR");
                    external_live[extbus.rid[9:0]]=0; live_count--; returns++;
                    if (!enabled) pause_reads++;
                    rcode[extbus.rresp]++;
                    if (extbus.rresp[1]) read_errors++;
                    else begin good++; expected_aw.push_back(current_r.seq); expected_w.push_back(current_r.seq); end
                end else begin
                    if (extbus.rid[10]) check(hp.rvalid && hp.rready && hp.rid[9:0]===extbus.rid[9:0],"HPPB R routing");
                    else check(ctl.rvalid && ctl.rready && ctl.rid[9:0]===extbus.rid[9:0],"control R routing");
                    aux_returns++;
                end
            end
            if (live_count>max_live) max_live=live_count;
            if (aw_fire) begin
                check(expected_aw.size()!=0,"unexpected AW");
                seq=expected_aw.pop_front(); aw++;
                check(extbus.awaddr===address(seq) && extbus.awid===12'(seq%1024),"wrong push address or generation");
                aw_accepted.push_back(seq);
            end
            if (w_fire) begin
                check(expected_w.size()!=0,"unexpected W");
                seq=expected_w.pop_front(); w++;
                check(extbus.wdata===line(seq) && extbus.wstrb==='1 && extbus.wlast,"wrong push payload or generation");
                w_accepted.push_back(seq);
            end
            if (aw_accepted.size() && !w_accepted.size()) aw_first++;
            if (w_accepted.size() && !aw_accepted.size()) w_first++;
            if (aw_accepted.size() && w_accepted.size()) begin
                pair_aw=aw_accepted.pop_front(); pair_w=w_accepted.pop_front();
                check(pair_aw==pair_w,"AW and W belong to different generations");
                b_queue.push_back(12'(pair_aw%1024));
            end
            if (extbus.bvalid && extbus.bready) begin presenting_b=0; b++; end
            if (wp_ar || wp_r || aw_fire || w_fire) quiet=0; else quiet++;
            #1ps;
            check(dut.lut_inst.id2addr_valids===external_live,"first divergence immediately after accepted edge");
        end
    end

    task automatic drive_endpoint();
        int pick;
        bit allow_r;
        prng=next_random(prng);
        extbus.arready=(prng[2:0]!=0); extbus.awready=(prng[5:3]<5); extbus.wready=(prng[8:6]<5);
        if (profile=="fast" || profile=="all_ids" || profile=="delayed") begin
            extbus.arready=1; extbus.awready=1; extbus.wready=1;
        end

        if (profile=="stream") begin
            extbus.arready=1;
            extbus.awready=(cycle%257!=0);
            extbus.wready=(cycle%263!=0);
        end
        if (profile=="aw_stall" && !released) extbus.awready=0;
        if (profile=="w_stall" && !released) extbus.wready=0;
        if (profile=="aw_w_stall" && !released) begin extbus.awready=0; extbus.wready=0; end
        if ((profile=="aw_stall" || profile=="w_stall" || profile=="aw_w_stall") && !released && consecutive_r_wait>=128) begin
            released=1; high_water_stops++;
        end
        if (profile=="pause" && !pause_done && reads>=70) extbus.arready=0;
        if (profile=="delayed" && holding && quiet>=128 && reads==1024+delayed_tag &&
            live_count==1 && pending.size()==0 && !presenting_r && aw==good && w==good) begin
            check(dut.lut_in_use && dut.hb_req_inst.active_valid && !dut.hb_req_inst.ar_pending &&
                  !wp.arvalid && wp.rready && extbus.arready,"delayed response did not reproduce board issue gate");
            recovery_at=reads;
            pending.push_back(held); holding=0; delay_done=1;
        end
        allow_r = profile=="fast" || prng[12:10]!=0;
        if (profile=="all_ids" && reads<1024) allow_r=0;
        if (profile=="stream") allow_r=pending.size()>0 && pending[0].earliest_return<=cycle && cycle%128!=0;
        if (!presenting_r && pending.size() && allow_r) begin
            pick=0;
            if (profile=="stream") begin
                if (pending.size()>1 && pending[1].earliest_return<=cycle && cycle%19==0) pick=1;
            end else if (profile!="fast" && prng[16:14]!=0) pick=prng[31:17]%pending.size();
            if (pick) reordered++;
            current_r=pending[pick]; pending.delete(pick); presenting_r=1;
            extbus.rid=current_r.id; extbus.rdata=line(current_r.seq); extbus.rresp=2'b00;
            if (profile=="errors" && !current_r.id[11]) extbus.rresp=2'(current_r.seq%4);
        end
        extbus.rvalid=presenting_r;
        if (!presenting_b && b_queue.size() && prng[4:3]!=0) begin
            // Returning B in accepted-write order satisfies ordering even across an ID wrap.
            extbus.bid=b_queue.pop_front(); extbus.bresp=0; presenting_b=1;
        end
        extbus.bvalid=presenting_b;
        hp.rready=(prng[7:5]!=0); ctl.rready=(prng[11:9]!=0);
        hp.arvalid=hp_reads<aux_goal; hp.arid=12'(hp_reads); hp.araddr=64'h9000_0000+64*hp_reads;
        ctl.arvalid=ctl_reads<aux_goal; ctl.arid=12'(ctl_reads); ctl.araddr=64'ha000_0000+64*ctl_reads;
    endtask

    task automatic verify_end();
        check(reads==goal && returns==reads && good+read_errors==returns && aw==good && w==good &&
              b==good && successes==64'(good) && aborts==64'(read_errors),"final counts");
        check(external_live=='0 && pending.size()==0 && !presenting_r && !holding,"pending reads at end");
        check((simultaneous>0 || (profile=="fast" && line_count==1)) && (profile=="fast" || reordered>0),"overlap / reordering coverage");
        if (profile=="delayed") check(delay_done && recovery_at==1024+delayed_tag,"late response coverage");
        if (profile=="all_ids") check(max_live==1024,"failed to exercise all IDs occupied");
        if (profile=="stream") begin
            check((line_count==64 || line_count==128) && max_live>=64 && reordered>0,"sustained-stream coverage");
            check(address(0)==address(LINES_PER_PORT) && line(0)!=line(LINES_PER_PORT),
                  "arena reuse must distinguish old and new data");
        end
        if (profile=="aw_stall" || profile=="w_stall" || profile=="aw_w_stall")
            check(high_water_stops && max_fifo>=252 && max_r_wait>=128,"FIFO headroom boundary coverage");
        if (profile=="pause") check(paused_offers && pause_reads && pause_done,"pause during AR and R coverage");
        if (profile=="owners") check(hp_reads==aux_goal && ctl_reads==aux_goal && aux_returns==2*aux_goal &&
                                    aux_collisions && held_grants,"nested owner collision/lock coverage");
        if (profile=="errors")
            for (int i=0;i<4;i++) check(rcode[i]>0,"missing RRESP code");
        if (profile=="reset") check(resets==1 && abandoned>0 && edges_before_reset>0,"in-flight reset coverage");
        $display("PORT_RESULT port=%0d profile=%s seed=%0d AR=%0d R=%0d W=%0d errors=%0d live_peak=%0d fifo_peak=%0d max_r_wait=%0d hint_full=%0d simul_ar_r=%0d reorder=%0d aux_R=%0d held_grant_clocks=%0d pause_R=%0d late_at=%0d epoch_discarded=%0d aw_first=%0d w_first=%0d",
            PORT,profile,seed,reads,returns,w,read_errors,max_live,max_fifo,max_r_wait,full_clocks,
            simultaneous,reordered,aux_returns,held_grants,pause_reads,recovery_at,abandoned,aw_first,w_first);
    endtask

    initial begin
        void'($value$plusargs("PROFILE=%s",profile)); void'($value$plusargs("SEED=%d",seed));
        void'($value$plusargs("LINES=%d",line_count)); void'($value$plusargs("TOTAL=%d",goal));
        delayed_tag=PORT ? 874 : 634;
        if (PORT) void'($value$plusargs("TAG1=%d",delayed_tag));
        else void'($value$plusargs("TAG0=%d",delayed_tag));
        check(line_count>0 && line_count<=128 && goal>=2048 && delayed_tag>=0 && delayed_tag<1024,"invalid case");
        prng=32'h9e3779b9*(seed+1)+32'h45d9f3b*(PORT+1);
        aux_goal=profile=="owners" ? 256 : 0;
        extbus.rlast=1; extbus.ruser=0; extbus.buser=0;
        hp.arvalid=0; hp.arid=0; hp.araddr=0; hp.awvalid=0; hp.wvalid=0; hp.aruser=0; hp.bready=1;
        ctl.arvalid=0; ctl.arid=0; ctl.araddr=0; ctl.awvalid=0; ctl.wvalid=0; ctl.aruser=0; ctl.bready=1;
        enabled=1;
        repeat(5) @(negedge clk);
        rst_n=1;
        while (!done && cycle<goal*25+20000) begin
            @(negedge clk);
            if (profile=="reset" && !reset_done && live_count>=128 && aw>20) begin
                resets++; reset_done=1; abandoned=live_count; edges_before_reset=reads;
                rst_n=0; hint_valid=0; extbus.rvalid=0; extbus.bvalid=0;
                repeat(4) @(negedge clk);
                rst_n=1;
            end
            if (profile=="pause" && !pause_done && dut.hb_req_inst.ar_pending) begin
                if (reads>=70) begin
                    if (!pause_at) pause_at=cycle;
                    enabled=0;
                    if (cycle-pause_at>=60) begin enabled=1; pause_done=1; end
                end
            end
            if (profile=="random") begin enabled=(cycle%999>11); abort_input=(cycle%461<7); end
            drive_endpoint();
            #2ps;
            hint_valid=0;
            if (issued_lines<goal && hint_ready && (profile!="random" || prng[19:18]!=0)) begin
                hint_valid=1; hint_address=address(issued_lines);
                hint_length=16'(goal-issued_lines<line_count ? goal-issued_lines : line_count);
                if (profile=="random" && hint_length>1) hint_length=16'(1+prng[29:23]%hint_length);
            end
            if (reads==goal && returns==goal && b==good && aux_returns==2*aux_goal && quiet>=10) begin
                verify_end(); done=1;
            end
        end
        check(done,"watchdog: endpoint has work or ID never became available");
    end
endmodule

module read_id_fabric_tb;
    bit clk;
    wire done0,done1;
    always #1.25 clk=!clk;
    read_id_fabric_port #(.PORT(0)) p0(clk,done0);
    read_id_fabric_port #(.PORT(1)) p1(clk,done1);
    initial begin
        wait(done0 && done1);
        $display("EDGE_PASS fabric both_ports=2");
        $finish;
    end
endmodule
