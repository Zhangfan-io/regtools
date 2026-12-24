#!/usr/bin/env bash
# Compile/elaborate the generated UVM 1.2 RAL package against the real
# Accellera UVM 1.2 library. No UVM stubs or vendor simplifications are used.
#
# Tries Verilator first; if Verilator cannot compile real UVM 1.2 (or is not
# installed), falls back to slang. The script fails only when neither open
# source compiler can compile/elaborate UVM 1.2 + generated RAL + harness.
#
# Usage: scripts/uvm_compile_smoke.sh <uvm-src-dir> <ral-pkg.sv> <harness.sv> <work-dir>
set -u

if [ "$#" -lt 4 ]; then
    echo "usage: $0 <uvm-src-dir> <ral-pkg.sv> <harness.sv> <work-dir>" >&2
    exit 2
fi

UVM_SRC="$1"
RAL_PKG="$2"
HARNESS="$3"
WORK="$4"
mkdir -p "$WORK"

for f in "$UVM_SRC/uvm_pkg.sv" "$UVM_SRC/uvm_macros.svh" "$RAL_PKG" "$HARNESS"; do
    if [ ! -f "$f" ]; then
        echo "missing required file: $f" >&2
        exit 2
    fi
done

RAL_DIR="$(dirname "$RAL_PKG")"
HARNESS_DIR="$(dirname "$HARNESS")"
VERILATOR_LOG="$WORK/verilator.log"
SLANG_LOG="$WORK/slang.log"

verilator_attempt() {
    if ! command -v verilator >/dev/null 2>&1; then
        echo "== Verilator not found; skipping Verilator attempt."
        return 1
    fi
    echo "== Verilator attempt: $(verilator --version 2>&1)"
    verilator --lint-only --timing -Wno-fatal \
        -I"$UVM_SRC" -I"$RAL_DIR" -I"$HARNESS_DIR" \
        --top-module ral_compile_tb \
        "$UVM_SRC/uvm_pkg.sv" "$RAL_PKG" "$HARNESS" \
        >"$VERILATOR_LOG" 2>&1
    local rc=$?
    if [ "$rc" -eq 0 ]; then
        echo "PASS: Verilator compiled and elaborated real UVM 1.2 + generated RAL + harness."
        return 0
    fi
    echo "Verilator failed (exit $rc). Log: $VERILATOR_LOG"
    echo "---- Verilator first diagnostics (full log is in the artifact) ----"
    grep -E "%Error|%Warning|Error:" "$VERILATOR_LOG" | head -n 40 || true
    echo "---- end Verilator diagnostics ----"
    return 1
}

slang_attempt() {
    local slang_bin=""
    if command -v slang >/dev/null 2>&1; then
        slang_bin="$(command -v slang)"
    else
        echo "== slang not found; skipping slang attempt."
        return 1
    fi
    echo "== slang attempt: $slang_bin $("$slang_bin" --version 2>&1 | head -n 1)"
    "$slang_bin" \
        -I"$UVM_SRC" -I"$RAL_DIR" -I"$HARNESS_DIR" \
        --timescale 1ns/1ps \
        --top ral_compile_tb \
        "$UVM_SRC/uvm_pkg.sv" "$RAL_PKG" "$HARNESS" \
        >"$SLANG_LOG" 2>&1
    local rc=$?
    if [ "$rc" -eq 0 ]; then
        echo "PASS: slang compiled and elaborated real UVM 1.2 + generated RAL + harness."
        tail -n 20 "$SLANG_LOG" || true
        return 0
    fi
    echo "slang failed (exit $rc). Log: $SLANG_LOG"
    echo "---- slang first diagnostics (full log is in the artifact) ----"
    grep -E "error:|warning:" "$SLANG_LOG" | head -n 40 || true
    echo "---- end slang diagnostics ----"
    return 1
}

if verilator_attempt; then
    exit 0
fi
echo "Verilator could not compile real UVM 1.2; trying slang fallback..."
if slang_attempt; then
    exit 0
fi

echo "FAIL: neither Verilator nor slang compiled/elaborated real UVM 1.2 + generated RAL." >&2
exit 1
