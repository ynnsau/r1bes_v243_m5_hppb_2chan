`timescale 1ns/1ps
module read_id_replay_tb;
    bit clk, rst_n, ar, r;
    logic [9:0] arid, rid;
    logic [1:0] rresp;
    logic busy, valid, read_lut, read_error;
    logic [9:0] read_id;
    logic [63:0] push_addr;
    logic [1023:0] external_live;
    wppprefetch_pkg::wppprefetch_rw_pipe_t out_pipe;
    always #1.25 clk = !clk;
    wppp_lut lut(.axi4_mm_clk(clk),.axi4_mm_rst_n(rst_n),.flush_lut(1'b0),
        .write_lut(ar),.read_lut(read_lut),.curr_arid(arid),.curr_rid(read_id),
        .curr_araddr({48'b0,arid,6'b0}),.lut_valid(valid),.lut_in_use(busy),
        .push_page_addr_r(push_addr));
    // r is the recorded RVALID/RREADY handshake, so the replay presents accepted beats only.
    wppp_hb_resp response(.axi4_mm_clk(clk),.axi4_mm_rst_n(rst_n),.rid({2'b0,rid}),
        .rdata('0),.rresp(rresp),.rlast(1'b1),.ruser(1'b0),.rvalid(r),.rready(),
        .response_ready(1'b1),.read_error(read_error),.read_lut(read_lut),.curr_rid(read_id),
        .lut_valid(valid),.push_page_addr_r(push_addr),.hb_resp_out(out_pipe));
    initial begin
        string file_name;
        int preset, preset_zero, expected_ar, expected_r;
        int fd, n, count, req, ret, a, b, resp, flags, cycles, ar_count, r_count;
        if (!$value$plusargs("TRACE=%s",file_name)) $fatal(1,"Missing TRACE");
        fd=$fopen(file_name,"r");
        if (!fd) $fatal(1,"Cannot open %s",file_name);
        n=$fscanf(fd,"%d %d %d %d",preset,preset_zero,expected_ar,expected_r);
        if (n!=4 || preset>=1024 || preset< -1 || (preset_zero!=0 && preset_zero!=1))
            $fatal(1,"Invalid trace header");
        external_live='0;
        repeat(3) @(negedge clk);
        rst_n=1;
        // A stalled window lacks the preceding transactions. Prime only the entries
        // identified by its two readouts; other unobserved entries remain unknown on SPR4.
        if (preset>=0) begin
            @(negedge clk); ar=1; arid=10'(preset); external_live[preset]=1;
            if (preset_zero) begin @(negedge clk); arid=0; external_live[0]=1; end
            @(negedge clk); ar=0;
        end
        while (!$feof(fd)) begin
            n=$fscanf(fd,"%d %d %d %d %d %d %d",count,req,ret,a,b,resp,flags);
            if (n==-1) break;
            if (n!=7 || count<1) $fatal(1,"Malformed capture at %0d",cycles);
            repeat(count) begin
                @(negedge clk); ar=1'(req); r=1'(ret); arid=10'(a); rid=10'(b); rresp=2'(resp);
                #1ps;
                if ({busy,valid,response.stage_out_valid} !== flags[2:0] ||
                    busy !== external_live[arid] || valid !== external_live[read_id])
                    $fatal(1,"sample %0d id %0d/%0d board=%b replay=%b",cycles+1,a,b,flags[2:0],{busy,valid,response.stage_out_valid});
                if ((ar && external_live[arid]) || (r && !external_live[rid]))
                    $fatal(1,"duplicate allocation or unmatched response at %0d",cycles+1);
                if (ar) begin external_live[arid]=1; ar_count++; end
                if (r) begin external_live[rid]=0; r_count++; end
                @(posedge clk); #1ps;
                if (lut.id2addr_valids !== external_live) $fatal(1,"bad table at %0d",cycles+1);
                cycles++;
            end
        end
        $fclose(fd);
        if (cycles!=1024 || ar_count!=expected_ar || r_count!=expected_r) $fatal(1,"Incomplete capture");
        $display("EDGE_PASS replay cycles=%0d AR=%0d R=%0d modeled_live_at_end=%0d preset=%0d preset_zero=%0d",
                 cycles,ar_count,r_count,$countones(external_live),preset,preset_zero);
        $finish;
    end
endmodule
