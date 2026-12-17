"""Which eval suites to run, from what changed since each last ran.

    python3 eval/suggest.py            # from the repo root

Reads eval/RUNS.md for the last commit each suite ran on, lists the files changed from there to HEAD, and says
which suites those changes touch and why. Also lists problem entries (docs/PROBLEMS.md, docs/BUILDER_PROBLEMS.md)
whose text changed since then and that name a freedom test or replica, since a fix there should be confirmed by
the suite that found it. It only suggests: the run-eval skill asks the user before running anything.
"""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Which code each suite exercises. A suite runs the code listed; a change there can change its result.
SRC = "backend/src/rehearsal/"
SUITES = {
    "replica": {
        "what": "the builder makes 10 places from a description; checks named things, seats, plans, player tries",
        "cost": "about 10 minutes, about 10 builder sessions",
        "files": [SRC + f for f in ("agent.py", "draft.py", "trial.py", "builder.py", "mcp_tools.py", "layout.py",
                                    "catalog.py", "uses.py", "actions.py", "errands.py", "things.py", "world_map.py", "pick.py",
                                    "llm.py")]
                 + ["backend/catalog/", "eval/replica/"],
    },
    "freedom": {
        "what": "pytest on the real engine and model: can the player (and others when asked) do what a person could",
        "cost": "about 25 minutes for all tests once; 3 runs of one file about 10-20 minutes",
        "files": [SRC + f for f in ("engine.py", "actions.py", "scenes.py", "uses.py", "things.py", "errands.py",
                                    "perception.py", "world_map.py", "catalog.py", "layout.py", "state.py", "llm.py",
                                    "library.py", "memories.py", "pick.py", "storyteller.py")]
                 + ["backend/catalog/", "backend/scenarios/thanksgiving.json", "backend/scenarios/roommates.json",
                    "eval/freedom/"],
    },
    "replay": {
        "what": "real moments (The Rehearsal s1e1): rebuild, play the real lines, judge the reactions",
        "cost": "slow and costly: about 100-150 model calls per moment; run one moment, not the episode",
        "files": [SRC + f for f in ("scenes.py", "engine.py", "perception.py", "library.py", "state.py", "agent.py",
                                    "draft.py", "memories.py", "errands.py", "storyteller.py", "llm.py")] + ["eval/replay/"],
    },
}


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout


def last_runs() -> dict[str, tuple[str, str, str]]:
    """suite -> (commit, date, result) of its newest row in RUNS.md."""
    out = {}
    for line in (ROOT / "eval" / "RUNS.md").read_text().splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 6 and cells[1] in SUITES and re.fullmatch(r"[0-9a-f]{7,40}", cells[2]):
            out[cells[1]] = (cells[2], cells[0], cells[4])
    return out


def touches(path: str, files: list[str]) -> bool:
    if path.endswith(".md"):  # docs change no result
        return False
    return any(path == f or (f.endswith("/") and path.startswith(f)) for f in files)


def problem_entries(since: str) -> list[tuple[str, str, list[str]]]:
    """(file, entry title, freedom tests it names) for entries whose text changed since `since`."""
    out = []
    for doc in ("docs/PROBLEMS.md", "docs/BUILDER_PROBLEMS.md"):
        changed = set()
        for ln in git("diff", "-U0", f"{since}..HEAD", "--", doc).splitlines():
            if ln.startswith("+") and not ln.startswith("+++"):
                changed.add(ln[1:].strip())
        if not changed:
            continue
        text = (ROOT / doc).read_text()
        for block in re.split(r"(?m)^### ", text)[1:]:
            title, _, body = block.partition("\n")
            if any(c and c in block for c in changed):
                out.append((doc, title.strip(), sorted(set(re.findall(r"\btest_\w+", body)))
                            + (["replica"] if "replica" in body.lower() else [])))
    return out


def main() -> None:
    head = git("rev-parse", "--short", "HEAD").strip()
    dirty = [l[3:] for l in git("status", "--porcelain").splitlines() if l[3:].startswith(("backend/", "eval/")) and not l[3:].endswith(".md")]
    runs = last_runs()
    print(f"HEAD {head}" + (f"; uncommitted changes in {len(dirty)} files (runs would test those too)" if dirty else ""))
    for name, s in SUITES.items():
        if name not in runs:
            print(f"\n## {name}: never recorded in eval/RUNS.md\n  {s['what']}\n  cost: {s['cost']}")
            continue
        commit, date, result = runs[name]
        files = [f for f in git("diff", "--name-only", f"{commit}..HEAD").split() if f]
        hit = [f for f in files if touches(f, s["files"])]
        verdict = "SUGGEST" if hit else "skip"
        print(f"\n## {name}: {verdict}. Last run {date} on {commit}: {result}")
        print(f"  {s['what']}\n  cost: {s['cost']}")
        if hit:
            print(f"  {len(hit)} of {len(files)} changed files are code it runs:")
            for f in hit[:15]:
                print(f"    {f}")
            if len(hit) > 15:
                print(f"    ... and {len(hit) - 15} more")
            log = git("log", "--format=    %h %s", f"{commit}..HEAD", "--", *hit).splitlines()
            print("  commits:\n" + "\n".join(l[:110] for l in log[:10]))
        else:
            print(f"  nothing it runs changed ({len(files)} files changed in all)")
        for doc, title, names in problem_entries(commit):
            if (name == "freedom" and any(n.startswith("test_") for n in names)) or (name == "replica" and "replica" in names):
                print(f"  changed entry in {doc}: \"{title}\"" + (f" (tests: {', '.join(n for n in names if n.startswith('test_'))})" if name == "freedom" else ""))


if __name__ == "__main__":
    main()
