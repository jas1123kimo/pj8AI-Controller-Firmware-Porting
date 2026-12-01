"""Compare normalized controller specs and propose narrowly scoped C++ edits."""

import json
from pathlib import Path

# Each known spec field has a source symbol and a reason to inspect it.
IMPACT = {
    "registers.dma_length": ("kDmaLength", "DMA 長度暫存器的位址改變。"),
    "registers.dma_control": ("kDmaControl", "啟動 DMA 時須寫入新的控制暫存器。"),
    "dma.length_unit": ("kLengthUnit", "DMA 描述長度的單位改變，須檢查除法與未對齊輸入。"),
    "dma.start_mask": ("kStartMask", "啟動 DMA 的控制位元改變。"),
    "ecc.engine": ("check_page", "頁面檢查可交給硬體介面，減少 CPU 的逐位運算；效能需上板量測。"),
    "irq.ack": ("kIrqStatus", "中斷清除具有副作用，須確認應清除的事件和必須保留的位元。"),
}
CONSTANTS = {
    "registers.dma_length": "kDmaLength",
    "registers.dma_control": "kDmaControl",
    "dma.start_mask": "kStartMask",
    "dma.length_unit": "kLengthUnit",
}
UNITS = {"bytes": 1, "words32": 4}
ENGINES = {"software": "software_check", "hardware": "bus.hardware_check"}


def flatten(obj, prefix=""):
    fields = {}
    for key, value in obj.items():
        if not key.isidentifier():
            raise ValueError(f"invalid spec key: {key}")
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict) and value:
            fields.update(flatten(value, path))
        else:
            fields[path] = value
    return fields


def read_spec(path):
    obj = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(obj, dict) or not isinstance(obj.get("name"), str):
        raise ValueError("spec requires a controller name")
    fields = flatten(obj)
    for key in IMPACT:
        if key not in fields:
            raise ValueError(f"missing spec field: {key}")
    for key in ("registers.dma_length", "registers.dma_control", "dma.start_mask"):
        value = fields[key]
        if type(value) is not int or not 0 <= value <= 0xffffffff:
            raise ValueError(f"{key} must be a uint32")
    addresses = [fields["registers.dma_length"], fields["registers.dma_control"], 0x30]
    if len(set(addresses)) != len(addresses) or any(a % 4 for a in addresses):
        raise ValueError("demo registers must be distinct, word-aligned addresses")
    if not fields["dma.start_mask"]:
        raise ValueError("DMA start mask must be nonzero")
    for key, choices in (("dma.length_unit", UNITS), ("ecc.engine", ENGINES),
                         ("irq.ack", ("read-to-clear", "write-one-to-clear"))):
        if not isinstance(fields[key], str) or fields[key] not in choices:
            raise ValueError(f"unsupported simulator value for {key}: {fields[key]!r}")
    return fields


def cpp_line(field, value):
    if field == "ecc.engine":
        return f"    return {ENGINES[value]}(data, size);"
    name = CONSTANTS[field]
    literal = str(UNITS[value]) if field == "dma.length_unit" else hex(value)
    return f"constexpr std::uint32_t {name} = {literal};"


def plan(old, new, source):
    original = source.splitlines(keepends=True)
    candidate = original.copy()
    changes = []
    for field in sorted((old.keys() | new.keys()) - {"name"}):
        if field in old and field in new and json.dumps(old[field], sort_keys=True) == json.dumps(new[field], sort_keys=True):
            continue
        kind = "added" if field not in old else "removed" if field not in new else "changed"
        symbol, reason = IMPACT.get(field, (None, "規格增加、移除或改變了未建模的欄位，須人工定位。"))
        sites = [i for i, line in enumerate(original, 1) if symbol and symbol in line]
        change = dict(field=field, kind=kind, before=old.get(field), after=new.get(field),
                      source="firmware/controller.cpp" if sites else None, lines=sites,
                      reason=reason, action="manual")
        if field in CONSTANTS or field == "ecc.engine":
            expected = cpp_line(field, old[field])
            matches = [i for i, line in enumerate(original) if line.rstrip("\r\n") == expected]
            if len(matches) == 1:
                index = matches[0]
                candidate[index] = cpp_line(field, new[field]) + "\n"
                change.update(action="patched", edit_line=index + 1)
            else:
                change["reason"] += " 舊版程式碼的樣式無法唯一定位。"
        changes.append(change)
    return changes, "".join(candidate)
