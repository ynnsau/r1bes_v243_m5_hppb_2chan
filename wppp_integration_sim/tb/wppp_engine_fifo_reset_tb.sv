`timescale 1ns/1ps

module wppp_engine_fifo_reset_tb;
    localparam logic [63:0] BASE = 64'h82_0000_0000;
    bit clk, rst_n, hint_valid;
    logic [63:0] hint_address;
    logic hint_ready;
    logic [63:0] abort_count, ok_count;
    axi_ports bus();

    always #1.25 clk = !clk;

    wppprefetch_rw_pipeline_v2 dut (
        .axi4_mm_clk(clk), .axi4_mm_rst_n(rst_n),
        .wppp_axi_r_ch(bus.ar_req), .wppp_axi_w_ch(bus.aw_req),
        .csr_aruser('0), .csr_awuser('0), .start_address_i(BASE),
        .enable_prefetch_i(1'b1), .address_lower_i('0), .address_upper_i(34'h200000000),
        .enqueue_valid_i(hint_valid), .enqueue_address_i(hint_address), .enqueue_num_of_cl_i(16'd1),
        .clst_d1_tvalid(1'b0), .clst_d1_tdata('0), .csr_flush_lut(1'b0),
        .addr_seen(1'b0), .abort_op(1'b0), .frvalid(1'b1), .frdata(1'b1),
        .hint_fifo_ready(hint_ready), .prefetch_abt_cnt(abort_count), .prefetch_ok_cnt(ok_count)
    );

    int cycle, reads, returns, write_addresses, write_beats;
    int hint_cycle, read_cycle, return_cycle, aw_cycle, w_cycle;
    logic [11:0] last_id;
    logic [63:0] read_address, write_address;
    logic [511:0] write_data;

    always @(posedge clk) begin
        cycle++;
        if (!rst_n) begin
            reads = 0;
            returns = 0;
            write_addresses = 0;
            write_beats = 0;
        end else begin
            if (hint_valid && hint_ready) hint_cycle = cycle;
            if (bus.arvalid && bus.arready) begin
                reads++;
                read_cycle = cycle;
                last_id = bus.arid;
                read_address = bus.araddr;
            end
            if (bus.rvalid && bus.rready) begin
                returns++;
                return_cycle = cycle;
            end
            if (bus.awvalid && bus.awready) begin
                write_addresses++;
                aw_cycle = cycle;
                write_address = bus.awaddr;
            end
            if (bus.wvalid && bus.wready) begin
                write_beats++;
                w_cycle = cycle;
                write_data = bus.wdata;
            end
        end
    end

    task automatic send_hint(input logic [63:0] address);
        if (hint_ready !== 1'b1) $fatal(1, "Engine rejected test hint");
        hint_address = address;
        hint_valid = 1;
        @(negedge clk);
        hint_valid = 0;
        repeat (12) @(negedge clk);
    endtask

    task automatic return_line(input logic [63:0] address);
        if (bus.rready !== 1'b1) $fatal(1, "Response FIFO stalled at %h", address);
        bus.rid = last_id;
        bus.rdata = {8{address}};
        bus.rvalid = 1;
        @(negedge clk);
        bus.rvalid = 0;
        repeat (12) @(negedge clk);
    endtask

    task automatic reset_engine();
        rst_n = 0;
        repeat (3) @(negedge clk);
        if (hint_ready !== 1'b0 || bus.rready !== 1'b0)
            $fatal(1, "FIFO accepted work during reset");
        bus.arready = 1;
        bus.awready = 1;
        bus.wready = 1;
        rst_n = 1;
        @(negedge clk);
        if (hint_ready !== 1'b1 || bus.rready !== 1'b1 || dut.hb_req_inst.queue_empty !== 1'b1)
            $fatal(1, "FIFO failed to become ready on the first clock after reset");
        repeat (20) @(negedge clk);
        if (reads != 0 || write_addresses != 0 || write_beats != 0)
            $fatal(1, "Pre-reset AXI work escaped AR/AW/W=%0d/%0d/%0d", reads, write_addresses, write_beats);
    endtask

    task automatic exercise_reset(input bit data_first, input logic [63:0] base);
        logic [63:0] fresh;
        fresh = base + 'h400;
        // Leave one push partially accepted, an AR stalled, and a second hint queued.
        bus.awready = !data_first;
        bus.wready = data_first;
        send_hint(base);
        if (read_address !== base) $fatal(1, "Wrong initial AR");
        return_line(base);
        if (bus.awvalid !== data_first || bus.wvalid !== !data_first)
            $fatal(1, "Expected only the unaccepted push channel to remain valid");
        bus.arready = 0;
        send_hint(base + 'h100);
        send_hint(base + 'h200);
        if (bus.arvalid !== 1'b1 || bus.araddr !== base + 'h100 || dut.hb_req_inst.usedw !== 8'd1)
            $fatal(1, "Failed to queue both a pending and an unread hint");

        reset_engine();
        send_hint(fresh);
        if (reads != 1 || read_address !== fresh || read_cycle - hint_cycle != 3)
            $fatal(1, "Fresh hint failed AR count, address or three-cycle latency");
        return_line(fresh);
        if (returns != 1 || write_addresses != 1 || write_beats != 1 ||
            write_address !== fresh || write_data !== {8{fresh}} ||
            aw_cycle - return_cycle != 5 || w_cycle - return_cycle != 5 ||
            ok_count !== 64'd1 || abort_count !== 64'd0)
            $fatal(1, "Fresh push failed count, payload or five-cycle latency");
        $display("FIFO_RESET data_first=%b fresh=%h hint_to_AR=%0d R_to_AW=%0d R_to_W=%0d",
                 data_first, fresh, read_cycle - hint_cycle, aw_cycle - return_cycle, w_cycle - return_cycle);
    endtask

    initial begin
        bus.rvalid = 0;
        bus.rid = '0;
        bus.rlast = 1;
        bus.rresp = '0;
        bus.ruser = '0;
        bus.rdata = '0;
        bus.bvalid = 0;
        bus.bid = '0;
        bus.bresp = '0;
        bus.buser = '0;
        reset_engine();
        exercise_reset(1'b1, BASE + 'h20000);
        reset_engine();
        exercise_reset(1'b0, BASE + 'h50000);
        $display("WPPP_TEST_PASS: RUN_INT_ENGINE_FIFO_RESET");
        $finish;
    end
endmodule
