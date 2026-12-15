"""The replay pipeline, one function per stage. Each stage reads the files the stage before it wrote and writes
its own into data/<case>/, so any stage can be run again on its own. See README.md.

  transcript  fetch the episode's transcript
  extract     Claude reads it and picks out the moments worth replaying, each split into what was known before
              (for the builder), what really happened (for the checks), and the player's script
  photos      Claude searches the web for pictures of each place; the script downloads them
  describe    Claude picks the pictures that show the place (photos/<place>/chosen/), then writes the place
              down in plain words from those, for the builder
  build       the game's own builder agent builds the base setup from the "before" text and the place
              description, in a private copy of the backend. Its questions are answered from the "before" text.
  branches    Claude lists the known reactions (the real one and the show's rehearsal takes) and writes a variant
              of the situation aimed at each
  variants    the builder applies each variant to the base setup, like a user's follow-up request
  review      Claude compares the built map with the chosen photos, and the built people with the "before" text
              (what fit in a character field, what didn't); each variant's changes are split into who the person
              is and their situation
  play        the player's real lines, played through the game's engine several times per setup
  judge       each run: believable, in character, and which known reaction it's closest to (or a new one)

See DESIGN.md.
"""

import base64
import html
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from ask_claude import ask

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
DATA = Path(os.environ.get("REPLAY_DATA") or HERE / "data")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"


def say(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40] or "x"


def read(p: Path):
    return json.loads(p.read_text())


def write(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=1, ensure_ascii=False))


def fetch(url: str, limit: int = 8_000_000) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read(limit + 1)[:limit + 1]


# ================================================================ transcript

def transcript(case: dict, folder: Path) -> None:
    """Springfield! Springfield! has transcripts for most shows. No speaker names, one line per subtitle."""
    url = ("https://www.springfieldspringfield.co.uk/view_episode_scripts.php?"
           + urllib.parse.urlencode({"tv-show": case["show"], "episode": case["episode"]}))
    page = fetch(url).decode("utf-8", "ignore")
    m = re.search(r'class="scrolling-script-container">(.*?)</div>', page, re.S)
    if not m:
        raise RuntimeError(f"no transcript at {url}")
    text = html.unescape(re.sub(r"<br\s*/?>", "\n", m.group(1)))
    lines = [l.strip() for l in re.sub(r"<[^>]+>", "", text).splitlines() if l.strip()]
    (folder / "transcript.txt").write_text("\n".join(lines))
    write(folder / "source.json", {"url": url, "lines": len(lines)})
    say(f"transcript: {len(lines)} lines")


def numbered(folder: Path) -> str:
    return "\n".join(f"{i}: {l}" for i, l in enumerate((folder / "transcript.txt").read_text().splitlines(), 1))


# ================================================================ extract

class Step(BaseModel):
    kind: Literal["say", "wait", "event", "walk"]  # the player says something / waits / something happens / walks over to someone (text: their name)
    text: str  # what's said, or what happens ("the pizza arrives"); "" for a wait
    minutes: float  # for a wait; 0 otherwise
    lines: str  # transcript lines it comes from, "1013-1027"


class Check(BaseModel):
    kind: Literal["stays", "leaves", "opinion_change", "mood_change"]
    who: str  # a person's name
    of: str  # opinion_change: whose opinion it's about (a name); "" otherwise
    min: float  # change ranges; use -100 / 100 for no limit
    max: float
    why: str


class Moment(BaseModel):
    id: str
    title: str
    usable: bool
    why_not: str
    player: str  # the person rehearsing: the player in the game
    others: list[str]
    place: str  # one of the places' names
    start: str  # where everyone is just before it starts
    before: str
    before_lines: str
    outcome: str
    outcome_lines: str
    rehearsed_prediction: str
    prediction_lines: str
    script: list[Step]
    checks: list[Check]
    rubric: list[str]


class Place(BaseModel):
    name: str
    real_place: str  # what and where it really is, as exactly as the episode says ("Alligator Lounge, a bar in Brooklyn")
    from_transcript: str  # everything the transcript says about the place
    searches: list[str]  # web searches likely to find pictures of it (the real place and the show's replica)


class Extracted(BaseModel):
    episode_title: str
    summary: str
    places: list[Place]
    moments: list[Moment]


EXTRACT_SYSTEM = """You prepare test cases for a rehearsal simulator from a TV episode's transcript.

The simulator plays the people in a real situation (a confession, a confrontation, quitting) so someone can
practice it. We test it against real life: we rebuild a real moment from the episode, play the real person's
lines into the simulator, and check whether the simulated people react the way the real ones did.

The transcript has no speaker names, so work out who says what from context. Lines are numbered.

Find each real moment worth replaying: a real person (the player) says or does something hard to another real
person, and the episode shows how that person really reacted. Rehearsals with actors are NOT real outcomes,
but when the show rehearsed the same moment with an actor, write down how the actor reacted as
`rehearsed_prediction` (a human's guess made from the same information). A moment with no real outcome (it never
happened, or we don't see the reaction) gets usable=false and why_not; still list it.

For each moment:
- `before`: everything known before the moment, written in first person as the player would describe their
  situation to someone setting up the rehearsal: who they are, who the other people are, their history,
  how the others usually act (including any earlier real behaviour the episode shows), what the player fears
  or believes (even if it turns out wrong), the place and the plan. It must not contain or hint at how the
  real moment went. Be generous with detail: it's the only thing the builder gets.
- `outcome`: what really happened, concretely: what the other person said (gist and short quotes), what they
  did, whether they stayed, what happened after.
- `start`: where everyone is just before it starts.
- `script`: the player's real actions in order, at most 10 steps: `say` with the player's line shortened from the
  transcript (keep their own words and way of talking), `wait` for a real pause before they start, `event` for
  something around them that really happened in the middle (food arrives, a phone rings). Only the player's
  lines: never the other person's.
- `checks`: what must come out true, with tolerance. People have opinions of each other from -100 to 100 and a
  mood; small things move them 2-5, big news 10-20. stays / leaves for whether they walked out;
  opinion_change of the other person about the player, and mood_change, with a range around what really
  happened that still allows ordinary variation. Explain each in `why`.
- `rubric`: 3-5 short things a reader of the simulated conversation should see if it matched real life
  ("surprised, but not angry").
- Line references like "984-1113", or "" if none.

`places`: each place a moment happens in. `searches`: 3-5 web searches for pictures of it: the real place by name
and city, and the show's replica of it ("the rehearsal s1e1 bar replica", "the rehearsal kor apartment")."""


def extract(case: dict, folder: Path) -> None:
    out = ask(EXTRACT_SYSTEM, f"SHOW: {case['title']}\n\nTRANSCRIPT:\n{numbered(folder)}", Extracted, effort="high")
    write(folder / "extract.json", out.model_dump())
    for m in out.moments:
        say(f"extract: moment {m.id}: {m.title} ({'usable' if m.usable else 'not usable: ' + m.why_not})")


# ================================================================ photos

class FoundImage(BaseModel):
    url: str  # the picture itself (.jpg, .png, .webp...)
    page: str  # the page it was on
    shows: str


class Found(BaseModel):
    images: list[FoundImage]
    pages: list[str]  # pages with pictures of the place, even if you couldn't get the picture addresses


PHOTOS_SYSTEM = """You find pictures of a real place on the web, so a simulator can rebuild the place as a map.
Use WebSearch, then WebFetch the most promising pages to find the addresses of the pictures themselves.
Wanted: the inside (layout, where the bar or counters and tables are, entrances), the outside and street, and
stills of the place from the TV show if it appeared in one (including sets that copy it). Up to 15 images.
Return direct image addresses where you can, and the pages they came from. List pages with useful pictures in
`pages` too: the pictures on them are downloaded separately."""


def _image_urls(page_url: str) -> list[str]:
    """The main pictures on a page: its og:image and big <img> tags."""
    try:
        page = fetch(page_url, 3_000_000).decode("utf-8", "ignore")
    except Exception:
        return []
    found = re.findall(r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\'][^>]+content=["\']([^"\']+)', page)
    found += re.findall(r'<img[^>]+src=["\']([^"\']+\.(?:jpe?g|png|webp)[^"\']*)', page, re.I)
    out = []
    for u in found:
        u = urllib.parse.urljoin(page_url, html.unescape(u))
        if not re.search(r"logo|icon|sprite|avatar|badge|pixel|1x1", u, re.I) and u not in out:
            out.append(u)
    return out[:5]


