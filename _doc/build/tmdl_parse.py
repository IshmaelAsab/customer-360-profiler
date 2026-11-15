"""Parse the saved TMDL of the semantic model into plain Python dictionaries for the documentation.

    from tmdl_parse import parse_model
    m = parse_model()          # {"tables": [...], "relationships": [...], "expressions": [...], "model": {...}}

Covers what the documentation needs: tables (description, columns, measures, partitions), column properties
(data type, hidden, format, sort-by, source column or DAX expression), measures (DAX, folder, format, description),
relationships and shared expressions / parameters. Run directly to write _doc\\build\\model_dictionary.json.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEF = ROOT / "PBIReport.SemanticModel" / "definition"
SKIP_BLOCKS = {"annotation", "extendedProperty", "changedProperty", "variation", "relatedColumnDetails"}


def _indent(line):
    return len(line) - len(line.lstrip("\t"))


def _name(rest):
    rest = rest.strip()
    if rest.startswith("'"):
        m = re.match(r"'((?:[^']|'')*)'(.*)", rest)
        return m.group(1).replace("''", "'"), m.group(2).strip()
    m = re.match(r"([^\s=]+)(.*)", rest)
    return m.group(1), m.group(2).strip()


def _block(lines, i, level):
    """Return the index after the block whose header is lines[i] (all following lines indented deeper or blank)."""
    j = i + 1
    while j < len(lines):
        ln = lines[j]
        if ln.strip() and _indent(ln) <= level:
            break
        j += 1
    return j


def _dedent(lines):
    body = [ln for ln in lines]
    while body and not body[-1].strip():
        body.pop()
    if not body:
        return ""
    n = min(_indent(ln) for ln in body if ln.strip())
    return "\n".join(ln[n:] if ln.strip() else "" for ln in body)


def _parse_object(lines, i, level):
    """Parse one object (header at lines[i], indent level). Returns (dict, next_index)."""
    header = lines[i].strip()
    kind, rest = header.split(" ", 1) if " " in header else (header, "")
    name, tail = _name(rest)
    obj = {"kind": kind, "name": name, "props": {}, "children": []}
    end = _block(lines, i, level)
    body = lines[i + 1:end]
    k = 0
    if tail.startswith("="):
        inline = tail[1:].strip()
        expr = []
        if inline and inline != "```":
            expr.append("\t" * (level + 2) + inline)
        while k < len(body) and (not body[k].strip() or _indent(body[k]) >= level + 2):
            expr.append(body[k])
            k += 1
        obj["expression"] = _dedent([e for e in expr if e.strip() != "```"])
    desc = []
    while k < len(body):
        ln = body[k]
        s = ln.strip()
        if not s:
            k += 1
            continue
        ind = _indent(ln)
        if s.startswith("///"):
            desc.append(s[3:].strip())
            k += 1
            continue
        first = s.split(" ", 1)[0].rstrip(":")
        if ind == level + 1 and first in ("column", "measure", "partition", "hierarchy", "calculationGroup", "level", "calculationItem"):
            child, nxt = _parse_object(body, k, level + 1)
            child["description"] = " ".join(desc)
            desc = []
            obj["children"].append(child)
            k = nxt
            continue
        if ind == level + 1 and first in SKIP_BLOCKS:
            k = _block(body, k, level + 1)
            desc = []
            continue
        if ind == level + 1:
            if re.match(r"^\w+\s*=\s*$", s) or re.match(r"^\w+\s*=", s) and ":" not in s.split("=")[0]:
                key, val = s.split("=", 1)
                k2 = _block(body, k, level + 1)
                src = ([("\t" * (level + 3)) + val.strip()] if val.strip() else []) + body[k + 1:k2]
                obj["props"][key.strip()] = _dedent(src)
                k = k2
                continue
            if ":" in s:
                key, val = s.split(":", 1)
                obj["props"][key.strip()] = val.strip()
            else:
                obj["props"][s] = True
        k += 1
    return obj, end


def _parse_file(path, top_kinds):
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    out, desc, i = [], [], 0
    while i < len(lines):
        s = lines[i].strip()
        if not s:
            i += 1
            continue
        if s.startswith("///") and _indent(lines[i]) == 0:
            desc.append(s[3:].strip())
            i += 1
            continue
        if _indent(lines[i]) == 0 and s.split(" ", 1)[0] in top_kinds:
            obj, i = _parse_object(lines, i, 0)
            obj["description"] = " ".join(desc)
            desc = []
            out.append(obj)
            continue
        desc = []
        i = _block(lines, i, 0) if _indent(lines[i]) == 0 else i + 1
    return out


def parse_model():
    tables = []
    for f in sorted((DEF / "tables").glob("*.tmdl")):
        for t in _parse_file(f, {"table"}):
            cols, meas, parts = [], [], []
            for c in t["children"]:
                p = c["props"]
                if c["kind"] == "column":
                    cols.append({"table": t["name"], "name": c["name"], "dataType": p.get("dataType", ""),
                                 "hidden": bool(p.get("isHidden")), "key": bool(p.get("isKey")),
                                 "format": p.get("formatString", ""), "sortBy": p.get("sortByColumn", "").strip("'"),
                                 "dataCategory": p.get("dataCategory", ""), "source": p.get("sourceColumn", "").strip("[]"),
                                 "expression": c.get("expression", ""), "calculated": "expression" in c,
                                 "description": c.get("description", "")})
                elif c["kind"] == "measure":
                    meas.append({"table": t["name"], "name": c["name"], "folder": p.get("displayFolder", ""),
                                 "format": p.get("formatString", ""), "hidden": bool(p.get("isHidden")),
                                 "expression": c.get("expression", ""), "description": c.get("description", "")})
                elif c["kind"] == "partition":
                    mode_src = c["name"]
                    tail = lines_tail = ""
                    parts.append({"table": t["name"], "name": c["name"], "mode": p.get("mode", ""),
                                  "source": p.get("source", ""), "expression": c.get("expression", "")})
            # partition type from header "partition X = m|calculated|entity"
            tables.append({"name": t["name"], "description": t.get("description", ""), "hidden": bool(t["props"].get("isHidden")),
                           "dataCategory": t["props"].get("dataCategory", ""), "columns": cols, "measures": meas, "partitions": parts})
    rels = []
    for r in _parse_file(DEF / "relationships.tmdl", {"relationship"}):
        p = r["props"]
        rels.append({"name": r["name"], "from": p.get("fromColumn", ""), "to": p.get("toColumn", ""),
                     "fromCardinality": p.get("fromCardinality", "many"), "toCardinality": p.get("toCardinality", "one"),
                     "crossFilter": p.get("crossFilteringBehavior", "oneDirection"), "active": p.get("isActive", "true") != "false"})
    exprs = []
    for e in _parse_file(DEF / "expressions.tmdl", {"expression"}):
        exprs.append({"name": e["name"], "description": e.get("description", ""), "expression": e.get("expression", ""),
                      "group": e["props"].get("queryGroup", ""), "parameter": "IsParameterQuery=true" in e.get("expression", "")})
    return {"tables": tables, "relationships": rels, "expressions": exprs}


def partition_kind(model_dir=DEF):
    """Map table -> partition type (m / calculated / entity) from the partition header line."""
    kinds = {}
    for f in (model_dir / "tables").glob("*.tmdl"):
        for ln in f.read_text(encoding="utf-8-sig").splitlines():
            m = re.match(r"^\tpartition .*=\s*(\w+)\s*$", ln)
            if m:
                kinds[f.stem] = m.group(1)
    return kinds


if __name__ == "__main__":
    m = parse_model()
    kinds = partition_kind()
    for t in m["tables"]:
        t["partitionKind"] = kinds.get(t["name"], "")
    out = Path(__file__).parent / "model_dictionary.json"
    out.write_text(json.dumps(m, indent=1), encoding="utf-8")
    nm = sum(len(t["measures"]) for t in m["tables"])
    nc = sum(len(t["columns"]) for t in m["tables"])
    print(f"{len(m['tables'])} tables, {nc} columns, {nm} measures, {len(m['relationships'])} relationships, {len(m['expressions'])} expressions -> {out}")
    miss = [x["name"] for t in m["tables"] for x in t["measures"] if not x["expression"]]
    print("measures without expression:", miss or "none")
    nodesc = [x["name"] for t in m["tables"] for x in t["measures"] if not x["description"]]
    print("measures without description:", len(nodesc), nodesc[:10])
