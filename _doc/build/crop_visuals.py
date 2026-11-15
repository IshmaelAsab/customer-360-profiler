"""Crop every data visual out of the full-page report screenshots, using each visual's position in the PBIR files.

    .venv\\Scripts\\python.exe _doc\\build\\crop_visuals.py [screens dir]       (default _doc\\build\\screens3)

Calibration: the red header band is the shape at canvas (0, 0, 1280, 56); its pixel bounding box gives the scale and
offset of the 1280 x 720 canvas inside each screenshot. Writes <dir>\\visuals\\<page>\\<visual>.png and visuals.json.
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
PAGES = ROOT / "PBIReport.Report" / "definition" / "pages"
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "screens3"
OUT = SRC / "visuals"
CHROME = {"shape", "textbox", "pageNavigator", "slicer", "actionButton"}
PAD = 4   # canvas units of margin around each crop


def calibrate(im):
    a = np.asarray(im.convert("RGB")).astype(int)
    red = (a[:, :, 0] > 200) & (a[:, :, 1] < 40) & (a[:, :, 2] < 40)
    rows = np.where(red.sum(axis=1) > a.shape[1] * 0.5)[0]       # header rows are red across most of the width
    y0, y1 = rows.min(), rows.max()
    cols = np.where(red[y0:y1 + 1].sum(axis=0) > (y1 - y0) * 0.5)[0]
    x0, x1 = cols.min(), cols.max()
    s = (x1 - x0 + 1) / 1280
    return x0, y0, s, (y1 - y0 + 1) / s


def title_of(v):
    t = v["visual"].get("visualContainerObjects", {}).get("title", [{}])[0].get("properties", {}).get("text", {})
    val = t.get("expr", {}).get("Literal", {}).get("Value", "")
    return val.strip("'").replace("''", "'")


def main():
    meta = json.loads((PAGES / "pages.json").read_text(encoding="utf-8"))
    names = {pid: json.loads((PAGES / pid / "page.json").read_text(encoding="utf-8"))["displayName"] for pid in meta["pageOrder"]}
    index = []
    for pid in meta["pageOrder"]:
        shot = SRC / f"{names[pid]}.png"
        if not shot.exists():
            print("missing", shot)
            continue
        im = Image.open(shot)
        x0, y0, s, hdr = calibrate(im)
        (OUT / pid).mkdir(parents=True, exist_ok=True)

        def cut(x, y, w, h, path):
            box = (int(x0 + (x - PAD) * s), int(y0 + (y - PAD) * s), int(x0 + (x + w + PAD) * s), int(y0 + (y + h + PAD) * s))
            box = (max(box[0], 0), max(box[1], 0), min(box[2], im.width), min(box[3], im.height))
            im.crop(box).save(path)
            return box

        cut(0, 0, 1280, 720, OUT / pid / "_page.png")
        cut(16, 96, 1248, 162, OUT / pid / "_headline_kpi.png")
        for vd in sorted((PAGES / pid / "visuals").iterdir()):
            v = json.loads((vd / "visual.json").read_text(encoding="utf-8"))
            vt = v["visual"]["visualType"]
            if vt in CHROME:
                continue
            p = v["position"]
            if p["y"] < 170 and vt == "cardVisual":       # the page KPI row is in _headline_kpi
                continue
            path = OUT / pid / f"{v['name']}.png"
            cut(p["x"], p["y"], p["width"], p["height"], path)
            index.append({"page": pid, "pageName": names[pid], "name": v["name"], "type": vt, "title": title_of(v),
                          "x": p["x"], "y": p["y"], "w": p["width"], "h": p["height"], "path": str(path.relative_to(SRC))})
        print(f"{names[pid]}: scale {s:.3f} px/unit, header height {hdr:.1f} (expect 56)")
    (SRC / "visuals.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
    print(len(index), "visual crops")


if __name__ == "__main__":
    main()