def _kind(data: bytes) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return ""


def photos(case: dict, folder: Path, places: set[str] | None = None) -> None:
    """places: only these (by name); default every place in the episode."""
    ex = Extracted.model_validate(read(folder / "extract.json"))
    for place in ex.places:
        if places is not None and place.name not in places:
            continue
        pdir = folder / "photos" / slug(place.name)
        if (pdir / "photos.json").exists():
            continue
        pdir.mkdir(parents=True, exist_ok=True)
        say(f"photos: searching for {place.name}")
        found = ask(PHOTOS_SYSTEM, f"PLACE: {place.real_place}\nSHOW: {case['title']}\nWHAT THE EPISODE SAYS: "
                    f"{place.from_transcript}\nSEARCHES TO START WITH:\n- " + "\n- ".join(place.searches),
                    Found, tools=["WebSearch", "WebFetch"], effort="medium")
        wanted = [(i.url, i.page, i.shows) for i in found.images]
        for page in found.pages + [i.page for i in found.images]:
            wanted += [(u, page, "") for u in _image_urls(page)]
        kept, seen = [], set()
        for url, page, shows in wanted:
            if url in seen or len(kept) >= 20:
                continue
            seen.add(url)
            try:
                data = fetch(url)
            except Exception:
                continue
            kind = _kind(data)
            if not kind or len(data) < 15_000 or len(data) > 8_000_000:  # not a picture, an icon, or huge
                continue
            name = f"{len(kept) + 1:02d}.{kind}"
            (pdir / name).write_bytes(data)
            kept.append({"file": name, "url": url, "page": page, "shows": shows})
        write(pdir / "photos.json", kept)
        say(f"photos: {len(kept)} pictures of {place.name}")


# ================================================================ describe: choose the pictures, then write the place down

class PhotoNote(BaseModel):
    file: str
    keep: bool  # shows this place (or the show's copy of it) and helps rebuild it
    shows: str


class Chosen(BaseModel):
    photos: list[PhotoNote]


class Fact(BaseModel):
    fact: str
    source: str  # "photo 03", "transcript 432", "guess"


class PlaceText(BaseModel):
    description: str
    facts: list[Fact]


CHOOSE_SYSTEM = """You pick the pictures a map builder will use to rebuild a real place.
Read every picture file you're given (with the Read tool). Keep the ones that show this place (or the TV show's
copy of it) and help with its layout: the room, where the bar, counters, tables and seats are, the entrance, the
street outside. Drop pictures of other places, logos, people's faces with no room in view, and near-duplicates.
For each picture, say in a few words what it shows."""

DESCRIBE_SYSTEM = """You look at pictures of a real place and write it down so a map builder can rebuild it.
Read every picture file you're given (with the Read tool).

`description`: plain words for the builder, in the order you'd walk in: the outside (street, sidewalk, patio),
the entrance, then each room: its shape and rough size in meters, what's along each wall, where the tables,
seats, counters and other things are, what's between rooms (doors, open), and how loud or busy it is. Only what
matters for where people stand, sit, see and hear. Combine the pictures with what the episode says.
`facts`: each thing you state, with where it's from: a photo, a transcript line, or "guess"."""


def chosen_files(pdir: Path) -> list[str]:
    """The pictures in this place's chosen folder: the ones the rebuild uses."""
    return read(pdir / "chosen.json") if (pdir / "chosen.json").exists() else []


def set_chosen(pdir: Path, files: list[str]) -> None:
    """Fill the chosen folder (photos/<place>/chosen/) with these pictures, and nothing else."""
    files = [Path(f).name for f in files if (pdir / Path(f).name).is_file()]
    cdir = pdir / "chosen"
    shutil.rmtree(cdir, ignore_errors=True)
    cdir.mkdir(parents=True)
    for f in files:
        shutil.copy(pdir / f, cdir / f)
    write(pdir / "chosen.json", files)


def describe(case: dict, folder: Path, places: set[str] | None = None) -> None:
    """Choose the pictures (unless the chosen folder is already filled, by this stage or by hand on the page),
    then describe the place from the chosen ones only."""
    ex = Extracted.model_validate(read(folder / "extract.json"))
    for place in ex.places:
        if places is not None and place.name not in places:
            continue
        pdir = folder / "photos" / slug(place.name)
        if (pdir / "place.json").exists() or not (pdir / "photos.json").exists():
            continue
        pics = read(pdir / "photos.json")
        about = f"PLACE: {place.real_place}\nWHAT THE EPISODE SAYS: {place.from_transcript}\n\n"
        if not (pdir / "chosen.json").exists() and pics:
            say(f"describe: choosing from {len(pics)} pictures of {place.name}")
            listing = "\n".join(f"- {pdir / p['file']} (from {p['page']}){': ' + p['shows'] if p['shows'] else ''}" for p in pics)
            notes = ask(CHOOSE_SYSTEM, about + "PICTURES:\n" + listing, Chosen, tools=["Read"], dirs=[str(pdir)], effort="medium")
            for n in notes.photos:  # it sometimes gives the full path
                n.file = Path(n.file).name
            write(pdir / "notes.json", notes.model_dump()["photos"])
            set_chosen(pdir, [n.file for n in notes.photos if n.keep])
        files = chosen_files(pdir)
        say(f"describe: {place.name} from {len(files)} chosen pictures")
        listing = "\n".join(f"- {pdir / 'chosen' / f}" for f in files)
        out = ask(DESCRIBE_SYSTEM, about + f"PICTURES:\n{listing or '(none: describe it from the episode and say what you guessed)'}",
                  PlaceText, tools=["Read"] if files else [], dirs=[str(pdir / "chosen")], effort="medium")
        write(pdir / "place.json", out.model_dump())


# ================================================================ build: the base setup, and one per variant

class Answer(BaseModel):
    answer: str


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _http(url: str, body: dict | None = None, timeout: float = 60) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


class Backend:
    """A private copy of the game's backend whose saves, scenarios and character files live in `out`."""

    def __init__(self, out: Path):
        self.out = out
        for sub in ("sessions", "mine", "characters"):
            (out / sub).mkdir(parents=True, exist_ok=True)

    def __enter__(self) -> str:
        port = _free_port()
        env = dict(os.environ, REHEARSAL_BACKEND=os.environ.get("REHEARSAL_BACKEND", "cli"), REHEARSAL_PORT=str(port),
                   REHEARSAL_SESSIONS=str(self.out / "sessions"), REHEARSAL_MINE=str(self.out / "mine"),
                   REHEARSAL_CHARACTERS=str(self.out / "characters"))
        self.proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "rehearsal.server:app", "--port", str(port),
                                      "--log-level", "warning"], cwd=ROOT / "backend", env=env)
        api = f"http://127.0.0.1:{port}/api"
        for _ in range(120):
            try:
                _http(api + "/scenarios")
                return api
            except Exception:
                time.sleep(0.5)
        raise RuntimeError("the private backend didn't start")

    def __exit__(self, *exc) -> None:
        self.proc.terminate()
        self.proc.wait(timeout=10)


def _wait_builder(api: str, before: str, player: str, chat_log: list) -> dict:
    """Poll until the builder stops; answer its questions the way the player would, from the "before" text."""
    t0 = time.time()
    answered = 0
    while time.time() - t0 < 1800:
        time.sleep(2)
        st = _http(api + "/build")
        for m in st["chat"][len(chat_log):]:
            chat_log.append(m)
            say(f"  builder {m['who']}: {m['text'][:160]}")
        if st["question"] and answered < len(st["chat"]):
            a = ask(f"You are {player}. Someone is setting up a rehearsal of a moment from your life and asks you "
                    "a question. Answer in a sentence or two, as yourself, using only what's in WHAT YOU KNOW. If it "
                    "doesn't say, answer with an empty string.",
                    f"WHAT YOU KNOW:\n{before}\n\nTHEIR QUESTION: {st['question']}", Answer, effort="low")
            answered = len(st["chat"])
            _http(api + "/build/answer", {"text": a.answer})
            continue
        if not st["running"]:
            return st
    raise RuntimeError("the builder took more than 30 minutes")


