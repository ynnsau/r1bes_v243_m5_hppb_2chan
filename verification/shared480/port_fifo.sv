`timescale 1ns/1ps
module port_fifo #(parameter int PORT=0)(
    input wire clk, rst, in_valid, input wire [11:0] in_id, input wire [15:0] in_tag,
    input wire ready, output wire out_valid, output wire [11:0] out_id, output wire [15:0] out_tag,
    output wire [8:0] wp, rp, output wire [9:0] count, output wire [1:0] stage,
    output wire pop, ram_we, output wire [8:0] ram_addr);
    if (PORT == 0) fitted_fifo_0 fifo(.*);
    else fitted_fifo_1 fifo(.*);
endmodule
