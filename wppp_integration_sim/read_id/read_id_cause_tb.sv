`timescale 1ns/1ps
// One controlled discrepancy per run. All endpoints, clocks and table storage are the
// released modules. Fault pins alter a single sampling edge, never a busy register.
module read_id_cause_tb;
    import wppprefetch_pkg::*;
    localparam logic [63:0] BASE = 64'h82_0000_0000;
    localparam int TOTAL = 3072;
    bit clk, rst_n, ready, enqueue, flush, return_valid, abort_input;
    logic [15:0] hint_lines;
    logic queue_ready, arvalid, ar_fire, r_fire, rready, busy, valid;
    logic [11:0] arid, rid;
    logic [9:0] read_id;
    logic [63:0] araddr, enqueue_addr, reply_addr;
    logic [511:0] rdata;
    wppprefetch_rw_pipe_t pushed;
    bit extra_set, omit_set, omit_clear, wrong_set_id;
    logic [63:0] sequence_base=BASE, blocked_pa;
    logic [9:0] sampled_alloc_id;
    string mode;
    int tag, victim, stop_at;
    assign sampled_alloc_id=wrong_set_id ? 10'(tag) : arid[9:0];

    always #1.25 clk = !clk;
    wppp_hb_req req(.axi4_mm_clk(clk), .axi4_mm_rst_n(rst_n),
        .arid(arid), .araddr(araddr), .arlen(), .arsize(), .arburst(), .arprot(), .arqos(),
        .aruser(), .arvalid(arvalid), .arcache(), .arlock(), .arregion(), .arready(ready),
        .start_address_i(BASE), .enable_prefetch_i(1'b1), .address_lower_i('0),
        .address_upper_i(34'h10000000), .enqueue_valid_i(enqueue), .enqueue_address_i(enqueue_addr),
        .enqueue_num_of_cl_i(hint_lines), .lut_in_use(busy), .abort_op(abort_input), .range_drop(),
        .write_lut(ar_fire), .hint_fifo_drop_count(), .hint_fifo_full_cycle_count(),
        .hint_fifo_full_episode_count(), .hint_fifo_ready(queue_ready));
    wppp_lut lut(.axi4_mm_clk(clk), .axi4_mm_rst_n(rst_n), .flush_lut(flush),
        .write_lut((ar_fire && !omit_set) || extra_set), .read_lut(r_fire && !omit_clear),
        .curr_arid(sampled_alloc_id), .curr_araddr(araddr), .curr_rid(read_id), .lut_in_use(busy),
        .lut_valid(valid), .push_page_addr_r(reply_addr));
    wppp_hb_resp resp(.axi4_mm_clk(clk), .axi4_mm_rst_n(rst_n), .rid(rid), .rdata(rdata),
        .rresp(2'b00), .rlast(1'b1), .ruser(1'b0), .rvalid(return_valid), .rready(rready),
        .response_ready(1'b1), .read_error(), .read_lut(r_fire), .curr_rid(read_id),
        .lut_valid(valid), .push_page_addr_r(reply_addr), .hb_resp_out(pushed));

    typedef struct packed {int seq; int due; bit duplicate;} response_t;
    response_t queue[$], held, held_zero, current;
    int expected_data[$], outstanding[1024];
    int clock_count, enqueued, reads, returns, classified, outputs, missing, wrong_address;
    int dup_matches, dup_ignored, injected_at, stall_reads, stall_live, first_difference;
    int quiet, last_return=-1;
    bit holding, injected, recovered, witnessed_stall, add_duplicate, held_after_reuse;
    bit pair_mode, hold_primary, hold_zero, add_primary, holding_zero, pair_recovery;
    bit primary_exercised, zero_exercised;
    int pair_window;
    bit [1023:0] external_live;

    function automatic logic [63:0] address(input int seq);
        return sequence_base+64*seq;
    endfunction
    function automatic logic [511:0] payload(input int seq);
        logic [63:0] marker;
        marker=64'hc001_abba_0000_0000+seq;
        return {8{marker}};
    endfunction
    task automatic check(input logic condition, input string detail);
        if (condition!==1'b1)
            $fatal(1,"mode=%s tag=%0d clock=%0d AR=%0d R=%0d: %s",
                   mode,tag,clock_count,reads,returns,detail);
    endtask

    always @(posedge clk) begin : observe
        response_t item;
        int seq, index;
        if (rst_n) begin
            clock_count++;
            if (enqueue) begin check(queue_ready,"hint offered to a full FIFO"); enqueued+=hint_lines; end
            if (ar_fire) begin
                check(arid===12'(reads%1024) && araddr===address(reads),"incorrect issue sequence");
                index=arid[9:0];
                if (outstanding[index]) begin
                    check(mode=="live_flush" && reads==stop_at && index==tag &&
                          outstanding[index]==1 && witnessed_stall,"duplicate outstanding AR");
                    held_after_reuse=1;
                end
                outstanding[index]++; external_live[index]=1;
                item.seq=reads; item.due=clock_count+6; item.duplicate=0;
                if (pair_mode && reads==1024 && hold_zero) begin
                    held_zero=item; holding_zero=1; zero_exercised=1; injected=1;
                end else if ((mode=="late_return" || mode=="live_flush" || hold_primary) &&
                             reads==victim) begin
                    primary_exercised=1;
                    held=item; holding=1; injected=1; injected_at=reads;
                end else queue.push_back(item);
                reads++;
            end
            if (r_fire) begin
                index=rid[9:0];
                if (!current.duplicate) begin
                    check(outstanding[index]>0 && index==current.seq%1024,"endpoint bookkeeping");
                    outstanding[index]--; external_live[index]=outstanding[index]!=0; returns++;
                    if (!resp.stage_out_valid) missing++;
                end else if (resp.stage_out_valid) dup_matches++; else dup_ignored++;
                if (resp.stage_out_valid) begin
                    expected_data.push_back(current.seq); classified++;
                end
                if (!injected && current.seq==victim && !current.duplicate &&
                    (mode=="duplicate_idle" || mode=="duplicate_reuse")) begin
                    held=current; held.duplicate=1; add_duplicate=1; injected=1; injected_at=reads;
                end
                last_return=current.seq;
            end
            if (pushed.push_valid) begin
                check(expected_data.size()>0,"response pipeline emitted an extra line");
                seq=expected_data.pop_front(); outputs++;
                check(pushed.push_id===12'(seq%1024) && pushed.push_data===payload(seq),
                      "response payload or ID changed");
                if (pushed.push_addr!==address(seq)) begin
                    check((mode=="live_flush" || mode=="duplicate_reuse") && seq==victim &&
                          pushed.push_addr===address(victim+1024),"unexpected response address");
                    wrong_address++;
                end
            end
            if (ar_fire || r_fire) quiet=0; else quiet++;
            if (pair_mode && !witnessed_stall) begin
                if (reads==stop_at && req.active_valid && req.active_addr_in_range &&
                    busy && valid && arid==tag && !req.ar_pending && ready && !arvalid &&
                    !return_valid && rready && read_id==0 && !resp.stage_out_valid)
                    pair_window++;
                else pair_window=0;
            end
            #1ps;
            if (lut.id2addr_valids!==external_live && !first_difference) first_difference=clock_count;
            if (!injected || (pair_mode && hold_zero && hold_primary) || mode=="control" || mode=="late_return" || mode=="idle_flush" ||
                mode=="duplicate_idle")
                check(lut.id2addr_valids===external_live,"ordinary traffic diverged");
        end
    end

    initial begin : stimulus
        int lost_expected, alias_expected;
        int length;
        bit should_stall, extra_in_gap;
        if (!$value$plusargs("MODE=%s",mode) || !$value$plusargs("TAG=%d",tag) || tag<0 || tag>=1024)
            $fatal(1,"need MODE and a ten-bit TAG");
        // For tag zero, use its first reuse; this gives the injected edge a real predecessor.
        victim=tag==0 ? 1024 : tag;
        if (mode=="wrong_index") begin
            case (tag)
                634: blocked_pa=64'h820e8abd80;
                874: blocked_pa=64'h820e8a1a00;
                49: blocked_pa=64'h820ef57300;
                959: blocked_pa=64'h820ef51700;
                default: $fatal(1,"wrong-index case needs an observed board ID");
            endcase
            sequence_base=blocked_pa-64*victim;
        end
        pair_mode=mode=="pair_late_late" || mode=="pair_late_stale" || mode=="pair_stale_late" ||
                  mode=="pair_stale_stale" || mode=="pair_extra_late" || mode=="pair_extra_stale";
        if (pair_mode) check(tag==874,"two-ID cases recreate episode one on port 1");
        hold_primary=mode=="pair_late_late" || mode=="pair_late_stale";
        hold_zero=mode=="pair_late_late" || mode=="pair_stale_late" || mode=="pair_extra_late";
        add_primary=mode=="pair_extra_late" || mode=="pair_extra_stale";
        extra_in_gap=mode=="extra_gap" || mode=="extra_boundary" || mode=="extra_abort";
        stop_at=extra_in_gap || mode=="wrong_index" ? victim : victim+1024;
        should_stall=mode=="wrong_index" || pair_mode || extra_in_gap || mode=="miss_clear" || mode=="late_return" || mode=="live_flush";
        repeat(4) @(negedge clk);
        rst_n=1;
        forever begin
            @(negedge clk);
            ready=1; return_valid=0; flush=0; extra_set=0; wrong_set_id=0; omit_set=0; omit_clear=0;
            enqueue=queue_ready && enqueued<TOTAL;
            enqueue_addr=address(enqueued);
            length=1;
            if (mode=="extra_boundary" || mode=="extra_abort") begin
                length=128;
                // Align the start of the next 128-line fragment with the target ID.
                if (mode=="extra_boundary" && enqueued<victim && enqueued+length>victim)
                    length=victim-enqueued;
                if (enqueued+length>TOTAL) length=TOTAL-enqueued;
            end
            if (mode=="wrong_index") begin
                length=64-int'((address(enqueued)>>6)&63);
                if (enqueued+length>TOTAL) length=TOTAL-enqueued;
            end
            hint_lines=16'(length);
            abort_input=mode=="extra_abort" && reads==victim && !injected;
            if ((mode=="extra_held" || mode=="extra_offer") && !injected && reads==victim) ready=0;
            if (should_stall && !recovered && reads==stop_at && quiet>=32 && (!pair_mode || pair_window>=1024)) begin
                check(req.active_valid && req.active_addr_in_range && req.lines_remaining!=0 &&
                      arid[9:0]==tag && !req.ar_pending && !arvalid && busy && rready && ready,
                      "expected the SPR4 idle-channel / busy-next-ID signature");
                if (mode=="wrong_index") begin
                    check(araddr==blocked_pa && req.lines_remaining==64-int'(blocked_pa[11:6]),
                          "stalled line and remaining lines must match the board recovery burst");
                    $display("EXACT_STALL tag=%0d PA=%h remaining=%0d",tag,araddr,req.lines_remaining);
                end
                stall_live=reads-returns;
                if (pair_mode) begin
                    check(primary_exercised && zero_exercised && lut.id2addr_valids[0] &&
                          lut.id2addr_valids[tag] && $countones(lut.id2addr_valids)==2 &&
                          stall_live==int'(hold_primary)+int'(hold_zero) &&
                          outstanding[tag]==hold_primary && outstanding[0]==hold_zero,
                          "two local busy IDs / true external outstanding count");
                    pair_recovery=1;
                end else check(stall_live==(mode=="late_return" || mode=="live_flush" ? 1 : 0) &&
                               outstanding[tag]==stall_live,"external outstanding at stall");
                stall_reads=reads; witnessed_stall=1; recovered=1;
                // Release the genuine reply, or use the diagnostic clear in the other cases.
                if (!pair_mode && mode!="late_return") flush=1;
            end
            // Drain held genuine returns before clearing any remaining stale entries.
            if (pair_recovery) begin
                ready=0;
                if (!holding && !holding_zero && reads==returns) begin
                    flush=!hold_primary || !hold_zero;
                    pair_recovery=0;
                end
            end
            if (holding_zero && pair_recovery) begin
                current=held_zero; holding_zero=0; return_valid=1;
            end else if (holding && (pair_recovery || (mode=="late_return" && witnessed_stall) ||
                            (mode=="live_flush" && held_after_reuse))) begin
                current=held; holding=0; return_valid=1;
            end else if (add_duplicate && (mode=="duplicate_idle" || reads>victim+1024)) begin
                current=held; add_duplicate=0; return_valid=1;
            end else if (queue.size() && queue[0].due<=clock_count) begin
                current=queue.pop_front(); return_valid=1;
            end
            rid=12'(current.seq%1024); rdata=payload(current.seq);
            #2ps;
            if (pair_mode) begin
                if (r_fire && current.seq==victim && !hold_primary && !add_primary) begin
                    omit_clear=1; primary_exercised=1; injected=1; injected_at=reads;
                end
                if (r_fire && current.seq==1024 && !hold_zero) begin
                    omit_clear=1; zero_exercised=1; injected=1;
                end
                if (add_primary && !primary_exercised && reads==stop_at && !arvalid && !req.active_valid) begin
                    extra_set=1; primary_exercised=1; injected=1; injected_at=reads;
                end
            end else if (!injected) begin
                if ((mode=="extra_gap" || mode=="extra_boundary") && reads==victim && !arvalid &&
                    !req.active_valid) extra_set=1;
                if (mode=="extra_abort" && reads==victim && req.active_valid && !arvalid && abort_input)
                    extra_set=1;
                if (mode=="extra_offer" && reads==victim && arvalid && !ready && !req.ar_pending)
                    extra_set=1;
                if (mode=="extra_held" && reads==victim && arvalid && !ready && req.ar_pending) extra_set=1;
                if (mode=="wrong_index" && reads==victim-1 && ar_fire) begin
                    check(!busy && !lut.id2addr_valids[tag] && req.lines_remaining>1 &&
                          araddr+64==blocked_pa,"both candidate IDs must be free inside a page");
                    wrong_set_id=1;
                end
                if (mode=="miss_set" && ar_fire && reads==victim) omit_set=1;
                if (mode=="miss_clear" && r_fire && current.seq==victim) omit_clear=1;
                if (mode=="flush_at_ar" && ar_fire && reads==victim) flush=1;
                // Stop offering hints ahead of time and let all outstanding traffic drain.
                if (mode=="idle_flush" && enqueued==victim && reads==victim && returns==victim &&
                    quiet>=8) flush=1;
                if (extra_set || wrong_set_id || omit_set || omit_clear || flush) begin injected=1; injected_at=reads; end
            end
            if (mode=="idle_flush" && !injected && enqueued>=victim) enqueue=0;
            if (reads==TOTAL && returns==TOTAL && quiet>=12) begin
                lost_expected=(mode=="wrong_index" || mode=="miss_set" || mode=="live_flush" || mode=="duplicate_reuse") ? 1 : 0;
                // The global flush also invalidates other genuine reads that were in flight.
                if (mode=="flush_at_ar") begin
                    check(missing>0 && missing<=6,"flush at accepted AR did not drop a bounded in-flight set");
                    lost_expected=missing;
                end
                alias_expected=mode=="live_flush" || mode=="duplicate_reuse" ? 1 : 0;
                check(mode=="control" || injected,"requested stimulus was never exercised");
                check(witnessed_stall==should_stall && (!should_stall || stall_reads==stop_at),"wrong stall distance");
                check((first_difference!=0)==(mode!="control" && mode!="idle_flush" &&
                      mode!="late_return" && mode!="duplicate_idle" && !(pair_mode && hold_primary && hold_zero)),"unexpected first divergence");
                check(missing==lost_expected && wrong_address==alias_expected &&
                      dup_matches==(mode=="duplicate_reuse") && dup_ignored==(mode=="duplicate_idle"),
                      "wrong dropped/aliased/duplicate outcome");
                check(outputs==TOTAL-missing+dup_matches && outputs==classified && expected_data.size()==0 &&
                      queue.size()==0 && !holding && !holding_zero && !add_duplicate && external_live=='0 &&
                      lut.id2addr_valids==='0 && last_return==TOTAL-1,"incomplete drain");
                $display("EDGE_PASS cause mode=%s tag=%0d injected_at_AR=%0d first_divergent_clock=%0d stall=%0d AR_at_stall=%0d external_live_at_stall=%0d AR=%0d R=%0d outputs=%0d missed_genuine=%0d wrong_addr=%0d duplicates_matched=%0d duplicates_ignored=%0d two_busy_clocks=%0d",
                    mode,tag,injected_at,first_difference,witnessed_stall,stall_reads,stall_live,
                    reads,returns,outputs,missing,wrong_address,dup_matches,dup_ignored,pair_window);
                $finish;
            end
            check(clock_count<25000,"watchdog");
        end
    end
endmodule
