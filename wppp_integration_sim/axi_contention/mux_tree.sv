`timescale 1ns/1ps
// One CXL port of ed_top_wrapper_typ2. The HPPB control functions occupy
// separate read/write leaves in hardware and are grouped on one interface here.
module mux_tree(input logic clk, rst_n, axi_ports wp, hp, ctl, mem);
    axi_ports inner(), outer_in(), hp_in();
    // Both combinational muxes assign default and selected values in the same
    // evaluation. Model interconnect settling on back-going READY to filter
    // delta-cycle glitches. The 1 ps delay is within the 10 ns test clock.
    mux_wire link(inner, outer_in);
    mux_wire hp_link(hp, hp_in);
    axi_arbiter #(.ARB_BIT_POS(10)) hppb_merge(
        .axi4_mm_clk(clk), .axi4_mm_rst_n(rst_n), .axi_r_ch(inner), .axi_w_ch(inner),
        .p0_axi_r_ch(ctl), .p0_axi_w_ch(ctl), .p1_axi_r_ch(hp_in), .p1_axi_w_ch(hp_in));
    axi_arbiter #(.ARB_BIT_POS(11)) shared_merge(
        .axi4_mm_clk(clk), .axi4_mm_rst_n(rst_n), .axi_r_ch(mem), .axi_w_ch(mem),
        .p0_axi_r_ch(wp), .p0_axi_w_ch(wp), .p1_axi_r_ch(outer_in), .p1_axi_w_ch(outer_in));
endmodule

// The arbiters consume these fields and generate the other request attributes
// as constants. No clock or buffering on this link.
module mux_wire(axi_ports src, dst);
    assign {dst.arvalid,dst.araddr,dst.arid,dst.aruser} =
           {src.arvalid,src.araddr,src.arid,src.aruser};
    assign {dst.awvalid,dst.awaddr,dst.awid,dst.awuser} =
           {src.awvalid,src.awaddr,src.awid,src.awuser};
    assign {dst.wvalid,dst.wdata,dst.wstrb,dst.wlast} =
           {src.wvalid,src.wdata,src.wstrb,src.wlast};
    assign #1ps src.arready = dst.arready;
    assign #1ps src.awready = dst.awready;
    assign #1ps src.wready = dst.wready;
    assign {src.rvalid,src.rdata,src.rid,src.rresp,src.ruser,src.rlast} =
           {dst.rvalid,dst.rdata,dst.rid,dst.rresp,dst.ruser,dst.rlast};
    assign {src.bvalid,src.bid,src.bresp,src.buser} =
           {dst.bvalid,dst.bid,dst.bresp,dst.buser};
    assign dst.rready = src.rready;
    assign dst.bready = src.bready;
endmodule
