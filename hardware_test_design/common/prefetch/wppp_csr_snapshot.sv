// Hold the complete WPPP payload across the 400 -> 125 MHz boundary.
// Sum the per-engine 64-bit counters only in the CSR domain. The two ports
// in each sum, diagnostics and ATC statistics share one sampling edge.
module wppp_csr_snapshot (
    input  logic        src_clk, src_rst_n, dst_clk, dst_rst_n,
    input  logic [63:0] src_stats [0:25],
    input  logic [63:0] abort0, abort1, success0, success1,
    input  logic [9:0]  outstanding0, outstanding1,
    input  logic [1:0]  unmatched, credit_fault,
    output logic [63:0] dst_stats [0:26],
    output logic [63:0] abort_sum, success_sum
);
    import wppp_atc_config::*;
    logic [63:0] src [0:30], dst [0:30];
    logic [1:0] unmatched_seen, credit_fault_seen;
    // Faults persist across ATC flushes, until the AXI domain resets.
    always_ff @(posedge src_clk) begin
        if (!src_rst_n) begin
            unmatched_seen <= '0;
            credit_fault_seen <= '0;
        end else begin
            unmatched_seen <= unmatched_seen | unmatched;
            credit_fault_seen <= credit_fault_seen | credit_fault;
        end
    end
    for (genvar i=0; i<26; i++) assign src[i] = src_stats[i];
    assign src[26] = {16'h5750, 8'd1, 8'(COVERAGE_GIB), 4'(BANKS), 4'(WARM_HIT_CYCLES),
                      credit_fault_seen, unmatched_seen, outstanding1, outstanding0};
    assign src[27] = abort0;
    assign src[28] = abort1;
    assign src[29] = success0;
    assign src[30] = success1;

    wppp_stats_cdc #(.STATS_COUNT(31), .SNAPSHOT_LOG2_CYCLES(6)) snapshots (
        .src_clk, .src_rst_n, .src_stats(src), .dst_clk, .dst_rst_n, .dst_stats(dst)
    );
    for (genvar i=0; i<27; i++) assign dst_stats[i] = dst[i];
    assign abort_sum   = dst[27] + dst[28];
    assign success_sum = dst[29] + dst[30];
endmodule
