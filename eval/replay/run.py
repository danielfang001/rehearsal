"""Run the replay pipeline for one case. From the repo root:

    uv run --project backend python eval/replay/run.py s1e1                 # every stage, skipping ones already done
    uv run --project backend python eval/replay/run.py s1e1 --from build    # redo from a stage on
    uv run --project backend python eval/replay/run.py s1e1 --only judge    # just one stage
    uv run --project backend python eval/replay/run.py s1e1 --runs 5        # play each moment 5 times (default 3)

Cases are listed in eval/replay/cases.json. Everything a run makes goes in eval/replay/data/<case>/ (git ignores it).
"""

import argparse
import json
import shutil
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import stages  # noqa: E402
from stages import DATA, PASSES, Extracted, read, say, write  # noqa: E402

CASES = Path(__file__).resolve().parent / "cases.json"
CASE_STAGES = ["transcript", "extract", "photos", "describe"]
MOMENT_STAGES = ["build", "branches", "beats", "variants", "review", "play", "judge", "insights", "validate"]
ORDER = CASE_STAGES + MOMENT_STAGES


def done(stage: str, folder: Path, moment: str = "") -> bool:
    """Whether a stage's output is already there."""
    m = folder / moment
    return {
        "transcript": (folder / "transcript.txt").exists(),
        "extract": (folder / "extract.json").exists(),
        "photos": (folder / "photos").exists() and any((folder / "photos").glob("*/photos.json")),
        "describe": (folder / "photos").exists() and any((folder / "photos").glob("*/place.json")),
        "build": (m / "built" / "scenario.json").exists(),
        "branches": (m / "branches.json").exists(),
        "beats": (m / "beats.json").exists(),
        "variants": (m / "branches.json").exists() and all(
            (m / "variants" / v["id"] / "scenario.json").exists() for v in read(m / "branches.json")["variants"]),
        "review": (m / "identity.json").exists(),
        "play": (m / "runs.json").exists(),
        "validate": (m / "validate.json").exists() and (m / "insights.json").exists()
                    and (m / "validate.json").stat().st_mtime >= (m / "insights.json").stat().st_mtime,
        # insights are stale once the report is newer
        "insights": (m / "insights.json").exists() and (m / "report.json").exists()
                    and (m / "insights.json").stat().st_mtime >= (m / "report.json").stat().st_mtime,
        "judge": (m / "runs.json").exists() and all(len(r.get("judges", [])) >= PASSES for r in read(m / "runs.json")),
    }[stage]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("case")
    ap.add_argument("--from", dest="start", choices=ORDER)
    ap.add_argument("--only", help="just these stages, comma separated: " + ", ".join(ORDER))
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--moment", help="only these moments: ids, comma separated (default: every usable one)")
    a = ap.parse_args()

    case = next((c for c in json.loads(CASES.read_text()) if c["id"] == a.case), None)
    if case is None:
        print(f"no case {a.case} in {CASES}")
        return 1
    only = [x.strip() for x in a.only.split(",")] if a.only else []
    if bad := [x for x in only if x not in ORDER]:
        print(f"unknown stage: {', '.join(bad)}. Stages: {', '.join(ORDER)}")
        return 1
    folder = DATA / case["id"]
    folder.mkdir(parents=True, exist_ok=True)

    def wanted(stage: str, moment: str = "") -> bool:
        if only:
            return stage in only
        if a.start:
            return ORDER.index(stage) >= ORDER.index(a.start)
        return not done(stage, folder, moment)

    def chosen(m) -> bool:
        return m.usable and (not a.moment or m.id in a.moment.split(","))

    status = {"case": case["id"], "running": True, "stage": "", "error": ""}
    try:
        for stage in CASE_STAGES:
            if not (stage in only or (not only and (stage in ("photos", "describe") or wanted(stage)))):
                continue
            status["stage"] = stage
            write(folder / "status.json", status)
            if stage in ("transcript", "extract"):
                getattr(stages, stage)(case, folder)
                continue
            # photos and describe: only the places of the moments being replayed, and they skip places
            # already done, so a redo (--from / --only) first clears what they made before
            places = {m.place for m in Extracted.model_validate(read(folder / "extract.json")).moments if chosen(m)}
            if stage in only or (a.start and ORDER.index(stage) >= ORDER.index(a.start)):
                for pl in places:
                    pdir = folder / "photos" / stages.slug(pl)
                    if stage == "photos":
                        shutil.rmtree(pdir, ignore_errors=True)
                    else:
                        (pdir / "place.json").unlink(missing_ok=True)
            getattr(stages, stage)(case, folder, places)
        ex = Extracted.model_validate(read(folder / "extract.json"))
        for m in ex.moments:
            if not chosen(m):
                continue
            write(folder / m.id / "moment.json", m.model_dump())
            for stage in MOMENT_STAGES:
                if stage not in ("insights", "validate") and wanted(stage, m.id):
                    status["stage"] = f"{stage}: {m.id}"
                    write(folder / "status.json", status)
                    if stage == "play":
                        stages.play(case, folder, m, a.runs)
                    else:
                        getattr(stages, stage)(case, folder, m)
            if (folder / m.id / "runs.json").exists() and (folder / m.id / "branches.json").exists():
                r = stages.report(case, folder, m)
                sm = r["summary"]
                say(f"report: {m.id}: {'OK' if r['ok'] else 'NOT OK'}: {sm['believable']}/{sm['runs']} believable, "
                    f"{sm['in_character']}/{sm['runs']} in character, {sm['steered']}/{sm['variants']} variants steered, "
                    f"reached {len(sm['reached'])}/{len(sm['known'])} known reactions"
                    f"{' (the real one too)' if sm['real_reached'] else ' (not the real one)'}")
                if r["beats"]:
                    say("  beat by beat: " + "; ".join(f"{b['reaction']} crossed in {b['crossed']}/{b['tries']} tries, "
                        f"beats hit {[x['hits'] for x in b['beats']]}" for b in r["beats"]))
                for row in r["setups"]:
                    say(f"  {row['id']}: {', '.join(row['landed']) or 'no runs'}"
                        + (f" (aimed at {row['aims_at']}: {row['hits']}/{row['runs']})" if row["aims_at"] else ""))
                # after the report, which it reads
                if wanted("insights", m.id) and all(r.get("judge") for r in read(folder / m.id / "runs.json")):
                    status["stage"] = f"insights: {m.id}"
                    write(folder / "status.json", status)
                    stages.insights(case, folder, m)
                if wanted("validate", m.id) and (folder / m.id / "insights.json").exists():
                    status["stage"] = f"validate: {m.id}"
                    write(folder / "status.json", status)
                    stages.validate(case, folder, m)
    except Exception as e:
        traceback.print_exc()
        status["error"] = f"{status['stage']}: {e}"
        return 1
    finally:
        status["running"] = False
        write(folder / "status.json", status)
    return 0


if __name__ == "__main__":
    sys.exit(main())
