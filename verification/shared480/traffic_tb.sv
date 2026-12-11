`timescale 1ns/1ps
// Warm translated page fragments enter the release WPPP engine. The CCI source
// returns each accepted read exactly once. The fitted response RAM owns loss.
module traffic_port #(parameter int PORT=0)(input bit clk, output bit done);
    localparam int MAX_LINES=8192;
    localparam logic [63:0] BASE=64'h8203000000 + PORT*64'h10000000;
    axi_ports wp_axi(), hp(), ctl(), inner(), bus();
    bit rst=1, hint_valid;
    wire hint_ready;
    logic [63:0] hint_addr;
    logic [15:0] hint_len;
    wire [63:0] successes, aborts;

    wppprefetch_rw_pipeline_v2 dut(
        .axi4_mm_clk(clk), .axi4_mm_rst_n(!rst), .wppp_axi_r_ch(wp_axi.ar_req),
        .wppp_axi_w_ch(wp_axi.aw_req), .csr_aruser('0), .csr_awuser('0),
        .start_address_i(BASE), .enable_prefetch_i(1'b1), .address_lower_i('0),
        .address_upper_i(34'h10000000), .enqueue_valid_i(hint_valid),
        .enqueue_address_i(hint_addr), .enqueue_num_of_cl_i(hint_len),
        .clst_d1_tvalid('0), .clst_d1_tdata('0), .csr_flush_lut(1'b0), .addr_seen('0),
        .abort_op(1'b0), .frvalid('1), .frdata('1), .hint_fifo_ready(hint_ready),
        .hint_fifo_drop_count(), .hint_fifo_full_cycle_count(), .hint_fifo_full_episode_count(),
        .get_next_addr(), .addr_issued(), .curr_working_address(), .farvalid(), .faraddr(),
        .prefetch_rw_curr_state(), .prefetch_abt_cnt(aborts), .prefetch_ok_cnt(successes));
    axi_arbiter #(.ARB_BIT_POS(10)) hp_merge(
        .axi4_mm_clk(clk), .axi4_mm_rst_n(!rst), .axi_r_ch(inner.ar_req), .axi_w_ch(inner.aw_req),
        .p0_axi_r_ch(ctl.ar_resp), .p0_axi_w_ch(ctl.aw_resp), .p1_axi_r_ch(hp.ar_resp), .p1_axi_w_ch(hp.aw_resp));
    cxl_axi_arbiter fabric(
        .axi4_mm_clk(clk), .axi4_mm_rst_n(!rst), .axi_r_ch(bus.ar_req), .axi_w_ch(bus.aw_req),
        .p0_axi_r_ch(wp_axi.ar_resp), .p0_axi_w_ch(wp_axi.aw_resp), .p1_axi_r_ch(inner.ar_resp), .p1_axi_w_ch(inner.aw_resp));

    bit in_valid;
    bit [11:0] in_id;
    bit [15:0] in_tag;
    wire out_valid, pop, ram_we;
    wire [11:0] out_id;
    wire [15:0] out_tag;
`ifdef HYPOTHETICAL_RD_1024
    localparam int RESPONSE_DEPTH=1024;
`else
    localparam int RESPONSE_DEPTH=512;
`endif
    wire [$clog2(RESPONSE_DEPTH)-1:0] wp,rp,ram_addr;
    wire [$clog2(RESPONSE_DEPTH):0] count;
    wire [1:0] stage;
    wire ready=bus.rready;
`ifdef HYPOTHETICAL_RD_1024
    banked_fifo #(.PORT(PORT)) shim(.clk,.rst,.in_valid,.in_id,.in_tag,.ready,.out_valid,
`else
    port_fifo #(.PORT(PORT)) shim(.clk,.rst,.in_valid,.in_id,.in_tag,.ready,.out_valid,