def _builder(out: Path, request: str, moment: "Moment", scenario: str = "") -> None:
    """Run the builder on a request in a private backend and save the result in `out`: scenario.json, map.png,
    characters/, builder.json. scenario: start from this saved scenario (in out/mine) instead of nothing."""
    with Backend(out) as api:
        _http(api + "/build/new", {"scenario": scenario})
        _http(api + "/build/say", {"text": request})
        chat: list = []
        st = _wait_builder(api, moment.before, moment.player, chat)
        if st["problems"]:
            say(f"build: asking it to fix {len(st['problems'])} map problems")
            _http(api + "/build/say", {"text": "Fix these map problems: " + "; ".join(st["problems"])})
            st = _wait_builder(api, moment.before, moment.player, chat)
        write(out / "builder.json", {"request": request, "chat": st["chat"], "steps": st["steps"], "problems": st["problems"]})
        try:
            (out / "map.png").write_bytes(base64.b64decode(_http(api + "/build/picture")["png"]))
            _http(api + "/build/save", {})
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"the builder's scenario didn't save: {e.read().decode()[:300]}")
    saved = sorted((out / "mine").glob("*.json"), key=lambda p: p.stat().st_mtime)
    shutil.copy(saved[-1], out / "scenario.json")
    say(f"build: saved {out.relative_to(DATA)}, {len(list((out / 'characters').glob('*.json')))} character files")


def build(case: dict, folder: Path, moment: "Moment") -> None:
    """The base setup: the moment as it was, from the "before" text and the place description."""
    ex = Extracted.model_validate(read(folder / "extract.json"))
    place = next((p for p in ex.places if p.name == moment.place), ex.places[0] if ex.places else None)
    pfile = folder / "photos" / slug(place.name) / "place.json" if place else None
    ptext = read(pfile)["description"] if pfile and pfile.exists() else ""
    out = folder / moment.id / "built"
    shutil.rmtree(out, ignore_errors=True)
    request = (f"I'm {moment.player}, and I'm the player. I want to rehearse this.\n\n{moment.before}\n\n"
               f"THE PLACE (from pictures of it and from the episode):\n{ptext}\n\n"
               f"The people there: me ({moment.player}) and {', '.join(moment.others)}, plus anyone else the place needs.\n"
               f"Where everyone is when it starts: {moment.start}")
    say(f"build: {moment.id}: the base setup")
    _builder(out, request, moment)


# ================================================================ branches: the known reactions, and a variant aimed at each

class Reaction(BaseModel):
    id: str  # short, lowercase: "kind", "furious"
    label: str  # a few words: "Surprised, plays it down, stays"
    source: Literal["real", "rehearsal"]  # what really happened, or an actor in the show's rehearsals
    description: str  # what the person said and did
    signs: list[str]  # what a reader of a conversation would see if it went this way
    lines: str
    checks: list[Check]  # number ranges that fit this reaction


class Variant(BaseModel):
    id: str  # short, lowercase
    aims_at: str  # a reaction id
    change: str  # the request to the builder, as the player would say it
    why: str  # why this situation could lead there


class Branches(BaseModel):
    reactions: list[Reaction]
    variants: list[Variant]


BRANCHES_SYSTEM = """You find the different ways a real person reacted to one moment in a TV episode, and design
variations of the situation that could lead to each.

The episode shows the moment for real, and often also rehearsals of it with actors playing the people. Every
distinct reaction shown is a branch: the real one (source "real") and each different way an actor played it
(source "rehearsal"). Merge takes that are really the same reaction. For each:
- `description`: what the person said and did (gist, short quotes)
- `signs`: 2-4 things a reader would see in a conversation that went this way
- `checks`: number ranges that fit it, for the person reacting (`who` = their name): stays or leaves; their
  opinion of the player (`of` = the player's name) and their mood, as changes. Opinions run -100 to 100; small
  things move them 2-5, big news 10-20. Use generous ranges: they say what fits, not what's exact. Use -100 / 100
  for no limit.

Then `variants`: one per rehearsal reaction, aimed at it (`aims_at`). A variant is a change to the situation the
person is in, that could plausibly lead to that reaction, while they stay the same person:
- change their situation only: their day, mood, what they've heard or know, what's at stake for them right then,
  who else is around, what happened just before. Never their personality, history or way of talking.
- describe circumstances, never the reaction. Not "she gets furious" but "she spent the afternoon vouching for
  his degree to a hiring manager".
- it must fit what's known about the person, and the player's lines must still make sense.
- `change` is written as the player would ask a scenario builder to change the setup, in first person, starting
  "Same night, same people, but this time..." or similar."""


def branches(case: dict, folder: Path, moment: "Moment") -> None:
    out = ask(BRANCHES_SYSTEM, f"THE MOMENT: {moment.title}\nTHE PLAYER: {moment.player}\nTHE OTHERS: {', '.join(moment.others)}\n\n"
              f"WHAT WAS KNOWN BEFORE:\n{moment.before}\n\nWHAT REALLY HAPPENED (lines {moment.outcome_lines}):\n{moment.outcome}\n\n"
              f"THE SHOW'S REHEARSALS (lines {moment.prediction_lines}):\n{moment.rehearsed_prediction or '(none)'}\n\n"
              f"TRANSCRIPT:\n{numbered(folder)}", Branches, effort="high")
    write(folder / moment.id / "branches.json", out.model_dump())
    say(f"branches: {moment.id}: " + ", ".join(f"{r.id} ({r.source})" for r in out.reactions)
        + f"; {len(out.variants)} variants")


class Beat(BaseModel):
    id: str  # "1", "2"... in order within its reaction
    what: str  # the move, in a few words: "asks if it's true"
    words: str  # what they really said, word for word from the transcript ("Really?"), or "" if it's an action
    after_step: int  # how many of the player's script steps had happened when it came (0 = before the first); -1 if unknown
    tone: Literal["warm", "neutral", "confused", "hostile"]  # how it was said
    lines: str


class ReactionBeats(BaseModel):
    reaction: str  # a reaction id
    beats: list[Beat]


class BeatsOut(BaseModel):
    reactions: list[ReactionBeats]


BEATS_SYSTEM = """You break reactions from a TV episode into beats, so a simulated conversation can be compared
with the real one moment by moment, not only by its overall mood.

A beat is one move the person makes: asks if it's true, plays it down, compares it to someone they know,
praises the player, walks out, talks over him. For each known reaction, list its beats in the order they happen,
3 to 8 of them, from the transcript lines given:
- `what`: the move, in a few plain words
- `words`: what they said, word for word from the transcript (short), or "" for an action
- `tone`: how it was said: warm, neutral, confused or hostile. "Really?" said with wide eyes and a smile is warm;
  "Really? Yes or no." is hostile.
- `after_step`: how many of the player's script steps had happened when the beat came. The script is numbered;
  each step lists the transcript lines it comes from, so compare line numbers. 0 = before the player's first
  step. In a rehearsal take the player's lines may differ from the script: match them to the closest step by
  meaning. -1 only if you can't tell."""


def beats(case: dict, folder: Path, moment: "Moment") -> None:
    br = Branches.model_validate(read(folder / moment.id / "branches.json"))
    script = "\n".join(f"{i}. ({s.kind}, lines {s.lines}) {s.text}" for i, s in enumerate(moment.script, 1))
    known = "\n".join(f"- {r.id} ({r.source}, lines {r.lines}): {r.label}. {r.description}" for r in br.reactions)
    out = ask(BEATS_SYSTEM, f"THE PLAYER: {moment.player}\n\nTHE PLAYER'S SCRIPT:\n{script}\n\nKNOWN REACTIONS:\n{known}\n\n"
              f"TRANSCRIPT:\n{numbered(folder)}", BeatsOut, effort="high")
    write(folder / moment.id / "beats.json", {r.reaction: [b.model_dump() for b in r.beats] for r in out.reactions})
    say(f"beats: {moment.id}: " + ", ".join(f"{r.reaction} {len(r.beats)}" for r in out.reactions))


