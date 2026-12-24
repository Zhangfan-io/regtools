//============================================================================
//  Compile/elaboration harness for the generated UVM 1.2 RAL package.
//
//  This is NOT a UVM simulation regression: it compiles and elaborates the
//  generated access_kinds_ral_pkg together with the real Accellera UVM 1.2
//  library (uvm_pkg.sv + uvm_macros.svh). Every generated register class,
//  register block, bus item and bus adapter is touched through the UVM
//  factory and its generated methods are called, so the real UVM 1.2 type
//  system, macros and virtual method signatures check all generated code.
//============================================================================
`timescale 1ns/1ps

module ral_compile_tb;
    import uvm_pkg::*;
    import access_kinds_ral_pkg::*;
    `include "uvm_macros.svh"

    task automatic check_generated_ral();
        access_kinds_reg_block regmodel;

        CTRL_reg   ctrl;
        IRQ_reg    irq;
        PULSE_reg  pulse;
        STATUS_reg status;
        WT_reg     wt;

        access_kinds_apb_bus_item      apb_item;
        access_kinds_apb_adapter       apb_adapter;
        access_kinds_ahb_bus_item      ahb_item;
        access_kinds_ahb_adapter       ahb_adapter;
        access_kinds_axi4lite_bus_item axi_item;
        access_kinds_axi4lite_adapter  axi_adapter;

        uvm_sequence_item bus_item;
        uvm_reg_bus_op    rw;

        // Block: factory create -> configure/build (build() creates the map,
        // registers/fields and calls lock_model()).
        regmodel = access_kinds_reg_block::type_id::create("regmodel");
        regmodel.build();

        // Every generated register class, its uvm_object_utils registration,
        // constructor and field build()/configure() path.
        ctrl = CTRL_reg::type_id::create("ctrl");
        ctrl.configure(regmodel);
        ctrl.build();
        irq = IRQ_reg::type_id::create("irq");
        irq.configure(regmodel);
        irq.build();
        pulse = PULSE_reg::type_id::create("pulse");
        pulse.configure(regmodel);
        pulse.build();
        status = STATUS_reg::type_id::create("status");
        status.configure(regmodel);
        status.build();
        wt = WT_reg::type_id::create("wt");
        wt.configure(regmodel);
        wt.build();

        rw.kind   = UVM_WRITE;
        rw.addr   = 'h10000;
        rw.data   = 'h1;
        rw.status = UVM_IS_OK;

        // APB item + adapter: reg2bus / bus2reg and item fields.
        apb_adapter = access_kinds_apb_adapter::type_id::create("apb_adapter");
        apb_item    = access_kinds_apb_bus_item::type_id::create("apb_item");
        apb_adapter.supports_byte_enable = 0;
        apb_adapter.provides_responses   = 0;
        bus_item = apb_adapter.reg2bus(rw);
        apb_adapter.bus2reg(bus_item, rw);
        apb_item.addr  = rw.addr[31:0];
        apb_item.data  = rw.data[31:0];
        apb_item.write = (rw.kind == UVM_WRITE);
        apb_item.strb  = 4'hF;

        // AHB-Lite item + adapter: reg2bus / bus2reg and item fields.
        ahb_adapter = access_kinds_ahb_adapter::type_id::create("ahb_adapter");
        ahb_item    = access_kinds_ahb_bus_item::type_id::create("ahb_item");
        ahb_adapter.supports_byte_enable = 0;
        ahb_adapter.provides_responses   = 0;
        bus_item = ahb_adapter.reg2bus(rw);
        ahb_adapter.bus2reg(bus_item, rw);
        ahb_item.addr  = rw.addr[31:0];
        ahb_item.data  = rw.data[31:0];
        ahb_item.write = (rw.kind == UVM_WRITE);
        ahb_item.size  = 3'b010;

        // AXI4-Lite item + adapter: reg2bus / bus2reg and item fields.
        axi_adapter = access_kinds_axi4lite_adapter::type_id::create("axi_adapter");
        axi_item    = access_kinds_axi4lite_bus_item::type_id::create("axi_item");
        axi_adapter.supports_byte_enable = 0;
        axi_adapter.provides_responses   = 0;
        bus_item = axi_adapter.reg2bus(rw);
        axi_adapter.bus2reg(bus_item, rw);
        axi_item.addr  = rw.addr[31:0];
        axi_item.data  = rw.data[31:0];
        axi_item.write = (rw.kind == UVM_WRITE);
        axi_item.strb  = 4'hF;

        `uvm_info("RAL_COMPILE_TB",
                  "generated UVM 1.2 RAL block, registers and APB/AHB/AXI4-Lite adapters elaborated",
                  UVM_LOW)
    endtask

    initial begin
        check_generated_ral();
        $display("RAL_COMPILE_OK");
        $finish;
    end
endmodule