`endif
        .out_id,.out_tag,.wp,.rp,.count,.stage,.pop,.ram_we,.ram_addr);
    assign bus.rvalid=out_valid;
    assign bus.rid=out_id;
    assign bus.rdata={32{out_tag}};
    assign bus.rresp=0;
    assign bus.rlast=1;
    assign bus.ruser=0;
    assign bus.bresp=0;
    assign bus.buser=0;

    string scenario, pattern, expect_result, wave_file, credit_policy="write";
    int goal, delay_cycles, even_extra, credit, phase;
    int next_even=0, next_odd=1;
    bit emitted[MAX_LINES];
    logic [2:0] wave[1024];
    bit [1023:0] live;
    int outstanding_seq[1024], due[MAX_LINES], receives[MAX_LINES], successor[MAX_LINES];
    int original_slot[MAX_LINES], arrival_clock[MAX_LINES], replacement_clock[MAX_LINES], replacement_count[MAX_LINES];
    int slot_seq[RESPONSE_DEPTH], slot_written[RESPONSE_DEPTH], slot_visited[RESPONSE_DEPTH], slot_popped[RESPONSE_DEPTH];
    int slot_visit_since_write[MAX_LINES], slot_pop_since_write[MAX_LINES], rp_at_replace[MAX_LINES];
    int expected_address[$], expected_tag[$], aw_ids[$];
    int cycle, hinted, ar, arrived, r, aw, w, b, retired, quiet;
    int peak_count, peak_unwritten, stalled_r, ar_while_stalled, writes_at_capacity;
    int overwrites, unmatched, stale_live, first_old=-1, first_new=-1, first_slot=-1;
    int no_write_ready, max_no_write_ready;
    int rate_clocks, rate_reads, rate_writes, reorder_count, last_arrival=-1;
    int first_ar_clock, last_retire_clock, lower_mark, upper_mark;
    int peak_pending_read, peak_writer, previous_retired;

    function automatic logic [63:0] address(input int seq);
        return BASE + seq*64;
    endfunction
    task automatic check(input logic condition, input string message);
        if (condition!==1'b1)
            $fatal(1,"%s port %0d cycle %0d AR=%0d arrived=%0d R=%0d W=%0d count=%0d: %s",
                   scenario,PORT,cycle,ar,arrived,r,w,count,message);
    endtask

    always @(posedge clk) begin : sample
        int old, tag, req, bit_id;
        if (!rst && !done) begin
            cycle++;
            check(dut.lut_inst.id2addr_valids === live,"ID allocation differs from observed AR/R");
            check(ram_we === in_valid && ram_addr === wp,"fitted RAM write pins");
            if (hint_valid) begin check(hint_ready,"hint rejected"); hinted+=hint_len; end
            if (bus.arvalid && bus.arready) begin
                if (ar==0) first_ar_clock=cycle;
                check(ar<goal && bus.arid===12'(ar%1024) && bus.araddr===address(ar) && !live[ar%1024],"bad AR allocation");
                live[ar%1024]=1;
                outstanding_seq[ar%1024]=ar;
                due[ar]=cycle+delay_cycles+((ar%2==0) ? even_extra : 0);
                ar++;
                if (bus.rvalid && !bus.rready) ar_while_stalled++;
            end
            slot_visited[rp]=cycle;
            if (pop) slot_popped[rp]=cycle;
            if (ram_we) begin
                tag=int'(in_tag);
                check(tag<ar && !emitted[tag] && in_id===12'(tag%1024),"bad CCI source response");
                emitted[tag]=1;
                if (tag<last_arrival) reorder_count++;
                last_arrival=tag;
                if (even_extra) begin
                    if (tag%2==0) next_even+=2;
                    else next_odd+=2;
                end
                old=slot_seq[ram_addr];
                if (count>=RESPONSE_DEPTH) writes_at_capacity++;
                if (old>=0 && receives[old]==0) begin
                    successor[old]=tag; original_slot[old]=ram_addr;
                    replacement_clock[old]=cycle; replacement_count[old]=count; rp_at_replace[old]=rp;
                    slot_visit_since_write[old]=int'(slot_visited[ram_addr]>=slot_written[ram_addr]);
                    slot_pop_since_write[old]=int'(slot_popped[ram_addr]>=slot_written[ram_addr]);
                    if (count>=RESPONSE_DEPTH && !slot_pop_since_write[old]) begin
                        overwrites++;
                        if (first_old<0) begin first_old=old; first_new=tag; first_slot=ram_addr; end
                    end
                end
                slot_seq[ram_addr]=tag; slot_written[ram_addr]=cycle;
                arrival_clock[tag]=cycle; arrived++;
            end
            if (bus.rvalid && !bus.rready) stalled_r++;
            if (bus.rvalid && bus.rready) begin
                tag=int'(out_tag); bit_id=int'(out_id);
                check(!$isunknown({out_tag,out_id}) && tag<ar && emitted[tag] && bit_id==tag%1024,
                      $sformatf("RAM ID/payload mismatch rid=%h tag=%h incoming_id=%h incoming_tag=%h wp=%d rp=%d stage=%d",out_id,out_tag,in_id,in_tag,wp,rp,stage));
                receives[tag]++; r++;
                if (live[bit_id]) begin
                    req=outstanding_seq[bit_id];
                    if (req!=tag) stale_live++;
                    live[bit_id]=0;
                    expected_address.push_back(req); expected_tag.push_back(tag);
                end else unmatched++;
            end
            if (bus.awvalid && bus.awready) begin
                check(expected_address.size()!=0,"extra AW"); req=expected_address.pop_front();
                check(bus.awaddr===address(req) && bus.awid===12'(req%1024),"push address/ID mismatch");
                aw_ids.push_back(req%1024); aw++;
            end
            if (bus.wvalid && bus.wready) begin
                check(expected_tag.size()!=0,"extra W"); tag=expected_tag.pop_front();
                check(bus.wdata==={32{16'(tag)}} && bus.wlast && bus.wstrb==='1,"push payload mismatch");
                w++;
            end
            if (bus.bvalid && bus.bready) begin
                check(b<retired && bus.bid===12'(aw_ids[b]),"bad B"); b++;
            end
            previous_retired=retired;
            retired=(aw<w) ? aw : w;
            if (retired!=previous_retired) begin
                last_retire_clock=cycle;
                if (retired==1024) lower_mark=cycle;
                if (retired==7168) upper_mark=cycle;
            end
            if (ar-r>peak_pending_read) peak_pending_read=ar-r;
            check(ar-r<=480, "production read limit exceeded");
            if (int'(dut.genblk1.ncp_inst.curr_fifo_size)>peak_writer)
                peak_writer=dut.genblk1.ncp_inst.curr_fifo_size;
            if (credit && credit_policy=="read") check(ar-r<=credit,"read credit exceeded");
            if (credit && credit_policy=="write") check(ar-retired<=credit,"write credit exceeded");
            check(!(dut.genblk1.ncp_inst.full && dut.genblk1.ncp_inst.filter2ncp_pipe.push_valid),"local push FIFO lost a return");
            // Measure both channels over the same interval starting at the first push.
            if (w>0 && rate_clocks<512) begin
                rate_clocks++;
                if (bus.arvalid && bus.arready) rate_reads++;
                if (bus.wvalid && bus.wready) rate_writes++;
            end
            if (ar-retired>peak_unwritten) peak_unwritten=ar-retired;
            if (int'(count)>peak_count) peak_count=count;
            if (bus.awready && bus.wready) no_write_ready=0;
            else no_write_ready++;
            if (no_write_ready>max_no_write_ready) max_no_write_ready=no_write_ready;
            if (ram_we || (bus.arvalid&&bus.arready) || (bus.rvalid&&bus.rready) ||
                (bus.wvalid&&bus.wready) || (bus.awvalid&&bus.awready) || (bus.bvalid&&bus.bready)) quiet=0;
            else quiet++;
        end
    end

    task automatic drive;
        logic [2:0] ready_pattern;
        int first_due;
        bit even_due, odd_due;
        case (pattern)
            "always": ready_pattern=3'b111;
            "read_every_third": ready_pattern={cycle%3==0,2'b11};
            "balanced": ready_pattern={cycle%3==0,{2{cycle%3!=2}}};
            "two_of_three": ready_pattern={1'b1,{2{cycle%3!=2}}};
            "half": ready_pattern={1'b1,{2{cycle%2==0}}};
            "pause37": ready_pattern={1'b1,{2{cycle<400 || cycle>=437}}};
            "stop8192": ready_pattern={1'b1,{2{cycle<1400 || cycle>=9592}}};
            "split": ready_pattern={1'b1,cycle%5!=0,cycle%7<3};
            "asymmetric": ready_pattern=(PORT==0 && cycle<8192) ? 3'b100 : 3'b111;
            "board": ready_pattern=wave[(cycle+phase)%1024];
            "board_once": ready_pattern=(cycle<1024) ? wave[(cycle+phase)%1024] : 3'b111;
            default: $fatal(1,"unknown readiness pattern %s",pattern);
        endcase
        bus.arready=ready_pattern[2];
        {bus.awready,bus.wready}=ready_pattern[1:0];
        first_due=arrived;
        if (even_extra) begin
            even_due=(next_even<ar && due[next_even]<=cycle+1);
            odd_due=(next_odd<ar && due[next_odd]<=cycle+1);
            if (even_due && odd_due)
                first_due=(due[next_even]<due[next_odd] ||
                           (due[next_even]==due[next_odd] && next_even<next_odd)) ? next_even : next_odd;
            else first_due=even_due ? next_even : next_odd;
            in_valid=even_due || odd_due;
        end else in_valid=(arrived<ar && cycle+1>=due[arrived]);
        in_id=12'(first_due%1024); in_tag=16'(first_due);
        bus.bvalid=(b<retired);
        bus.bid=(b<retired) ? 12'(aw_ids[b]) : 0;
        hint_valid=0;
        if (hint_ready && hinted<goal) begin
            hint_valid=1; hint_addr=address(hinted); hint_len=16'((goal-hinted<64) ? goal-hinted : 64);
        end
    endtask

    task automatic finish_case(input bit parked);
        int unique_r, duplicate_r, victim, newer, replacement_delivered;
        foreach (receives[i]) if (receives[i]) begin unique_r++; duplicate_r+=receives[i]-1; end
        victim=parked ? outstanding_seq[ar%1024] : -1;
        newer=parked ? successor[victim] : -1;
        replacement_delivered=(newer>=0) ? receives[newer] : 0;
        check(r==unique_r+duplicate_r && arrived==ar && aw==w && w==b &&
              expected_address.size()==0 && expected_tag.size()==0 && successes==64'(w) && !aborts,"retirement accounting");
        for (int i=0;i<ar;i++) check(emitted[i],"accepted read missing from host responses");
        check(even_extra ? reorder_count>0 : reorder_count==0,"unexpected CCI order");
        if (parked) begin
            $display("PARK_CHECK name=%s port=%0d victim=%0d successor=%0d slot=%0d count=%0d rp=%0d visits=%0d pops=%0d successor_R=%0d old_R=%0d used=%b wait=%b",
                     scenario,PORT,victim,newer,original_slot[victim],replacement_count[victim],rp_at_replace[victim],
                     slot_visit_since_write[victim],slot_pop_since_write[victim],replacement_delivered,receives[victim],
                     dut.lut_in_use,dut.hb_req_inst.debug_busy_id_cycles[7]);
            check(expect_result=="park" && ar<goal && live[ar%1024] && dut.hb_req_inst.active_addr_in_range &&
                  dut.hb_req_inst.debug_busy_id_cycles[7] && wp_axi.rready && bus.arready && !wp_axi.arvalid &&
                  writes_at_capacity>0 && ar_while_stalled>0 && arrived-unique_r>0,"missing busy-ID stop with bridge drained");
            check(newer>=0 && victim%1024==ar%1024 && receives[victim]==0 && replacement_delivered>0 &&
                  replacement_count[victim]>=512 && !slot_pop_since_write[victim],
                  "parked ID lacks physical overwrite and AXI acceptance of its replacement");
            $display("VICTIM name=%s port=%0d original_seq=%0d original_id=%0d CCI_cycle=%0d slot=%0d replacement_seq=%0d replacement_id=%0d replace_cycle=%0d count_at_replace=%0d replacement_R=%0d missing_R=%0d quiet=%0d",
                     scenario,PORT,victim,victim%1024,arrival_clock[victim],original_slot[victim],
                     newer,newer%1024,replacement_clock[victim],replacement_count[victim],replacement_delivered,receives[victim],quiet);
        end else begin
            check(expect_result=="complete" && ar==goal && unique_r==goal && w==goal && !live && !overwrites &&
                  !duplicate_r && !unmatched && !stale_live,"control failed to drain exactly once");
            if (credit && credit_policy=="write") check(peak_unwritten<=credit,"outstanding write budget exceeded");
            if (credit && credit_policy=="read") check(peak_pending_read<=credit,"outstanding read budget exceeded");
        end
        $display("RATE name=%s port=%0d clocks=%0d AR=%0d W=%0d reordered=%0d",scenario,PORT,rate_clocks,rate_reads,rate_writes,reorder_count);
        $display("BAND name=%s port=%0d mode=%s budget=%0d first_ar=%0d last_retire=%0d lower_mark=%0d upper_mark=%0d peak_pending=%0d peak_writer=%0d",
                 scenario,PORT,credit_policy,credit,first_ar_clock,last_retire_clock,lower_mark,upper_mark,peak_pending_read,peak_writer);
        $display("RESULT name=%s port=%0d goal=%0d latency=%0d parked=%0d AR=%0d CCI=%0d AXI_R=%0d unique_R=%0d missing_R=%0d duplicate_R=%0d unmatched_R=%0d stale_live=%0d W=%0d peak_count=%0d full_writes=%0d witnessed_overwrites=%0d first_old=%0d first_new=%0d first_slot=%0d parked_id=%0d peak_unwritten=%0d r_stall=%0d ar_on_r_stall=%0d max_write_not_ready=%0d cycles=%0d",
                 scenario,PORT,goal,delay_cycles,parked,ar,arrived,r,unique_r,arrived-unique_r,duplicate_r,unmatched,stale_live,w,
                 peak_count,writes_at_capacity,overwrites,first_old,first_new,first_slot,parked ? ar%1024 : -1,
                 peak_unwritten,stalled_r,ar_while_stalled,max_no_write_ready,cycle);
        done=1;
    endtask
    initial begin
        check($value$plusargs("NAME=%s",scenario) && $value$plusargs("PATTERN=%s",pattern) &&
              $value$plusargs("GOAL=%d",goal) && $value$plusargs("DELAY=%d",delay_cycles) &&
              $value$plusargs("CREDIT=%d",credit) && $value$plusargs("PHASE=%d",phase) &&
              $value$plusargs("EXPECT=%s",expect_result),"incomplete scenario");
        check(goal>0 && goal<=MAX_LINES && delay_cycles>0,"invalid length or latency");
        void'($value$plusargs("EVEN_EXTRA=%d",even_extra));
        void'($value$plusargs("POLICY=%s",credit_policy));
        check(credit_policy=="read" || credit_policy=="write","invalid credit policy");
        if (pattern=="board" || pattern=="board_once") begin
            check($value$plusargs("WAVE=%s",wave_file),"missing ready waveform");
            $readmemh(wave_file,wave);
        end
        foreach (slot_seq[i]) begin slot_seq[i]=-1; slot_written[i]=-1; slot_visited[i]=-1; slot_popped[i]=-1; end
        foreach (successor[i]) successor[i]=-1;
        hp.arvalid=0; hp.awvalid=0; hp.wvalid=0; hp.rready=1; hp.bready=1;
        ctl.arvalid=0; ctl.awvalid=0; ctl.wvalid=0; ctl.rready=1; ctl.bready=1;
        hp.arid=0; hp.araddr=0; hp.aruser=0; ctl.arid=0; ctl.araddr=0; ctl.aruser=0;
        bus.arready=1; bus.awready=1; bus.wready=1; bus.bvalid=0; bus.bid=0;
        repeat (6) @(negedge clk);
        rst=0;
        while (!done && cycle<150000) begin
            @(negedge clk);
            drive();
            #0.2;
            if (quiet>=256 && arrived==ar && !count && !stage && !out_valid && !in_valid && w==aw && w==b) begin
                if (ar==goal && !live) finish_case(0);
                else if (dut.hb_req_inst.active_valid && dut.lut_in_use && bus.arready && !wp_axi.arvalid) finish_case(1);
            end
        end
        check(done,"watchdog or uncleared pipeline");
    end
endmodule

module traffic_tb;
    bit clk;
    wire a,b;
    always #1.25 clk=!clk;
    traffic_port #(.PORT(0)) port0(clk,a);
    traffic_port #(.PORT(1)) port1(clk,b);
    initial begin wait(a && b); $display("EDGE_PASS generated_traffic both_ports=2"); $finish; end
endmodule