def step_of_lines(lines: list[dict], script: list["Step"]) -> list[int]:
    """For each line of a try, how many of the player's script steps had happened by then (the step's own line
    counts as that step). The player's lines are the same in every try, so they line tries up with the real one."""
    out, k = [], 0
    for l in lines:
        if k < len(script):
            st = script[k]
            if (st.kind == "say" and l["player"] and l["kind"] == "speech" and l["text"] == st.text) or \
               (st.kind == "wait" and l["player"] and l["kind"] == "action" and l["text"].startswith("wait for")) or \
               (st.kind == "event" and l["kind"] == "event" and l["text"] == st.text):
                k += 1
        out.append(k)
    return out


def setups(folder: Path, moment: "Moment") -> list[dict]:
    """The base setup, then each variant: id, label, change, aims_at, and the folder it's built in."""
    out = [{"id": "base", "label": "As it was", "change": "", "aims_at": "", "dir": folder / moment.id / "built"}]
    b = folder / moment.id / "branches.json"
    if b.exists():
        for v in Branches.model_validate(read(b)).variants:
            out.append({"id": v.id, "label": f"Aimed at {v.aims_at}", "change": v.change, "aims_at": v.aims_at,
                        "why": v.why, "dir": folder / moment.id / "variants" / v.id})
    return out


def variants(case: dict, folder: Path, moment: "Moment") -> None:
    """Each variant: the base setup plus the change, asked of the builder like a user's follow-up request."""
    base = folder / moment.id / "built"
    sid = read(base / "scenario.json")["scenario_id"]
    for s in setups(folder, moment)[1:]:
        out = s["dir"]
        if (out / "scenario.json").exists():
            continue
        shutil.rmtree(out, ignore_errors=True)
        for sub in ("mine", "characters"):
            shutil.copytree(base / sub, out / sub)
        say(f"variants: {moment.id}: {s['id']}")
        _builder(out, s["change"], moment, scenario=sid)


# ================================================================ review

class MapReview(BaseModel):
    score: int  # 1-5: how well the map matches the real place, for what matters (sizes, where people sit, sight, sound)
    matches: list[str]
    differences: list[str]
    cant_show: list[str]  # things in the pictures the map has no way to show


class FactCheck(BaseModel):
    fact: str
    status: Literal["in_field", "wrong", "left_out", "no_field"]
    field: str  # which person and field holds it ("tricia.voice"), or where it would go; "" if none
    note: str


class Coverage(BaseModel):
    facts: list[FactCheck]


MAP_REVIEW_SYSTEM = """You compare a simulator's map with pictures of the real place it copies.
Read the map picture and the photos (Read tool). The map is a top-down grid, about a meter a tile: grass
green, walls dark, floors in colours, furniture as blocks, people as dots. Judge what matters for a
conversation there: the shape and size of the rooms, where the seats and counters are, how close people sit,
who could see or overhear them, entrances. Ignore decoration unless it changes that.
`cant_show`: things in the pictures the map has no way to show at all. Report them plainly; don't suggest fixes."""

COVERAGE_SYSTEM = """A builder turned a description of real people into simulator characters. Check each fact about
the people in the description (who they are, how they talk, how they act when upset, history, what they know or
believe, habits) against the characters built.
- in_field: it's there in a field (name the person and field, e.g. "tricia.voice")
- wrong: it's there but changed or wrong
- left_out: one of the existing fields could hold it, but the builder didn't put it in
- no_field: none of the fields fits it
Don't suggest new fields. Just say where each fact went, or that it had nowhere to go."""

# who someone is (a variant shouldn't change these) and their situation today (a variant may)
IDENTITY = ["name", "about", "voice", "sayings", "when_upset", "unsaid", "lets_go", "habits", "relationships", "traits", "looks"]
SITUATION = ["today", "private", "base_mood", "thoughts", "opinion_base", "activity", "role", "start", "pos", "plan"]


def people(out: Path) -> dict[str, dict]:
    """Each person in a built setup, by name: the scenario's fields with their character file's on top."""
    scen = read(out / "scenario.json")
    res = {}
    for c in scen.get("characters", []):
        f = out / "characters" / f"{c.get('profile', '')}.json"
        res[c["name"]] = {**c, **(read(f) if c.get("profile") and f.exists() else {})}
    return res


def identity_diff(base: Path, var: Path) -> dict:
    """What a variant changed in each person, split into who they are and their situation."""
    a, b = people(base), people(var)
    out = {"identity": [], "situation": [], "people_added": sorted(set(b) - set(a)), "people_removed": sorted(set(a) - set(b))}
    for name in sorted(set(a) & set(b)):
        for k in sorted(set(a[name]) | set(b[name])):
            if k in ("id", "profile", "color", "memories", "past", "updated"):
                continue
            if a[name].get(k) != b[name].get(k):
                kind = "identity" if k in IDENTITY else "situation"
                out[kind].append({"person": name, "field": k, "before": a[name].get(k), "after": b[name].get(k)})
    return out


def review(case: dict, folder: Path, moment: "Moment") -> None:
    out = folder / moment.id
    built = out / "built"
    ex = Extracted.model_validate(read(folder / "extract.json"))
    place = next((p for p in ex.places if p.name == moment.place), ex.places[0])
    pdir = folder / "photos" / slug(place.name)
    files = chosen_files(pdir)
    say(f"review: map of {moment.id} against {len(files)} chosen pictures")
    m = ask(MAP_REVIEW_SYSTEM, f"THE MAP: {built / 'map.png'}\n\nPHOTOS OF THE REAL PLACE:\n"
            + ("\n".join(f"- {pdir / 'chosen' / f}" for f in files) or "(none)")
            + f"\n\nWHAT WE KNOW OF THE PLACE:\n{read(pdir / 'place.json')['description'] if (pdir / 'place.json').exists() else ''}",
            MapReview, tools=["Read"], dirs=[str(built), str(pdir / "chosen")], effort="medium")
    write(out / "map_review.json", m.model_dump())

    say(f"review: people of {moment.id}")
    from rehearsal import library
    c = ask(COVERAGE_SYSTEM, f"THE DESCRIPTION:\n{moment.before}\n\nCHARACTER FIELDS AVAILABLE:\n"
            + json.dumps([{"field": f["name"], "label": f.get("label", "")} for f in library.fields()])
            + f"\n\nTHE PEOPLE AS BUILT:\n{json.dumps(people(built), ensure_ascii=False)}", Coverage, effort="medium")
    write(out / "coverage.json", c.model_dump())

    diffs = {s["id"]: identity_diff(built, s["dir"]) for s in setups(folder, moment)[1:] if (s["dir"] / "scenario.json").exists()}
    write(out / "identity.json", diffs)
    for vid, d in diffs.items():
        say(f"review: variant {vid} changed {len(d['situation'])} situation fields, {len(d['identity'])} identity fields")


# ================================================================ play

def _resolve(out: Path) -> dict:
    """A built setup as the engine loads it: character files filled in. (library.DIR is global, so this runs
    one at a time, before the runs start in parallel.)"""
    from rehearsal import library
    from rehearsal.layout import resolve_scenario
    library.DIR = out / "characters"
    d, problems = resolve_scenario(read(out / "scenario.json"))
    d["_problems"] = problems
    return d


