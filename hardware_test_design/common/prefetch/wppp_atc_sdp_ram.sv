// Synchronous simple-dual-port M20K. Callers bypass or exclude same-address
// reads and writes. Validity is maintained separately from the payload.
module wppp_atc_sdp_ram #(
    parameter int WIDTH = 84,
    parameter int DEPTH = 440
) (
    input  logic                     clk,
    input  logic                     write_enable,
    input  logic [$clog2(DEPTH)-1:0] write_address,
    input  logic [WIDTH-1:0]         write_data,
    input  logic [$clog2(DEPTH)-1:0] read_address,
    output logic [WIDTH-1:0]         read_data
);
    // Register the B address in the block. The unregistered B output then
    // exposes that slot after the same edge, as required by the wheel prefetch.
    localparam int ADDRESS_WIDTH = $clog2(DEPTH);
    localparam int PHYSICAL_DEPTH = 1 << ADDRESS_WIDTH;

    altera_syncram #(
        .intended_device_family("Agilex 7"),
        .operation_mode("DUAL_PORT"),
        .ram_block_type("M20K"),
        .width_a(WIDTH), .width_b(WIDTH),
        .widthad_a(ADDRESS_WIDTH), .widthad_b(ADDRESS_WIDTH),
        .numwords_a(PHYSICAL_DEPTH), .numwords_b(PHYSICAL_DEPTH),
        .width_byteena_a(1), .width_byteena_b(1),
        .address_reg_b("CLOCK0"),
        .outdata_reg_b("UNREGISTERED"),
        .clock_enable_input_a("BYPASS"), .clock_enable_input_b("BYPASS"),
        .clock_enable_output_b("BYPASS"),
        .read_during_write_mode_mixed_ports("DONT_CARE"),
        .power_up_uninitialized("TRUE")
    ) payload (
        .clock0(clk), .clock1(1'b1),
        .address_a(write_address), .data_a(write_data), .wren_a(write_enable),
        .address_b(read_address), .q_b(read_data),
        .data_b({WIDTH{1'b0}}), .wren_b(1'b0), .q_a(),
        .rden_a(1'b1), .rden_b(1'b1), .byteena_a(1'b1), .byteena_b(1'b1),
        .addressstall_a(1'b0), .addressstall_b(1'b0),
        .clocken0(1'b1), .clocken1(1'b1), .clocken2(1'b1), .clocken3(1'b1),
        .aclr0(1'b0), .aclr1(1'b0), .sclr(1'b0),
        .address2_a(1'b1), .address2_b(1'b1),
        .eccencbypass(1'b0), .eccencparity(8'b0), .eccstatus()
    );
endmodule
