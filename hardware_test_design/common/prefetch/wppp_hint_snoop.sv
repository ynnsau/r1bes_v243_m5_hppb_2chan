module wppp_hint_snoop #(
    // The CMD-P production format is {VA[47:0], count[15:0]}.
    // PACKED_HINT_FORMAT retains the earlier {6'b0, count[15:0], VA[47:6]}
    // experiment for explicit compatibility builds.
    // Legacy mode exists only for the pre-translation integration regression,
    // whose stimulus is {count[13:0], direct_PA[49:0]}.
    parameter bit LEGACY_HINT_FORMAT = 1'b0,
    parameter int MAX_HINT_CACHELINES = 65535,
    parameter bit PACKED_HINT_FORMAT = 1'b0
) (
    input  logic         clk,
    input  logic         rst_n,

    input  logic         host_awvalid,
    input  logic         host_awready,
    input  logic         host_wvalid,
    input  logic         host_wready,
    input  logic [51:0]  host_awaddr,
    input  logic [511:0] host_wdata,
    input  logic [63:0]  hint_mech_addr,

    output logic         hint_enq_sel,
    output logic [63:0]  hint_enq_address,
    output logic [15:0]  hint_enq_num_of_cl,
    output logic         hint_enq_invalid,

    output logic [63:0] hint_line_accepted_count,
    output logic [63:0] hint_line_busy_drop_count,
    output logic [63:0] hint_line_unpaired_count,
    output logic [63:0]  hint_line_drop_count,
    output logic [63:0]  hint_line_full_cycle_count,
    output logic [63:0]  hint_line_full_episode_count
);
    logic [$clog2(512/64)-1:0] hint_mech_data_ptr;
    logic                       hint_mech_valid;
    logic [511:0]               hint_mech_data;
    logic                       wppp_sel;
    logic [63:0]                active_hint_word;
    logic [15:0]                active_hint_count;
    logic [63:0]                active_hint_address;
    logic                       active_hint_unused;
    logic                       hint_page_write;

    // Passive tap on the coupled, single-beat host memory bridge. The
    // bridge shares READY between AW and W. A held address is observable
    // for many cycles, but only a paired transfer can carry a packet.
    logic hint_aw_fire, hint_pair_fire;
    assign hint_aw_fire = hint_page_write && host_awready;
    assign hint_pair_fire = hint_aw_fire && host_wvalid && host_wready;
    assign hint_enq_sel = wppp_sel;
    assign active_hint_word =
        hint_mech_data[(hint_mech_data_ptr * 64) +: 64];
    assign active_hint_count = LEGACY_HINT_FORMAT ?
        {2'b0, active_hint_word[63:50]} :
        (PACKED_HINT_FORMAT ? active_hint_word[57:42] : active_hint_word[15:0]);
    assign active_hint_address = LEGACY_HINT_FORMAT ?
        {14'b0, active_hint_word[49:0]} :
        (PACKED_HINT_FORMAT ? {16'b0, active_hint_word[41:0], 6'b0} :
                             {16'b0, active_hint_word[63:16]});
    assign active_hint_unused = PACKED_HINT_FORMAT ?
        (active_hint_count == 0) : (active_hint_address == 0);
    assign hint_page_write = host_awvalid &&
        (hint_mech_addr[51:12] == host_awaddr[51:12]);

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            hint_mech_data_ptr <= '0;
            hint_mech_valid <= 1'b0;
            hint_mech_data <= '0;
            wppp_sel <= 1'b1;
            hint_line_drop_count <= '0;
            hint_line_accepted_count <= '0;
            hint_line_busy_drop_count <= '0;
            hint_line_unpaired_count <= '0;
            hint_line_full_cycle_count <= '0;
            hint_line_full_episode_count <= '0;
        end else begin
            if (hint_mech_valid) begin
                hint_mech_data_ptr <= hint_mech_data_ptr + 1'b1;
                wppp_sel <= ~wppp_sel;
                hint_line_full_cycle_count <=
                    hint_line_full_cycle_count + 1'b1;
            end

            if (hint_mech_data_ptr == '1) begin
                hint_mech_valid <= 1'b0;
            end

            // The configured address identifies a 4 KiB hint page. Any write
            // within that page carries eight packed 64-bit hint entries.
            // Preserve CSR 86: matching address-valid cycles while occupied.
            if (hint_page_write && hint_mech_valid)
                hint_line_drop_count <= hint_line_drop_count + 1'b1;
            if (hint_aw_fire && !hint_pair_fire)
                hint_line_unpaired_count <= hint_line_unpaired_count + 1'b1;
            if (hint_pair_fire) begin
                hint_line_accepted_count <= hint_line_accepted_count + 1'b1;
                if (!hint_mech_valid) begin
                    hint_mech_data_ptr <= '0;
                    hint_mech_valid <= 1'b1;
                    hint_mech_data <= host_wdata;
                    wppp_sel <= ~wppp_sel;
                    hint_line_full_episode_count <=
                        hint_line_full_episode_count + 1'b1;
                end else begin
                    // The eighth slot still owns the buffer on its last edge.
                    hint_line_busy_drop_count <= hint_line_busy_drop_count + 1'b1;
                end
            end
        end
    end

    always_comb begin
        hint_enq_address = '0;
        hint_enq_num_of_cl = '0;
        hint_enq_invalid = 1'b0;
        if (hint_mech_valid) begin
            if (LEGACY_HINT_FORMAT) begin
                hint_enq_address = active_hint_address;
                hint_enq_num_of_cl = active_hint_count;
            end else if (!active_hint_unused) begin
                hint_enq_invalid =
                    (active_hint_count == 0) ||
                    (active_hint_count > 16'(MAX_HINT_CACHELINES)) ||
                    (active_hint_address[5:0] != 0) ||
                    (PACKED_HINT_FORMAT && (active_hint_word[63:58] != 0));
                if (!hint_enq_invalid) begin
                    hint_enq_address = active_hint_address;
                    hint_enq_num_of_cl = active_hint_count;
                end
            end
        end
    end

    // synthesis translate_off
    initial begin
        if ((MAX_HINT_CACHELINES < 1) || (MAX_HINT_CACHELINES > 65535)) begin
            $fatal(1, "WPPP hint count limit must fit in 16 bits");
        end
        if (LEGACY_HINT_FORMAT && PACKED_HINT_FORMAT) begin
            $fatal(1, "WPPP hint compatibility formats are mutually exclusive");
        end
    end
    // synthesis translate_on
endmodule