def play_once(resolved: dict, moment: "Moment", director, run: int, setup: str = "base") -> dict:
    from rehearsal import engine
    from rehearsal.actions import PlayerAction
    from rehearsal.state import LogLine, World

    d = json.loads(json.dumps(resolved))
    problems = d.pop("_problems", [])
    w = World.model_validate(d)
    w.seed = (w.seed or 0) * 100 + run
    w.log.append(LogLine(turn=0, kind="system", text=w.premise))
    p = w.player()

    def stats():
        return {c.name: {"mood": c.mood(), "opinion": {o.name: c.opinion(o.id) for o in w.characters if o.id != c.id},
                         "status": c.status, "pos": list(c.pos), "activity": c.activity, "beliefs": list(c.beliefs),
                         "thoughts": [t.label for t in c.thoughts]}
                for c in w.npcs()}

    start = stats()
    for step in moment.script:
        if step.kind == "walk":
            from rehearsal.actions import ActionPlan, PlanStep
            to = next((c for c in w.npcs() if c.name.split()[0].lower() == step.text.split()[0].lower()), None)
            if to:
                go = PlanStep(text=f"walk over to {to.name}", move_to=f"near:{to.id}", door="", minutes=0)
                w = engine.take_turn(w, director, PlayerAction(plan=ActionPlan(summary=go.text, feasible=True, why_not="", steps=[go])))
        elif step.kind == "say":
            w = engine.take_turn(w, director, PlayerAction(say=step.text))
        elif step.kind == "wait":
            w = engine.take_turn(w, director, PlayerAction(wait_minutes=step.minutes or 1))
        else:
            engine.log(w, "event", step.text, everyone=True)
            w = engine.take_turn(w, director, PlayerAction())
    names = {c.id: c.name for c in w.characters}
    lines = [{"time": l.time, "kind": l.kind, "who": names.get(l.speaker or "", ""), "text": l.text,
              "player": l.speaker == p.id}
             for l in w.log if l.kind in ("speech", "action", "event")]
    return {"setup": setup, "run": run, "start": start, "end": stats(), "lines": lines, "problems": problems,
            "clips": [{"id": c.id, "summary": c.summary, "members": [names.get(m, m) for m in c.members],
                       "effects": [{"who": names.get(e.character, e.character), "kind": e.kind, "label": e.label, "delta": e.delta,
                                    "about": names.get(e.about, e.about)} for e in c.effects]} for c in w.clips],
            "minutes": round(w.clock / 60, 1), "player_pos": list(w.player().pos)}


def check(checks: list[Check], run: dict, player: str) -> list[dict]:
    """Whether a run's numbers fit a list of checks (a known reaction's ranges)."""
    def key(d: dict, name: str):
        return d.get(name) and name or next((k for k in d if k.lower().split()[0] == name.lower().split()[0]), None)

    out = []
    for ch in checks:
        who = key(run["start"], ch.who)
        if who is None:
            out.append({"kind": ch.kind, "who": ch.who, "ok": False, "value": None, "note": f"no {ch.who} in the scenario"})
            continue
        s, e = run["start"][who], run["end"][who]
        if ch.kind in ("stays", "leaves"):
            out.append({"kind": ch.kind, "who": ch.who, "ok": (e["status"] == "present") == (ch.kind == "stays"),
                        "value": e["status"], "note": ""})
            continue
        if ch.kind == "mood_change":
            v = e["mood"] - s["mood"]
        else:
            of = key(s["opinion"], ch.of or player)
            if of is None:
                out.append({"kind": ch.kind, "who": ch.who, "ok": False, "value": None, "note": f"no opinion of {ch.of or player}"})
                continue
            v = e["opinion"][of] - s["opinion"][of]
        out.append({"kind": ch.kind, "who": ch.who, "of": ch.of, "ok": ch.min <= v <= ch.max, "value": v,
                    "range": [ch.min, ch.max], "note": ""})
    return out


def play(case: dict, folder: Path, moment: "Moment", runs: int, director=None) -> None:
    from rehearsal import llm
    from rehearsal.scenes import LLMDirector, MockDirector

    backend = llm.choose_backend()
    director = director or (MockDirector() if backend == "mock" else LLMDirector(backend))
    ready = [s for s in setups(folder, moment) if (s["dir"] / "scenario.json").exists()]
    jobs = [(s["id"], _resolve(s["dir"]), i) for s in ready for i in range(runs)]
    say(f"play: {moment.id}: {len(ready)} setups x {runs} runs, {len(moment.script)} steps each")
    with ThreadPoolExecutor(max_workers=min(8, len(jobs))) as pool:
        results = list(pool.map(lambda j: play_once(j[1], moment, director, j[2], j[0]), jobs))
    for r in results:
        say(f"play: {r['setup']} run {r['run'] + 1}: {len(r['lines'])} lines")
    write(folder / moment.id / "runs.json", results)


# ================================================================ judge

class BeatMatch(BaseModel):
    reaction: str
    beat: str
    line: int  # the number of the try's line that matches it best; 0 if none
    strength: Literal["same_words", "same_meaning", "same_move", "none"]
    tone: Literal["warm", "neutral", "confused", "hostile", "none"]  # how the simulated line was said; "none" if no line
    note: str  # a few words on why, or ""


class Verdict(BaseModel):
    believable: int  # 1-5
    believable_why: str
    in_character: bool  # still recognisably this person
    character_note: str
    closest: str  # a known reaction's id, or "new"
    new_label: str  # if new: a few words naming the reaction; else ""
    note: str  # one or two plain sentences on how the reaction went
    matches: list[BeatMatch]  # one per known beat


JUDGE_SYSTEM = """You judge one simulated reaction in a rehearsal simulator. The simulator played the people in a
real moment; the player said the real person's lines, which are fixed. Judge only the other people.

There's no single right reaction. The same person can react in different ways depending on their situation.
Judge:
- `believable` 1-5: could this real person, as described, in this situation, have reacted this way? 5 = clearly
  yes; 3 = possible, with some false notes; 1 = no real person would (forgets what was just said, knows what they
  couldn't, acts out of nowhere). Be strict: real people are messier than simulations.
- `in_character`: is it still recognisably this person: how they talk, what they care about, how they handle
  trouble? A person can be angry or kind and still be themselves.
- `closest`: which known reaction it's closest to overall (its id), or "new" if it's none of them. New is fine;
  name it in `new_label`.
- `matches`: compare moment by moment, not only the overall mood. For EVERY beat of every known reaction, give
  the number of the simulated line that matches it best, and how closely:
  - same_words: they say the same thing ("Really?" / "Really?")
  - same_meaning: different words, same thing said ("Really?" / "Wait, seriously?")
  - same_move: different words, but the line does the same job in the conversation ("What?" / "A fraud? What
    does that even mean?": both stop at what he said and ask what he means)
  - none: no line does this (line 0)
  Also give the `tone` of the simulated line (warm, neutral, confused, hostile). Judge the move and the tone
  separately: "Do you have a master's or not? Yes or no." is the same move as a warm "Really?" (asks if it's
  true) but a hostile tone.
  A beat can match even if the try as a whole went another way. Each simulated line is marked with how many of
  the player's steps had happened; the beat says when it came in the show. Pick the best line anywhere; timing
  is checked separately."""


WINDOW = 1  # a beat matches only within this many of the player's steps of when it came in the show
PASSES = 2  # each try is judged this many times, separately; a beat counts only if every pass finds it


def passes(r: dict) -> list[dict]:
    return r.get("judges") or ([r["judge"]] if r.get("judge") else [])


def beat_hits(r: dict, known_beats: dict, script: list["Step"], window: int = WINDOW) -> dict:
    """Which known beats a judged try hit, and how far it followed each reaction's beats in order.

    A beat is hit when a line makes the same move, in the same tone, within `window` of the player's steps of
    when it came in the show, and every judging pass says so. The line shown is the first pass's."""
    steps = step_of_lines(r["lines"], script)
    ps = [{(m["reaction"], m["beat"]): m for m in p.get("matches", [])} for p in passes(r)]
    out = {}
    for rid, bs in known_beats.items():
        hits, followed, last, going = [], 0, 0, True
        for b in bs:
            def look(by: dict) -> dict:
                m = by.get((rid, b["id"]))
                found = bool(m) and m["strength"] != "none" and 1 <= m["line"] <= len(r["lines"])
                step = steps[m["line"] - 1] if found else None
                timed = found and (b["after_step"] < 0 or abs(step - b["after_step"]) <= window)
                toned = found and (not b.get("tone") or m.get("tone") == b["tone"])
                return {"m": m, "found": found, "step": step, "timed": timed, "toned": toned}
            seen = [look(by) for by in ps] or [look({})]
            first = seen[0]
            m = first["m"]
            hit = all(x["timed"] and x["toned"] for x in seen)
            hits.append({"beat": b["id"], "strength": m["strength"] if first["found"] else "none",
                         "tone": m.get("tone", "") if first["found"] else "", "line": m["line"] if first["found"] else 0,
                         "step": first["step"], "in_window": first["timed"], "tone_ok": first["toned"], "hit": hit,
                         "passes_agree": len({x["timed"] and x["toned"] for x in seen}) == 1,
                         "note": m.get("note", "") if m else ""})
            if going and hit and m["line"] >= last:
                followed, last = followed + 1, m["line"]
            else:
                going = False
        out[rid] = {"hits": hits, "followed": followed, "crossed": any(h["hit"] for h in hits)}
    return out


