`timescale 1ns/1ps
// Exercise the CSR 18 recovery through a complete port. The only stimulus enters
// through the public inputs. The independent memory sink checks the actual AW/W pair.
module read_id_clear_tb;
    localparam logic [63:0] BASE=64'h82_0000_0000;
    bit clk, rst_n, enqueue, flush, accept_ar=1;
    logic [63:0] hint_addr, writes_count;
    logic hint_ready;
    axi_ports engine(), other(), memory();
    always #1.25 clk=!clk;
    wppprefetch_rw_pipeline_v2 dut(
        .axi4_mm_clk(clk),.axi4_mm_rst_n(rst_n),.wppp_axi_r_ch(engine.ar_req),.wppp_axi_w_ch(engine.aw_req),
        .csr_aruser('0),.csr_awuser('0),.start_address_i(BASE),.enable_prefetch_i(1'b1),
        .address_lower_i('0),.address_upper_i(34'h10000000),.enqueue_valid_i(enqueue),
        .enqueue_address_i(hint_addr),.enqueue_num_of_cl_i(16'd1),.clst_d1_tvalid('0),.clst_d1_tdata('0),
        .csr_flush_lut(flush),.addr_seen('0),.abort_op(1'b0),.frvalid(1'b1),.frdata('1),
        .hint_fifo_ready(hint_ready),.hint_fifo_drop_count(),.hint_fifo_full_cycle_count(),
        .hint_fifo_full_episode_count(),.get_next_addr(),.addr_issued(),.curr_working_address(),
        .farvalid(),.faraddr(),.prefetch_rw_curr_state(),.prefetch_abt_cnt(),.prefetch_ok_cnt(writes_count));
    axi_r_stub idle_r(other.ar_req);
    axi_w_stub idle_w(other.aw_req);
    cxl_axi_arbiter merge(.axi4_mm_clk(clk),.axi4_mm_rst_n(rst_n),.axi_r_ch(memory.ar_req),
        .axi_w_ch(memory.aw_req),.p0_axi_r_ch(engine.ar_resp),.p0_axi_w_ch(engine.aw_resp),
        .p1_axi_r_ch(other.ar_resp),.p1_axi_w_ch(other.aw_resp));
    assign memory.arready=accept_ar;

    string mode;
    int tag, cycle, reads, returns, responses_b, stores, mismatches, first_wrong_seq=-1;
    int expected_address[$], expected_data[$], actual_address[$], actual_data[$];
    logic [11:0] bids[$];
    bit presenting_b;
    function automatic logic [63:0] pa(input int seq);
        return BASE+64*seq;
    endfunction
    function automatic logic [511:0] data(input int seq);
        logic [63:0] marker;
        marker=64'h6ce0_f00d_0000_0000+seq;
        return {8{marker}};
    endfunction
    task automatic check(input logic condition,input string message);
        if (condition!==1'b1)
            $fatal(1,"mode=%s tag=%0d AR=%0d R=%0d stores=%0d: %s",mode,tag,reads,returns,stores,message);
    endtask

    always @(posedge clk) begin : monitor
        int seq, a, d;
        if (rst_n) begin
            cycle++;
            if (memory.arvalid && memory.arready) begin
                check(memory.arid===12'(reads%1024) && memory.araddr===pa(reads),"unexpected external AR");
                reads++;
            end
            if (memory.rvalid && memory.rready) returns++;
            if (memory.awvalid && memory.awready) begin
                check(expected_address.size()>0,"unexpected AW");
                seq=expected_address.pop_front();
                check(memory.awid===12'(seq%1024) && memory.awaddr===pa(seq),"external push address");
                actual_address.push_back(seq);
            end
            if (memory.wvalid && memory.wready) begin
                check(expected_data.size()>0,"unexpected W");
                seq=expected_data.pop_front();
                check(memory.wlast && memory.wstrb==='1 && memory.wdata===data(seq),"external push data");
                actual_data.push_back(seq);
            end
            if (actual_address.size() && actual_data.size()) begin
                a=actual_address.pop_front(); d=actual_data.pop_front(); stores++;
                if (a!=d) begin
                    mismatches++; first_wrong_seq=a;
                    check(a==tag+1024 && d==tag,"wrong generations paired at sink");
                    $display("EXTERNAL_ALIAS tag=%0d accepted_AW=%h data_from_PA=%h",tag,pa(a),pa(d));
                end
                bids.push_back(12'(a%1024));
            end
            if (memory.bvalid && memory.bready) begin presenting_b=0; responses_b++; end
            check(cycle<60000,"watchdog");
        end
    end
    always @(negedge clk) begin
        memory.awready=cycle%5!=1; memory.wready=cycle%7!=2;
        if (!presenting_b && bids.size()) begin memory.bid=bids.pop_front(); presenting_b=1; end
        memory.bvalid=presenting_b;
    end

    task automatic post_hint(input int seq);
        @(negedge clk);
        while (!hint_ready) @(negedge clk);
        hint_addr=pa(seq); enqueue=1;
        @(negedge clk); enqueue=0;
    endtask
    task automatic reply(input int seq,input int expected_push_addr);
        @(negedge clk);
        memory.rid=12'(seq%1024); memory.rdata=data(seq); memory.rvalid=1;
        do @(posedge clk); while (!memory.rready);
        // The registered response pipeline cannot emit AW or W on this same edge.
        if (expected_push_addr>=0) begin expected_address.push_back(expected_push_addr); expected_data.push_back(seq); end
        @(negedge clk); memory.rvalid=0;
    endtask
    task automatic pulse_clear();
        @(negedge clk); flush=1;
        @(negedge clk); flush=0;
    endtask

    initial begin
        int newer, expected_count;
        if (!$value$plusargs("MODE=%s",mode) || !$value$plusargs("TAG=%d",tag) || tag<0 || tag>=1024)
            $fatal(1,"need MODE and TAG");
        newer=tag+1024;
        memory.rvalid=0; memory.rid='0; memory.rdata='0;
        memory.rresp=0; memory.rlast=1; memory.ruser=0; memory.bresp=0; memory.buser=0;
        repeat(5) @(negedge clk);
        rst_n=1;
        for (int seq=0; seq<newer; seq++) begin
            post_hint(seq);
            while (reads<=seq) @(negedge clk);
            if (seq!=tag) reply(seq,seq);
        end
        post_hint(newer);
        repeat(32) @(negedge clk);
        check(dut.lut_in_use && dut.hb_req_inst.active_valid && !dut.hb_req_inst.ar_pending &&
              !memory.arvalid && memory.arready && !memory.rvalid && memory.rready &&
              reads==newer && returns==reads-1,"did not stop with one genuine read outstanding");
        case (mode)
            "live_after_reuse": begin
                pulse_clear();
                while (reads==newer) @(negedge clk);
                // AXI replies for the same ID are still returned in issue order.
                reply(tag,newer);
                reply(newer,-1);
            end
            "live_before_reuse": begin
                accept_ar=0;
                pulse_clear();
                reply(tag,-1);
                accept_ar=1;
                while (reads==newer) @(negedge clk);
                reply(newer,newer);
            end
            "drain_then_clear": begin
                accept_ar=0;
                reply(tag,tag);
                check(returns==reads,"clear would have discarded an outstanding transaction");
                pulse_clear();
                accept_ar=1;
                while (reads==newer) @(negedge clk);
                reply(newer,newer);
            end
            default: $fatal(1,"unknown recovery mode");
        endcase
        expected_count=mode=="drain_then_clear" ? newer+1 : newer;
        while (responses_b<expected_count) @(negedge clk);
        repeat(12) @(negedge clk);
        check(reads==newer+1 && returns==reads && stores==expected_count && responses_b==stores &&
              writes_count==64'(stores) && expected_address.size()==0 && expected_data.size()==0 &&
              actual_address.size()==0 && actual_data.size()==0 && bids.size()==0 &&
              dut.lut_inst.id2addr_valids==='0,"incomplete port drain");
        check(mismatches==(mode=="live_after_reuse") &&
              first_wrong_seq==(mode=="live_after_reuse" ? newer : -1),"external alias classification");
        $display("EDGE_PASS clear mode=%s tag=%0d AR=%0d R=%0d external_writes=%0d B=%0d aliased_writes=%0d",
                 mode,tag,reads,returns,stores,responses_b,mismatches);
        $finish;
    end
endmodule
