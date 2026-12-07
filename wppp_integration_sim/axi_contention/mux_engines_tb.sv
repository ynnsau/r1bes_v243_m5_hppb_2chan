`timescale 1ns/1ps
module mux_engines_tb;
    import mig_params::ACTUAL_MIG_GRP_SIZE;
    localparam int SLOTS = ACTUAL_MIG_GRP_SIZE/2;
    localparam logic [63:0] SRC = 'h100000, DST = 'h200000, HINT = 'h300000;
    int hint_lines;
    logic clk = 0, rst_n = 0, enqueue, new_pair;
    always #5 clk = ~clk;
    axi_ports hp(), wp(), ctl(), mem();
    mux_tree tree(clk, rst_n, wp, hp, ctl, mem);

    logic [63:0] src[SLOTS], dst[SLOTS], migrations, pushes;
    hot_page_push #(.MIG_GRP_SIZE(SLOTS)) migration (
        .axi4_mm_clk(clk), .axi4_mm_rst_n(rst_n), .src_addr(src), .dst_addr(dst),
        .new_addr_available(new_pair), .csr_aruser(6'h3), .csr_awuser(6'h5),
        .mig_done_cnt(migrations), .hppb_axi_r_ch(hp), .hppb_axi_w_ch(hp));
    wppprefetch_rw_pipeline_v2 prefetch (
        .axi4_mm_clk(clk), .axi4_mm_rst_n(rst_n), .wppp_axi_r_ch(wp), .wppp_axi_w_ch(wp),
        .csr_aruser('0), .csr_awuser('0), .start_address_i('0), .enable_prefetch_i(1'b1),
        .address_lower_i('0), .address_upper_i(34'h1000000), .enqueue_valid_i(enqueue),
        .enqueue_address_i(HINT), .enqueue_num_of_cl_i(16'(hint_lines)),
        .clst_d1_tvalid(1'b0), .clst_d1_tdata('0), .csr_flush_lut(1'b0),
        .addr_seen(1'b0), .abort_op(1'b0), .frvalid(1'b1), .frdata(1'b1),
        .prefetch_ok_cnt(pushes));

    typedef struct packed {logic [63:0] addr; logic [11:0] id; logic [5:0] user_bits;} request_t;
    request_t last_ar, last_aw, hp_held_ar, hp_held_aw, outstanding_w;
    bit ar_stalled, aw_stalled, ar_preempted, aw_preempted, waiting_w;
    bit saw_w_stall, saw_aw_overlap, saw_ar_overlap;
    int cycle, pages, hp_reads, hp_responses, hp_writes, wp_reads, wp_writes, wp_grants;
    logic [11:0] hp_queue[$], wp_queue[$], b_queue[$];
    bit read_seen[4096], write_seen[4096], b_seen[4096];
    string testname;
    bit stress, hp_only, always_ready, r_taken, b_taken;
    int wp_aw_grants, last_transfer;
    bit full_write;

    function automatic logic [63:0] read_addr(logic [11:0] id);
        return (id[11] ? SRC : HINT) + 64 * int'(unsigned'(id[9:0]));
    endfunction

    function automatic logic [511:0] line_data(logic [63:0] addr);
        logic [511:0] data;
        for (int i = 0; i < 8; i++) data[i*64+:64] = addr ^ (64'h1020304050607081 * (i+1));
        return data;
    endfunction

    task automatic check(input logic condition, input string message);
        if (condition !== 1'b1) $fatal(1, "cycle %0d: %s", cycle, message);
    endtask

    // Drive at falling edges. Each response is generated only from a captured
    // request. Return queues are independent so different clients can reorder.
    task automatic drive_bus;
        enqueue = !hp_only && cycle == 12;
        new_pair = cycle == 0;
        mem.arready = always_ready || stress || cycle < 6 || cycle >= 40;
        mem.awready = always_ready || (stress ? cycle >= 700 : cycle >= 140);
        mem.wready = always_ready || cycle % 7 >= 3;
        if (!mem.rvalid || r_taken) begin
            mem.rvalid = 0;
            if (wp_queue.size() && (stress || cycle >= 85)) begin
                mem.rid = wp_queue.pop_front();
                mem.rvalid = 1;
            end else if (hp_queue.size() && (stress ? hp_reads >= (always_ready ? 32 : 128) : cycle >= 15)) begin
                mem.rid = hp_queue.pop_front();
                mem.rvalid = 1;
            end
            mem.rdata = line_data(read_addr(mem.rid));
        end
        if (!mem.bvalid || b_taken) begin
            mem.bvalid = b_queue.size() > 0;
            if (mem.bvalid) mem.bid = b_queue.pop_front();
        end
    endtask

    task automatic check_stalls;
        request_t ar, aw, hp_ar, hp_aw;
        ar = {mem.araddr,mem.arid,mem.aruser};
        aw = {mem.awaddr,mem.awid,mem.awuser};
        hp_ar = {hp.araddr,hp.arid,hp.aruser};
        hp_aw = {hp.awaddr,hp.awid,hp.awuser};
        if (ar_stalled) check(mem.arvalid, "ARVALID dropped under stall");
        if (aw_stalled) check(mem.awvalid, "AWVALID dropped under stall");
        if (ar_stalled && ar !== last_ar) begin
            check(mem.arvalid && !mem.arready && wp.arvalid && hp.arvalid && !hp.arready &&
                  hp_ar === hp_held_ar && last_ar.id == (12'hc00 | hp.arid) &&
                  ar === {wp.araddr,wp.arid,wp.aruser}, "unexpected stalled AR change");
            ar_preempted = 1;
            $display("cycle %0d stalled AR: %h/%h/%h -> %h/%h/%h (addr/id/user)",cycle,
                     last_ar.addr,last_ar.id,last_ar.user_bits,ar.addr,ar.id,ar.user_bits);
        end
        if (aw_stalled && aw !== last_aw) begin
            check(mem.awvalid && !mem.awready && wp.awvalid && hp.awvalid && !hp.awready &&
                  hp_aw === hp_held_aw && last_aw.id == (12'hc00 | hp.awid) &&
                  aw === {wp.awaddr,wp.awid,wp.awuser}, "unexpected stalled AW change");
            aw_preempted = 1;
            $display("cycle %0d stalled AW: %h/%h/%h -> %h/%h/%h (addr/id/user)",cycle,
                     last_aw.addr,last_aw.id,last_aw.user_bits,aw.addr,aw.id,aw.user_bits);
        end
        saw_ar_overlap |= hp.arvalid && wp.arvalid && !mem.arready;
        saw_aw_overlap |= hp.awvalid && wp.awvalid && !mem.awready;
        last_ar = ar; last_aw = aw;
        hp_held_ar = hp_ar; hp_held_aw = hp_aw;
        ar_stalled = mem.arvalid && !mem.arready;
        aw_stalled = mem.awvalid && !mem.awready;
    endtask

    task automatic observe_bus;
        logic [11:0] id;
        r_taken = mem.rvalid && mem.rready;
        b_taken = mem.bvalid && mem.bready;
        if (r_taken || b_taken || (mem.arvalid && mem.arready) ||
            (mem.awvalid && mem.awready) || (mem.wvalid && mem.wready)) last_transfer=cycle;
        if (mem.arvalid && mem.arready) begin
            id = mem.arid;
            check(!$isunknown(id) && !read_seen[id] && mem.araddr === read_addr(id),
                  "duplicate AR or wrong source address/ID");
            read_seen[id] = 1;
            if (id[11]) begin
                check(id[10] && id[9:0] < pages*64 && hp.arvalid && hp.arready, "wrong migration AR");
                hp_reads++;
                hp_queue.push_back(id);
            end else begin
                check(id < hint_lines && wp.arvalid && wp.arready, "wrong prefetch AR");
                wp_reads++;
                if (hp.arvalid && !hp.arready) wp_grants++;
                wp_queue.push_back(id);
            end
        end
        if (mem.rvalid && mem.rready && mem.rid[11]) begin
            check(hp.rvalid && hp.rready && hp.rid == {2'b00,mem.rid[9:0]}, "wrong migration R");
            hp_responses++;
        end
        if (mem.awvalid && mem.awready) begin
            id = mem.awid;
            check(!$isunknown(id) && !waiting_w && read_seen[id] && !write_seen[id],
                  "unexpected AW or owner advanced before W");
            check(mem.awaddr === (id[11] ? read_addr(id) - SRC + DST : read_addr(id)),
                  "wrong destination address for AWID");
            check(id[11] ? (hp.awvalid && hp.awready) : (wp.awvalid && wp.awready), "wrong AW grant");
            if (!id[11] && hp.awvalid && !hp.awready) wp_aw_grants++;
            outstanding_w = {mem.awaddr,id,mem.awuser};
            waiting_w = 1;
        end
        if (mem.wvalid) begin
            id = outstanding_w.id;
            check(waiting_w && mem.wdata === line_data(read_addr(id)) &&
                  mem.wstrb === '1 && mem.wlast, "W data/strobe/last differs from accepted AW");
            if (mem.wready) begin
                check(id[11] ? (hp.wvalid && hp.wready) : (wp.wvalid && wp.wready), "wrong W owner");
                waiting_w = 0;
                write_seen[id] = 1;
                if (id[11]) hp_writes++; else wp_writes++;
                b_queue.push_back(id);
            end else saw_w_stall = 1;
        end
        if (mem.bvalid && mem.bready) begin
            id = mem.bid;
            check(write_seen[id] && !b_seen[id] &&
                  (id[11] ? hp.bvalid && hp.bready : wp.bvalid && wp.bready), "unexpected B");
            b_seen[id] = 1;
        end
    endtask

    initial begin
        if ($test$plusargs("RUN_MUX_ENGINES")) testname = "RUN_MUX_ENGINES";
        else if ($test$plusargs("RUN_MUX_READY_BOTH")) testname = "RUN_MUX_READY_BOTH";
        else if ($test$plusargs("RUN_MUX_READY_HPPB_ONLY")) testname = "RUN_MUX_READY_HPPB_ONLY";
        else if ($test$plusargs("RUN_MUX_AR_STALL")) testname = "RUN_MUX_AR_STALL";
        else if ($test$plusargs("RUN_MUX_AW_STALL")) testname = "RUN_MUX_AW_STALL";
        else if ($test$plusargs("RUN_MUX_FIFO_CREDIT_ALONE")) testname = "RUN_MUX_FIFO_CREDIT_ALONE";
        else if ($test$plusargs("RUN_MUX_FIFO_CREDIT")) testname = "RUN_MUX_FIFO_CREDIT";
        else $fatal(1,"select a mux engine case");
        always_ready = testname == "RUN_MUX_READY_BOTH" || testname == "RUN_MUX_READY_HPPB_ONLY";
        hp_only = testname == "RUN_MUX_FIFO_CREDIT_ALONE" || testname == "RUN_MUX_READY_HPPB_ONLY";
        hint_lines = always_ready ? 240 : 32;
        stress = hp_only || always_ready || testname == "RUN_MUX_FIFO_CREDIT";
        pages = stress ? 5 : 1;
        for (int i=0; i<SLOTS; i++) begin
            src[i] = i < pages ? SRC + 4096*i : 0;
            dst[i] = i < pages ? DST + 4096*i : 0;
        end
        ctl.arvalid = 0; ctl.awvalid = 0; ctl.wvalid = 0; ctl.rready = 1; ctl.bready = 1;
        enqueue = 0; new_pair = 0;
        mem.arready = 0; mem.awready = 0; mem.wready = 0;
        mem.rvalid = 0; mem.rid = 0; mem.rresp = 0; mem.ruser = 0; mem.rlast = 1;
        mem.bvalid = 0; mem.bid = 0; mem.bresp = 0; mem.buser = 0;
        repeat (6) @(negedge clk);
        rst_n = 1;
        for (cycle=0; cycle<4000; cycle++) begin
            drive_bus();
            @(posedge clk);
            if (!stress) check_stalls();
            observe_bus();
            if (!full_write && migration.fifo_wrreq && migration.fifo_full) begin
                check(stress && mem.rvalid && mem.rready && mem.rid[11:10]==2'b11 &&
                      hp.rvalid && hp.rready && hp.rlast &&
                      (hp_only || wp_reads==hint_lines), "unexpected full FIFO write");
                full_write=1;
                $display("cycle %0d accepted HPPB R #%0d RID %h: FIFO full, wrreq=1 rdreq=%b; HPPB AR=%0d W=%0d WPPP AR=%0d",
                         cycle,hp_responses,mem.rid,migration.fifo_rdreq,hp_reads,hp_writes,wp_reads);
                $display("WPPP AW grants while HPPB AW waited=%0d, always-ready=%0d",wp_aw_grants,always_ready);
                if (!always_ready) begin
                    check(!migration.fifo_rdreq && hp_writes==0 && hp_responses==257,
                          "unexpected full FIFO signature with AW held");
                    $display("WPPP_REPRODUCED: %s",testname);
                    $finish;
                    break;
                end
            end
            if (testname=="RUN_MUX_READY_BOTH" && full_write && cycle-last_transfer>=512) begin
                check(wp_aw_grants>0 && wp_reads==hint_lines && pushes==hint_lines &&
                      hp_reads==hp_responses && hp_queue.size()==0 && !mem.rvalid &&
                      !mem.bvalid && b_queue.size()==0 && !waiting_w &&
                      hp_writes<pages*64 && migrations==0, "unexpected post-overflow state");
                $display("no AXI transfers for 512 cycles: HPPB AR/R/W=%0d/%0d/%0d done=%0d; WPPP pushes=%0d",
                         hp_reads,hp_responses,hp_writes,migrations,pushes);
                $display("WPPP_REPRODUCED: %s",testname);
                $finish;
                break;
            end
            if (migrations == 1 && pushes == (hp_only ? 0 : hint_lines) && !mem.bvalid && !b_queue.size()) begin
                check(hp_reads == pages*64 && hp_responses == hp_reads && hp_writes == hp_reads &&
                      wp_reads == wp_writes && wp_reads == pushes && !waiting_w, "incomplete scoreboard");
                foreach (read_seen[i]) check(read_seen[i] == b_seen[i], "missing B");
                if (!stress) check(saw_w_stall && saw_aw_overlap && saw_ar_overlap, "missing contention");
                $display("completed: HPPB %0d lines, WPPP %0d lines; WPPP AR grants while HPPB waited=%0d",
                         hp_writes,wp_writes,wp_grants);
                if ((testname == "RUN_MUX_AR_STALL" && ar_preempted) ||
                    (testname == "RUN_MUX_AW_STALL" && aw_preempted))
                    $display("WPPP_REPRODUCED: %s",testname);
                else $display("WPPP_TEST_PASS: %s",testname);
                $finish;
                break;
            end
            @(negedge clk);
        end
        if (cycle >= 4000)
            $fatal(1,"timeout: hp AR/R/W %0d/%0d/%0d, wp AR/W %0d/%0d done/pushes %d/%d",
                   hp_reads,hp_responses,hp_writes,wp_reads,wp_writes,migrations,pushes);
    end
endmodule