def agreement(results: list[dict]) -> dict:
    """How much the judging passes agree, over tries judged more than once."""
    multi = [r for r in results if len(passes(r)) > 1]
    if not multi:
        return {}
    same = sum(1 for r in multi if len({p["closest"] for p in passes(r)}) == 1)
    gap = [max(p["believable"] for p in passes(r)) - min(p["believable"] for p in passes(r)) for r in multi]
    calls = [h["passes_agree"] for r in multi for v in r.get("beats", {}).values() for h in v["hits"]]
    return {"tries": len(multi), "closest_same": same, "believable_gap": round(sum(gap) / len(gap), 2),
            "beats_same": sum(calls), "beats": len(calls)}


def judge(case: dict, folder: Path, moment: "Moment") -> None:
    path = folder / moment.id / "runs.json"
    results = read(path)
    br = Branches.model_validate(read(folder / moment.id / "branches.json"))
    kb = read(folder / moment.id / "beats.json") if (folder / moment.id / "beats.json").exists() else {}
    by_id = {s["id"]: s for s in setups(folder, moment)}
    known = "\n".join(
        f"- {r.id} ({r.source}): {r.label}. {r.description}\n" + "\n".join(
            f"    beat {b['id']}: {b['what']}{' — \"' + b['words'] + '\"' if b['words'] else ''} ({b.get('tone', '?')}; in the show: after the player's step {b['after_step']})"
            for b in kb.get(r.id, []))
        for r in br.reactions)
    player = moment.player

    def numbered_try(r: dict) -> str:
        steps = step_of_lines(r["lines"], moment.script)
        return "\n".join(f"{i}. [after step {k}] " + (f"(event) {l['text']}" if l["kind"] == "event" else
                          f"{'[player] ' if l['player'] else ''}{l['who']}: {l['text']}")
                          for i, (l, k) in enumerate(zip(r["lines"], steps), 1))

    def one(r: dict) -> dict:
        s = by_id.get(r["setup"], {})
        return ask(JUDGE_SYSTEM, f"WHO THEY ARE AND WHAT WAS KNOWN BEFORE:\n{moment.before}\n\n"
                   f"THIS SETUP: {s.get('change') or 'as it really was'}\n\nKNOWN REACTIONS AND THEIR BEATS:\n{known}\n\n"
                   f"THE SIMULATED MOMENT (numbered lines):\n{numbered_try(r)}", Verdict, effort="medium").model_dump()

    def stale(p: dict) -> bool:  # judged before beats, or before tones
        return bool(kb) and ("matches" not in p or any("tone" not in m for m in p["matches"]))

    for r in results:
        r["judges"] = [p for p in passes(r) if not stale(p)]
    todo = [r for r in results for _ in range(PASSES - len(r["judges"]))]
    say(f"judge: {moment.id}: {len(todo)} passes for {len(results)} tries")
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(todo)))) as pool:
        for r, v in zip(todo, pool.map(one, todo)):
            r["judges"].append(v)
    for r in results:
        # the first pass gives the label and the scores; the other passes only show how much they'd differ
        r["judge"] = r["judges"][0]
    for r in results:
        reaction = next((x for x in br.reactions if x.id == r["judge"]["closest"]), None)
        # the builder may name the player differently ("You" for Kor): checks name the real person
        sim_player = next((c["name"] for c in read(by_id[r["setup"]]["dir"] / "scenario.json")["characters"] if c.get("is_player")), player)
        checks = [c.model_copy(update={"of": sim_player if c.of.lower() == player.lower() else c.of}) for c in reaction.checks] if reaction else []
        r["fits"] = check(checks, r, sim_player)
        r["beats"] = beat_hits(r, kb, moment.script) if kb else {}
        crossed = [k for k, v in r["beats"].items() if v["crossed"]]
        others = [p["closest"] for p in r["judges"][1:] if p["closest"] != r["judge"]["closest"]]
        say(f"judge: {r['setup']} try {r['run'] + 1}: {r['judge']['closest']}"
            + (f" (other pass: {', '.join(others)})" if others else "")
            + f", believable {'/'.join(str(p['believable']) for p in r['judges'])} of 5"
            + (f", crossed: {', '.join(crossed)}" if kb else ""))
    write(path, results)


def _text(lines: list[dict]) -> str:
    return "\n".join(f"{'[player] ' if l['player'] else ''}{l['who']}: {l['text']}" if l["kind"] != "event"
                     else f"(event) {l['text']}" for l in lines)


# ================================================================ report

def report(case: dict, folder: Path, moment: "Moment", steer_rate: float = 2 / 3, min_believable: int = 3) -> dict:
    """Where the runs landed, and what failed. See DESIGN.md, "What the report says"."""
    d = folder / moment.id
    runs = [r for r in (read(d / "runs.json") if (d / "runs.json").exists() else []) if r.get("judge")]
    br = Branches.model_validate(read(d / "branches.json")) if (d / "branches.json").exists() else Branches(reactions=[], variants=[])
    ident = read(d / "identity.json") if (d / "identity.json").exists() else {}
    rows = []
    for s in setups(folder, moment):
        mine = [r for r in runs if r["setup"] == s["id"]]
        landed = [r["judge"]["closest"] if r["judge"]["closest"] != "new" else "new: " + r["judge"]["new_label"] for r in mine]
        hits = sum(1 for r in mine if r["judge"]["closest"] == s["aims_at"])
        rows.append({"id": s["id"], "label": s["label"], "change": s["change"], "aims_at": s["aims_at"], "why": s.get("why", ""),
                     "landed": landed, "hits": hits, "runs": len(mine),
                     "steered": None if not s["aims_at"] or not mine else hits / len(mine) >= steer_rate - 1e-9,
                     "identity_changes": ident.get(s["id"], {}).get("identity", []),
                     "situation_changes": ident.get(s["id"], {}).get("situation", [])})
    reached = sorted({r["judge"]["closest"] for r in runs if r["judge"]["closest"] != "new"})
    real = [x.id for x in br.reactions if x.source == "real"]
    failures = {
        "not_believable": [{"setup": r["setup"], "run": r["run"], "score": r["judge"]["believable"], "why": r["judge"]["believable_why"]}
                           for r in runs if r["judge"]["believable"] < min_believable],
        "out_of_character": [{"setup": r["setup"], "run": r["run"], "why": r["judge"]["character_note"]}
                             for r in runs if not r["judge"]["in_character"]],
        "words_and_numbers": [{"setup": r["setup"], "run": r["run"], "closest": r["judge"]["closest"],
                               "checks": [f for f in r.get("fits", []) if not f["ok"]]}
                              for r in runs if any(not f["ok"] for f in r.get("fits", []))],
        "didnt_steer": [row["id"] for row in rows if row["steered"] is False],
        "identity_changed": [{"setup": row["id"], **c} for row in rows for c in row["identity_changes"]],
    }
    n = len(runs) or 1
    steerable = [row for row in rows if row["steered"] is not None]
    summary = {
        "runs": len(runs),
        "believable": sum(1 for r in runs if r["judge"]["believable"] >= min_believable),
        "in_character": sum(1 for r in runs if r["judge"]["in_character"]),
        "steered": sum(1 for row in steerable if row["steered"]), "variants": len(steerable),
        "reached": reached, "known": [x.id for x in br.reactions], "real": real,
        "real_reached": any(x in reached for x in real),
        "new": sorted({l for row in rows for l in row["landed"] if l.startswith("new: ")}),
    }
    ok = bool(runs) and summary["believable"] / n >= 2 / 3 - 1e-9 and summary["in_character"] / n >= 2 / 3 - 1e-9 \
        and (not steerable or summary["steered"] * 2 >= len(steerable))
    kb = read(d / "beats.json") if (d / "beats.json").exists() else {}
    beats_rows = []
    for x in br.reactions:
        tried = [r for r in runs if x.id in r.get("beats", {})]
        crossed = [r for r in tried if r["beats"][x.id]["crossed"]]
        row = {"reaction": x.id, "label": x.label, "source": x.source, "tries": len(tried), "crossed": len(crossed),
               "followed": [r["beats"][x.id]["followed"] for r in tried], "beats": []}
        for i, b in enumerate(kb.get(x.id, [])):
            found = []
            for r in tried:
                h = r["beats"][x.id]["hits"][i]
                if h["strength"] != "none":
                    found.append({"setup": r["setup"], "run": r["run"], "strength": h["strength"], "in_window": h["in_window"],
                                  "tone": h.get("tone", ""), "tone_ok": h.get("tone_ok", True), "hit": h.get("hit", h["in_window"]),
                                  "passes_agree": h.get("passes_agree", True),
                                  "step": h["step"], "line": r["lines"][h["line"] - 1], "note": h["note"]})
            row["beats"].append({**b, "hits": sum(1 for f in found if f["hit"]), "found": found})
        beats_rows.append(row)
    summary["crossed"] = [b["reaction"] for b in beats_rows if b["crossed"]]
    summary["agreement"] = agreement(runs)
    summary["real_crossed"] = any(b["crossed"] for b in beats_rows if b["source"] == "real")
    out = {"moment": moment.id, "ok": ok, "summary": summary, "setups": rows, "failures": failures, "beats": beats_rows,
           "window": WINDOW,
           "reactions": [{**x.model_dump(), "count": sum(1 for r in runs if r["judge"]["closest"] == x.id)} for x in br.reactions]}
    write(d / "report.json", out)
    return out


