"""Compile the real candidate driver and check observable behavior against its spec."""

import os
import subprocess
from pathlib import Path

from porting import UNITS

ROOT = Path(__file__).resolve().parent


def run_probe(driver_dir, spec, binary):
    subprocess.run([os.environ.get("CXX", "c++"), "-std=c++17", "-Wall", "-Wextra",
                    "-Werror", "-pedantic", "-I", str(driver_dir),
                    str(driver_dir / "controller.cpp"), str(ROOT / "tests/probe.cpp"),
                    "-o", str(binary)], check=True)
    output = subprocess.check_output([str(binary), spec["irq.ack"]], text=True)
    dma, ecc, irq = {}, [], []
    for line in output.splitlines():
        kind, *tokens = line.split()
        values = [int(token) for token in tokens]
        if kind == "dma":
            size, accepted, *writes = values
            dma[size] = (accepted, list(zip(writes[::2], writes[1::2], strict=True)))
        elif kind == "ecc":
            ecc.append(values)
        elif kind == "irq":
            irq.append(values)
    dma_checks = {key: True for key in ("dma.length_unit", "registers.dma_length",
                                         "registers.dma_control", "dma.start_mask")}
    unit = UNITS[spec["dma.length_unit"]]
    for size in (16, 3, 0):
        accepted, writes = dma[size]
        want_dma = size > 0 and size % unit == 0
        if not want_dma:
            dma_checks["dma.length_unit"] &= accepted == 0 and not writes
            continue
        if len(writes) != 2 or accepted != 1:
            dma_checks = dict.fromkeys(dma_checks, False)
            continue
        (length_reg, length), (control_reg, mask) = writes
        dma_checks["registers.dma_length"] &= length_reg == spec["registers.dma_length"]
        dma_checks["registers.dma_control"] &= control_reg == spec["registers.dma_control"]
        dma_checks["dma.length_unit"] &= length == size // unit
        dma_checks["dma.start_mask"] &= mask == spec["dma.start_mask"]
    hw = int(spec["ecc.engine"] == "hardware")
    checks = {**dma_checks, "ecc.engine": ecc == [[1, hw], [0, 2 * hw]],
              "irq.ack": irq == [[0 if spec["irq.ack"] == "read-to-clear" else 2]]}
    return {"checks": checks, "trace": output.splitlines()}
