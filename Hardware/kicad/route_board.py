"""Autoroute what gen_board.py left unrouted, with Freerouting. Run with KiCad's Python, PCB editor closed:

    "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" Hardware/kicad/route_board.py --java <java.exe> --jar <freerouting.jar>
        [--in board.kicad_pcb] [--out routed.kicad_pcb] [--passes 30]

Freerouting (https://github.com/freerouting/freerouting, v2.4.1 needs Java 25) is not part of the repo.

Two passes, because the bottom layer is the ground plane and every trace on it cuts the plane:
  1. top layer only: the bottom layer is declared a power plane in the exported design, so the
     autorouter leaves it alone;
  2. both layers, for whatever pass 1 could not finish, with everything routed so far locked.
Locked tracks (gen_board.py's critical routes and breakout traces) go out as fixed wiring, so the
autorouter works around them. Afterwards the supply nets are widened to 0.5 mm and the ground plane is
refilled. Check the result with KiCad's design rules check: widening can cost clearance.
"""
import re
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent
PCB = HERE / "LightCeiling" / "LightCeiling.kicad_pcb"
POWER = ("+5V", "/+5V_A", "+3V3", "/VBIAS")
WIDTH_UM = 250


def arg(name, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def lengths(board):
    out = {"F.Cu": 0.0, "B.Cu": 0.0}
    for t in board.GetTracks():
        if t.GetClass() == "PCB_TRACK":
            out[board.GetLayerName(t.GetLayer())] += pcbnew.ToMM(t.GetLength())
    return out


def autoroute(board, work, java, jar, top_only, passes):
    dsn, ses = work / "_route.dsn", work / "_route.ses"
    for t in board.GetTracks():
        t.SetLocked(True)
    assert pcbnew.ExportSpecctraDSN(board, str(dsn)), "DSN export failed"
    text = dsn.read_text(encoding="utf-8")
    text = text.replace("(width 200)", f"(width {WIDTH_UM})")
    if top_only:
        text, n = re.subn(r"(\(layer B\.Cu\s*\(type )signal", r"\1power", text)
        assert n == 1, "B.Cu layer declaration not found"
    dsn.write_text(text, encoding="utf-8")
    ses.unlink(missing_ok=True)
    cmd = [java, "-jar", jar, "-de", str(dsn), "-do", str(ses), "-mp", str(passes), "-mt", "1", "-l", "en"]
    with tempfile.TemporaryDirectory() as scratch:     # Freerouting drops its log in the working folder
        log = subprocess.run(cmd, capture_output=True, text=True, timeout=3600, cwd=scratch)
    for line in (log.stdout + log.stderr).splitlines():
        if ("Auto-routing stage completed" in line or "could not be routed" in line
                or line.strip().startswith(("Net '", "- "))):
            print("   |", re.sub(r"^\S+ \S+ INFO\s+\[\S+\]\s*", "", line.strip())[:170])
    assert ses.exists(), "Freerouting wrote no session file"
    before = len(board.GetTracks())
    assert pcbnew.ImportSpecctraSES(board, str(ses)), "SES import failed"
    for f in (dsn, ses):
        f.unlink(missing_ok=True)
    return len(board.GetTracks()) - before


def main():
    src, dst = Path(arg("--in", PCB)), Path(arg("--out", PCB))
    java, jar, passes = arg("--java"), arg("--jar"), int(arg("--passes", "30"))
    assert java and jar, "--java and --jar are required"
    if (dst.parent / f"~{dst.name}.lck").exists():
        sys.exit(f"{dst.name} is open in KiCad: close the PCB editor first")
    board = pcbnew.LoadBoard(str(src))
    fixed = {t.m_Uuid.AsString() for t in board.GetTracks()}

    print("pass 1, top layer only")
    n1 = autoroute(board, dst.parent, java, jar, True, passes)
    print(f"   {n1} track items added; top {lengths(board)['F.Cu']:.0f} mm, bottom {lengths(board)['B.Cu']:.0f} mm")
    print("pass 2, both layers, for the rest")
    n2 = autoroute(board, dst.parent, java, jar, False, passes)
    print(f"   {n2} track items added; top {lengths(board)['F.Cu']:.0f} mm, bottom {lengths(board)['B.Cu']:.0f} mm")

    widened = 0
    for t in board.GetTracks():
        if t.m_Uuid.AsString() not in fixed:
            t.SetLocked(False)                        # the autorouted tracks stay editable in KiCad
            if t.GetNetname() in POWER and t.GetClass() == "PCB_TRACK":
                t.SetWidth(pcbnew.FromMM(0.5))
                widened += 1
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(str(dst), board)

    # Widening was blind: wherever a 0.5 mm supply segment now sits too close to something, put that
    # segment back to the routed width, and ask KiCad's design rules check again until it is quiet.
    cli = r"C:\Program Files\KiCad\10.0\bin\kicad-cli.exe"
    report = dst.parent / "_route.drc.json"
    narrowed = 0
    for _ in range(6):
        subprocess.run([cli, "pcb", "drc", "--format", "json", "--severity-error", "-o", str(report), str(dst)],
                       capture_output=True)
        bad = {i["uuid"] for v in json.loads(report.read_text(encoding="utf-8")).get("violations", [])
               if v["type"] in ("clearance", "hole_clearance", "shorting_items", "tracks_crossing")
               for i in v["items"]}
        tracks = [t for t in board.GetTracks() if t.m_Uuid.AsString() in bad and t.m_Uuid.AsString() not in fixed
                  and t.GetClass() == "PCB_TRACK" and t.GetWidth() > pcbnew.FromMM(WIDTH_UM / 1000)]
        if not tracks:
            break
        for t in tracks:
            t.SetWidth(pcbnew.FromMM(WIDTH_UM / 1000))
        narrowed += len(tracks)
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
        pcbnew.SaveBoard(str(dst), board)
    report.unlink(missing_ok=True)
    vias = sum(1 for t in board.GetTracks() if t.GetClass() == "PCB_VIA")
    print(f"wrote {dst}: {n1 + n2} autorouted track items, {vias} vias, "
          f"{widened - narrowed} supply segments at 0.5 mm ({narrowed} kept at {WIDTH_UM / 1000} mm for clearance)")


if __name__ == "__main__":
    main()