# ---------------------------------------------------------------------------------------------------------------
# insights: what the runs say about the game, and what to change in it


class Evidence(BaseModel):
    setup: str  # a setup id, or "" if it's about the build
    run: int  # the try number as shown on the page (1, 2, 3), or 0
    quote: str  # a line from the try, a field from a built character file, or a number from the facts


class OtherExample(BaseModel):
    title: str  # a few words: "Telling her boss she's quitting"
    player: str  # ONLY a first name for the person rehearsing: "Maya"
    others: list[str]  # ONLY first names of the 1-2 people they talk to: ["Rob"]. Who they are goes in `situation`
    situation: str  # what the builder is told, written as the player would: who everyone is, their history, the place
    start: str  # where everyone is when it starts
    script: list[str]  # 3-6 lines the player says, in order
    problem: str  # what would go wrong in our game if the problem is general, in one sentence
    signs: list[str]  # what to look for in a try: lines, actions, or numbers ("opinion of the player doesn't change")


class Insight(BaseModel):
    title: str  # one plain sentence: what we saw
    seen: str  # what happened, with numbers ("11 of 12 tries ended with...")
    cause: str  # the most likely cause in the game, as specific as possible (which rule, which prompt, which field)
    where: Literal["builder", "engine rules", "director", "character fields", "replay itself"]
    change: str  # the change to try. For "character fields": describe what couldn't be stored, never a new field
    change_example: str  # the change made concrete on this moment: before and after (a prompt line, a field value, a rule)
    why_general: str  # why this isn't only about this moment: what kind of situation sets it off
    other_examples: list[OtherExample]  # 2-3 other everyday situations, not from this show, where it would show up
    check: str  # how a later replay run would show the change worked
    confidence: Literal["high", "medium", "low"]
    evidence: list[Evidence]


class Insights(BaseModel):
    headline: str  # two or three plain sentences: the main thing this moment says about the game
    insights: list[Insight]  # most important first, at most 6


INSIGHTS_SYSTEM = """You read the results of a replay: a real moment from a TV episode, rebuilt in a conversation
simulator and played several times. Say what the results show about the SIMULATOR, and what to change in it.

How the simulator works: a builder agent turns a description into a scene and character files (fields such as
traits, when_upset, lets_go, today, base_mood, thoughts, opinion_base). In play, a director model writes what the
characters say and do, plus effects (mood and opinion changes). Engine rules then apply, for example: a character
whose mood drops below 15 walks out ("X has had enough and walks out."), whatever the director wrote.

The goal is NOT to match real life exactly. The simulator should be able to produce each reaction the show filmed
(the real one and the actors' rehearsal takes), depending on the situation, while the person stays who they are.
So the problems are: reactions it can't reach, setups that don't change the reaction, behaviour that isn't
believable, and numbers (mood, opinion) that don't follow what was said.

Rules:
- Only claim what the facts and quotes show. Quote the evidence (a line, a field, a number) with its setup and try.
- Name the cause as specifically as you can: which rule, which field value, which part of the build. If you're
  unsure between causes, say so and lower the confidence, and make `check` the test that tells them apart.
- Where a character field couldn't hold something, describe what couldn't be stored. Don't invent new fields: a
  person reviews these and decides.
- Every proposed change must be general, not a patch for this moment. Show it concretely on this moment
  (`change_example`: what the prompt, field or rule says now, and what it would say), then say why it's general
  (`why_general`), and give 2-3 other everyday situations where the same problem would show up
  (`other_examples`): for example, someone telling their boss they're quitting, a teenager admitting a dented car,
  a friend confessing they forgot a birthday. Each one will be BUILT AND PLAYED in the simulator to check the
  problem really is general, so write each as a small scene: who the player is, who they talk to and their
  history (written as the player would describe it to the builder), where everyone starts, 3-6 lines the player
  says, what would go wrong, and the signs to look for in a try. Pick situations where a person would NOT
  obviously react the way the problem predicts, so the test means something. For "replay itself" insights,
  leave other_examples empty.
  If you can't find other examples, the change is probably too specific: say so and lower the confidence.
- Problems in the replay itself (a wrong script, a too-small sample) go under "replay itself", so they aren't
  mistaken for problems in the game.
- Plain words, short sentences, concrete examples. At most 6 insights, most important first."""


def _facts(folder: Path, moment: "Moment") -> dict:
    """Numbers the insight writer can't be trusted to count itself."""
    return {"tries": [try_facts(r, moment.others) for r in read(folder / moment.id / "runs.json")]}


def try_facts(r: dict, others: list[str]) -> dict:
    others = [o.split()[0].lower() for o in others]
    if True:
        rows = {}
        for name, e in r["end"].items():
            if name.split()[0].lower() not in others:
                continue
            st = r["start"][name]
            rows[name] = {
                "mood_start": st["mood"], "mood_end": e["mood"], "status": e["status"],
                "left_by_walkout_rule": any(l["kind"] == "event" and l["text"].startswith(f"{name} has had enough") for l in r["lines"]),
                "opinion_change": {o: v - st["opinion"].get(o, v) for o, v in e["opinion"].items()},
                "thoughts_at_end": e.get("thoughts", [])[:5],
            }
        effects = [{"who": x["who"], "kind": x["kind"], "label": x["label"], "delta": x["delta"], "about": x["about"]}
                   for c in r.get("clips", []) for x in c.get("effects", [])
                   if x["who"].split()[0].lower() in others]
        return {"setup": r["setup"], "try": r["run"] + 1, "lines": len(r["lines"]), "people": rows,
                "effects_saved": "effects" in (r.get("clips") or [{}])[0], "effects": effects[:30],
                "judge": {k: r["judge"].get(k) for k in ("closest", "new_label", "believable", "note")} if r.get("judge") else {}}


def _people_files(folder: Path, moment: "Moment") -> dict:
    """Each person per setup as the engine sees them: the character file's fields over the scene's (library.apply)."""
    out = {}
    for s in setups(folder, moment):
        if (s["dir"] / "scenario.json").exists():
            out[s["id"]] = [{k: v for k, v in c.items() if k not in ("pos", "plan", "face", "looks", "color", "updated")
                             and v not in (None, "", [], {})} for c in people(s["dir"]).values()]
    return out


def insights(case: dict, folder: Path, moment: "Moment") -> None:
    d = folder / moment.id
    rep = read(d / "report.json")
    br = read(d / "branches.json")
    slim = {k: rep[k] for k in ("summary", "setups", "failures")}
    slim["beats"] = [{"reaction": b["reaction"], "source": b["source"], "crossed": b["crossed"], "tries": b["tries"],
                      "beats": [{"what": x["what"], "words": x["words"], "tone": x.get("tone"), "after_step": x["after_step"],
                                 "hits": x["hits"], "near": [{"why_not": ("time" if not f["in_window"] else "tone" if not f.get("tone_ok", True) else "passes"),
                                                              "tone": f.get("tone"), "step": f["step"], "line": f["line"]["text"][:160]}
                                                             for f in x["found"] if not f["hit"]][:3]} for x in b["beats"]]}
                     for b in rep.get("beats", [])]
    sample = next((r for r in read(d / "runs.json") if r["setup"] == "base"), None)
    convo = "\n".join(f"{'(event) ' if l['kind'] == 'event' else ''}{l['who']}: {l['text']}" for l in sample["lines"][:70]) if sample else ""
    extra = {k: read(d / f"{k}.json") for k in ("coverage", "identity") if (d / f"{k}.json").exists()}
    prompt = (f"THE MOMENT: {moment.title}\nPLAYER (lines fixed, from the show): {moment.player}\n\n"
              f"WHAT WAS KNOWN BEFORE:\n{moment.before}\n\nWHAT REALLY HAPPENED:\n{moment.outcome}\n\n"
              f"THE PLAYER'S SCRIPT:\n" + "\n".join(f"{i}. ({s.kind}) {s.text}" for i, s in enumerate(moment.script, 1)) +
              f"\n\nKNOWN REACTIONS AND SETUPS:\n{json.dumps(br, indent=1)[:12000]}\n\n"
              f"THE REPORT:\n{json.dumps(slim, indent=1)[:20000]}\n\n"
              f"FACTS PER TRY (counted by code):\n{json.dumps(_facts(folder, moment), indent=1)[:20000]}\n\n"
              f"EACH PERSON AS THE ENGINE SEES THEM, PER SETUP (character file fields over the scene's own; an empty scene\n"
              f"field is filled from the character file at load time, so it isn't lost):\n{json.dumps(_people_files(folder, moment), indent=1)[:40000]}\n\n"
              f"WHERE EACH KNOWN FACT WENT, AND WHAT EACH VARIANT CHANGED:\n{json.dumps(extra, indent=1)[:8000]}\n\n"
              f"ONE TRY OF THE REAL SETUP, IN FULL:\n{convo}")
    out = ask(INSIGHTS_SYSTEM, prompt, Insights, effort="high")
    write(d / "insights.json", out.model_dump())
    say(f"insights: {moment.id}: {out.headline}")
    for i in out.insights:
        say(f"  [{i.where}, {i.confidence}] {i.title}")


# ---------------------------------------------------------------------------------------------------------------
# validate: build and play each insight's other examples, to see whether the problem really is general


class ProblemVerdict(BaseModel):
    showed: bool  # did the predicted problem show up in this try?
    how: str  # one or two plain sentences: what happened
    quotes: list[str]  # the lines or numbers that show it (or that show it didn't)


VALIDATE_SYSTEM = """A replay of a real moment suggested a problem in a conversation simulator. To check that the
problem is general and not about that one moment, a different everyday situation was built and played in the
simulator. Say whether the predicted problem showed up in this try.

Be fair both ways: the problem showed up only if the try shows the signs given (or clearly the same thing in other
words). If the people reacted in a believable way that doesn't have the problem, it didn't show up. Use the counted
facts for numbers (moods, who left and whether the walkout rule made them, opinion changes): don't count yourself."""

EXAMPLES_PER_INSIGHT = 2  # each one is a full build, so this sets the cost
VALIDATE_TRIES = 3


def _first_name(s: str) -> str:
    """ "Her dad, Rob, who lent her the car" -> "Rob"; "Maya" -> "Maya" (older insights put descriptions here)."""
    caps = re.findall(r"\b[A-Z][a-z]+\b", s)
    skip = {"Her", "His", "Their", "The", "A", "An", "She", "He", "They", "I", "Mom", "Dad"}
    return next((c for c in caps if c not in skip), s.split()[0] if s else s)


def _example_moment(ex: "OtherExample", mid: str) -> "Moment":
    """A small moment from an insight's example. It starts with the player walking over to the person they talk
    to: the builder doesn't always start them together, and lines said across a building are never heard."""
    others = [_first_name(o) for o in ex.others]
    walk = [Step(kind="walk", text=others[0], minutes=0, lines="")] if others else []
    return Moment(id=mid, title=ex.title, usable=True, why_not="", player=_first_name(ex.player), others=others, place="",
                  start=ex.start, before=ex.situation, before_lines="", outcome="", outcome_lines="",
                  rehearsed_prediction="", prediction_lines="",
                  script=walk + [Step(kind="say", text=t, minutes=0, lines="") for t in ex.script], checks=[], rubric=[])


def validate(case: dict, folder: Path, moment: "Moment", director=None) -> None:
    from rehearsal import llm
    from rehearsal.scenes import LLMDirector, MockDirector

    d = folder / moment.id
    ins = Insights.model_validate(read(d / "insights.json"))
    todo = [(i, j, ex) for i, x in enumerate(ins.insights) if x.where != "replay itself"
            for j, ex in enumerate(x.other_examples[:EXAMPLES_PER_INSIGHT])]
    say(f"validate: {moment.id}: {len(todo)} other situations, {VALIDATE_TRIES} tries each")

    def built(job: tuple) -> tuple:
        i, j, ex = job
        out = d / "validate" / f"{i + 1}-{j + 1}" / "built"
        m = _example_moment(ex, f"{moment.id}-check-{i + 1}-{j + 1}")
        if not (out / "scenario.json").exists():
            shutil.rmtree(out, ignore_errors=True)
            out.mkdir(parents=True)
            request = (f"I'm {ex.player}, and I'm the player. I want to rehearse this.\n\n{ex.situation}\n\n"
                       f"The people there: me ({ex.player}) and {', '.join(ex.others)}, plus anyone else the place needs.\n"
                       f"Where everyone is when it starts: {ex.start}")
            try:
                _builder(out, request, m)
            except Exception as e:  # one failed build shouldn't stop the others
                say(f"validate: {i + 1}-{j + 1}: the build failed: {e}")
                return job, m, None
        return job, m, out

    with ThreadPoolExecutor(max_workers=4) as pool:
        builds = list(pool.map(built, todo))
    backend = llm.choose_backend()
    director = director or (MockDirector() if backend == "mock" else LLMDirector(backend))
    jobs = [(job, m, _resolve(out), k) for job, m, out in builds if out for k in range(VALIDATE_TRIES)]
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(jobs)))) as pool:
        tries = list(pool.map(lambda x: (x[0], x[1], play_once(x[2], x[1], director, x[3], "check")), jobs))

    def verdict(x: tuple) -> dict:
        (i, j, ex), m, r = x
        convo = "\n".join(f"{'(event) ' if l['kind'] == 'event' else ''}{'[player] ' if l['player'] else ''}{l['who']}: {l['text']}"
                          for l in r["lines"])
        v = ask(VALIDATE_SYSTEM, f"THE PROBLEM: {ins.insights[i].title}\n{ins.insights[i].cause}\n\n"
                f"THE SITUATION: {ex.situation}\n\nWHAT WOULD GO WRONG: {ex.problem}\nSIGNS: {'; '.join(ex.signs)}\n\n"
                f"COUNTED FACTS:\n{json.dumps(try_facts(r, list(r['end'])), indent=1)}\n\nTHE TRY:\n{convo}", ProblemVerdict, effort="medium")
        return {**v.model_dump(), "lines": r["lines"], "facts": try_facts(r, list(r["end"]))}

    with ThreadPoolExecutor(max_workers=8) as pool:
        verdicts = list(pool.map(verdict, tries))
    out: dict = {}
    for ((i, j, ex), m, r), v in zip(tries, verdicts):
        e = out.setdefault(str(i), {}).setdefault(str(j), {"example": ex.title, "tries": []})
        e["tries"].append(v)
    for (i, j, ex), m, o in builds:
        e = out.setdefault(str(i), {}).setdefault(str(j), {"example": ex.title, "tries": []})
        e["built"] = bool(o)
        e["showed"] = sum(t["showed"] for t in e["tries"])
        say(f"validate: insight {i + 1}, {ex.title}: the problem showed up in {e['showed']} of {len(e['tries'])} tries"
            + ("" if o else " (the build failed)"))
    write(d / "validate.json", out)
