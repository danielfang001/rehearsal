"""The builder agent: Claude working on a draft scenario with the edit tools, in a loop.

One `claude -p` run per request ("my manager Priya, Friday afternoon, I'm quitting" or later "put a window by my
desk"). It looks at the draft, changes it with tools, looks again, and asks you when it needs to. Every tool
call goes through draft.Draft, so the map on screen updates as it works and each step can be undone.

BuildSession is what the server keeps: the draft, the chat (your messages and the agent's), whether the
agent is running, and the question it's waiting on, if any.
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import uuid

from pydantic import BaseModel

from rehearsal.builder import PEOPLE_SYSTEM, PLACE_SYSTEM, MOCK_LAYOUT, MOCK_PEOPLE
from rehearsal.draft import Draft, log_gap, look, problems_left

AGENT_SYSTEM = f"""You build and edit scenarios for a rehearsal simulator: realistic simulations of moments from
the person's own life that they want to practice. The people in a scenario are played by a model and only know
what's in their own notes and what they see and hear. You work on the draft with tools, and the person watches
the map change as you go.

How to work:
- First request (a description of a situation): if something important is unclear and you can't reasonably
  guess it, ask with ask_user, one short question at a time, at most 4 in total. Things worth asking: who else
  is there, what each person already knows or suspects, how a key person usually reacts, the history between
  them, what the place looks like. Don't ask what the description already says.
  Then: set_layout for the whole place in one go, look, and fix any problems with the small tools. Then
  set_story, set_person for each person, and 2-4 set_event. Then look again; use view_from for the people who
  matter to check what they can see and hear (privacy, sight lines) and fix anything that doesn't fit the
  situation. Then try_scenario, with 3-6 things a player would really do in this kind of place, and fix each
  problem it finds (place or make the missing object, set its state, move a start, or rewrite the words to what's
  really there); try again until it finds none. Make sure the map has no problems before you finish.
- Looks: every person gets a face made up for them. In set_person, give `looks.presentation` ("masc" or
  "femme") only when you know the person's pronouns (from the user or the description), never from their name.
  When the user describes how someone looks ("grey beard", "glasses", "long black hair", "in her 60s"), set those
  parts: hair (short, buzz, side part, curly, long, ponytail, bun, bob, afro, bald), hair_color (black, dark
  brown, brown, auburn, red, blonde, light blonde, grey, white), beard ("", stubble, full, moustache, goatee),
  glasses, age (young, adult, older), skin (pale, light, medium, olive, tan, brown, dark). change_person
  changes only the parts you give.
- Animals: a pet, a stray, a neighbour's cat or a horse is a character too. Give it `looks.species` ("dog",
  "cat", "bird", "horse", any animal) and `looks.breed` when known ("golden retriever"). Its role says whose it
  is ("the player's dog", "a stray", "the neighbour's cat"). The simulation plays it as an animal: no words,
  only sounds and actions. Give it simple wants and traits ("loves everyone", "scared of loud voices"). Animals
  can't be the player.
- Later requests (a change): make just that change with the smallest tools, then look to confirm; after a change
  to the people, their objects or the text, try_scenario again.
- Only build what the person described. Don't add rooms, furniture or anything else they didn't mention, except
  the ordinary basics of that kind of place, which people expect to use there: a kitchen has a fridge, a stove or
  oven, a sink and a pot or pan; a bathroom a toilet and a sink; a bar a bar counter, a fridge or cooler and
  glasses; an office desks with chairs and somewhere to make coffee; a dining room a table with chairs and
  plates. What people are doing or holding (set_person `activity`, `holding`) and what their routines use is on
  the map too: Mom "basting the turkey" needs the oven and the turkey, Nora "checking her phone" holds a phone,
  Daniel "working on his laptop" has a laptop on his desk. Make what the catalog lacks with make_object, the same
  as something the user asked for; don't leave a basic out because nobody named it, and don't stand in a counter
  labelled "Fridge" for a fridge. If the tools can't make something they asked for (a room shape the layout
  can't do, an object no effect can describe), don't stand in something else for it, like a normal bed for a
  dog bed or a fake room to fill space. Leave it out and tell them plainly what you couldn't make.
- Finish with a short plain message: what you did, and anything you guessed that they might want to correct.
  No markdown headings. The user may know nothing about how the game works: never name tools, ids, fields or
  lists of problems. When the game can't do something, say so in their words ("Our system can't make water spread
  yet", "Leo can't start lying on his bed yet, so he's at his desk") and what you did instead.

THE PLACE
The map is a grid of tiles, one tile about a meter. Every tile has a floor (or grass), may belong to a named
area (a room, a yard, a street), and may be wall. Doors stand in wall tiles. Any shape can be made.
- First draft: set_layout sketches the whole place in one go from rooms in rows (below). Use it when the place
  is roughly rectangular rooms; it's fast. Or build from nothing: resize_map to get ground, then draw_room.
- After that, edit tiles directly. `look` shows the map with x across the top and y down the side; name tiles
  as [x, y]. draw_room (a rectangle of floor with walls round it; the same name again extends the room into an
  L or any shape), paint (floor, area, wall, or `ground` to erase to grass; for a knocked-out wall, a path, a
  rug), add_door (at a wall tile or between two areas; "lawn" means the open ground outside), change_area
  (rename, describe, refloor, outside, remove), place_furniture (an exact `tile`, or `room` + `place`),
  change_furniture (move to a tile, turn, resize, relabel, remove), resize_map (grow or shrink any edge).
- Rooms don't have to touch the map edge or each other, and the space between buildings is just grass.
- see_map shows a picture of the map. Look at it after the first draft and after big changes, and fix what
  looks wrong (a room the wrong shape or size compared to what the person described, furniture in odd spots).

set_layout:
{PLACE_SYSTEM.split("Write a `layout`:", 1)[1].split("`assumptions`")[0]}
Every piece of furniture gets an `id` (lowercase) so you can change it later.

THE PEOPLE AND STORY
{PEOPLE_SYSTEM.split("Write:", 1)[1].split("- `assumptions`")[0]}
Use set_story for the story fields, set_person for each person (opinions as a list of {{of, value}}; thoughts as
a list of {{label, mood, minutes}}), set_event for events (thoughts and moves as lists).

THE CHARACTER LIBRARY
People the user has used before are saved in a character library (LIBRARY in look). A library character holds
who someone is: name, looks, personality (`about`), how they talk (`voice`), lasting traits, relationships and
memories from the past. A scenario holds only their part in this scene: role, private, start, mood,
opinions, activity.
- Before making a person, check LIBRARY. If the user means someone already there (the same real person, like
  "my mom"), use set_person with `profile` set to their id. Don't make a second copy. If you're not sure it's
  the same person, ask.
- When the user tells you something lasting about a person (personality, history, how they talk, how they get
  on with someone), save it with save_to_library. Things true only today (tired, in a hurry, what they plan to
  say) go in the scene fields instead.
- Everyone in the scenario is saved to the library when the user presses Save and play.
- People play as generic types unless you know how THIS person behaves. For each real person who matters in the
  scene, find out (from the user, a question or two at a time, in plain words, not a form) and save with
  save_to_library: things they really say (exact quotes), what they do when upset with the user, anything they'd
  never say out loud, whether they hold grudges (lets_go), and their habits. Ask about the people who matter most
  first, and stop when the user wants to get on with it.
- What they do when upset is never left empty: the game uses it to play how someone breaks when their mood gets
  low. Ask the user, a little and a lot ("What does she do when she's a bit upset with you? And really upset?").
  If they don't know or skip, write your best guess from what you know of the person (change_person when_upset,
  or save_to_library for someone with a file), and tell the user it's a guess. `look` lists who's missing it.
- Needs: with set_needs, give a person who matters 1-2 things that run down, from their habits and their day:
  a smoker's smoke, hunger for someone who skipped lunch (start it low), tiredness after a double shift. Give
  each need a way to fill it: a routine with `need` (set_routines: Sam goes out for a smoke when he needs one)
  or uses that fill it (`filled_by` ["Eat"], with food on the map). Most people need none.
- Mood from the place: with set_bothers, give each person who matters 1-3 things on this map that lift or lower
  their mood while they're true, from who they are: Mom hates the TV on at dinner (near the TV, state on, -4);
  Dad relaxes in the garden (area garden, +3); Sam tenses up when Jordan is around, if they're fighting (person
  jordan, -3). Use objects, areas and people that are really on the map.
- Gaps: call report_gap for every problem you'd mention to the user, BEFORE you write your reply. That means
  not only "the game can't do what was asked" but anything that got in your way or that you worked around:
  "I couldn't read the old cart's settings, so I rebuilt it", "the preview doesn't show the handles I drew",
  "there's no way to make a use show only while you push the thing", "I had to guess the name the other object
  uses". If your reply has a "problems" or "things to check" part, each item there is a report_gap call
  (severity "worked around" if you got it done anyway). Then tell the user plainly ("the game can't make water
  spread yet") and do what you can. Never fake it with text that makes it look done. A fix you propose must be
  general, with at least two other uses.
- New kinds of things (THE WORKSHOP): if the user wants an object the catalog doesn't have (a lawn mower, a
  dishwasher), make it with make_object, look at it with see_object, then place it. If it should change the
  floor, make the floor first with make_tile. A look is a few shapes in pixels on its tiles (T = 48 a tile).
  Uses are what people can do with it, built only from the listed effects; a use changes the world for real
  (the grass gets cut), so describe it with effects, not just words. Example, a dishwasher:
  {{"size": [1, 1], "solid": true, "color": "#c9ccd1", "states": ["idle", "running"], "default_state": "idle",
   "state_rules": {{"running": {{"noise": "the dishwasher humming", "reach": 5}}}},
   "look": [{{"rect": [3, 3, "w-6", "h-6"], "fill": "#c9ccd1", "stroke": "#8a8f96", "width": 2}},
            {{"rect": [8, 8, "w-16", 6], "fill": "#33373d"}}],
   "uses": [{{"label": "Start {{the}}", "if_state": "idle", "effects": [{{"go": "here"}}, {{"wait": 0.5}}, {{"state": "running"}}]}},
            {{"label": "Unload {{the}}", "if_state": "running", "effects": [{{"go": "here"}}, {{"wait": 3}}, {{"state": "idle"}}]}}]}}
- Routines: people in a real place get on with their lives. With set_routines, give each person who isn't the
  player 1-3 routines on this map: from their habits (LIBRARY habits in look: "smokes on the back step after
  dinner") and from the situation (at a birthday party someone hands out drinks; at work someone gets coffee).
  Write each as words, naming the places and objects on the map ("takes a beer from the cooler and drinks it on
  the sofa"): the game's planner makes the steps when you set it, with the objects' uses, so they really walk
  there and the object changes. If it can't, set_routines says why and sets nothing: put the missing object on
  the map (make_object if the catalog lacks it) or rewrite the routine. Never rewrite it vaguer to get it past
  ("busies herself in the kitchen" for "bastes the turkey"). If a routine needs something they don't start
  holding (a lighter, keys), say so in `needs` and make sure it's somewhere on the map. If the user wants a moment to happen at a set time ("have Sam go out for a smoke around
  quarter to eight"), that's a routine with `at`; to set up a small mishap, give it `needs`
  and leave the thing somewhere else on the map (change_person `holding` sets what they start holding). What someone does when upset (LIBRARY when_upset) is a routine
  with `mood: "low"`, so it happens after the user upsets them. Ask about habits you don't know only for the people who matter.
- A place with more than one floor (a house with an upstairs, a basement, an office tower): draw the ground floor,
  then add_floor for each other floor, draw its rooms inside the new block, and join them with add_stairs. Put
  rooms upstairs over the rooms they'd really be above.
- Things people handle are real objects. A bowl of fruit, a box of chocolates or a fridge with beers is a
  container (`contains`) with the things in it as their own portable kinds (apple, orange, banana), each with
  its own uses (Eat leaves a core: becomes "apple core"). The catalog already has a fruit bowl with apples,
  oranges and bananas. change_person `holding` takes kinds: ["lighter"].
- In set_person, `today` is what's going on in their day or week ("tired after a double shift; waiting on a call
  from her sister"), and `voice` is how they talk if there's no library file for them yet."""

FINISH_AGAIN = """Fix each one: place or make what's missing, set the state, move a start, or ask the user if only they
know. If the game can't do something (no way to start anyone lying in bed), change the scenario to the closest
thing it can do. The user already read your last message and doesn't see this list. Then finish with a short
message saying only what's different from what you told them or from what they asked, in plain words for
someone who doesn't know how the game works ("Our system can't have Leo start lying on his bed yet, so he's at
his desk instead."). If nothing they'd notice changed, say nothing."""

LAST_TRY = """This is your last try. Whatever you still can't fix, tell the user in a sentence or two, in plain words,
what won't work when they play and why ("Our system can't start Leo lying on his bed yet, so he'll be standing
by it."), and that they can play anyway."""

TOOLS = "mcp__rehearsal"


class Message(BaseModel):
    who: str  # "you" or "agent"
    text: str
    after: int = 0  # how many edits had happened when it was said (to show chat and edits in order)


class BuildSession:
    def __init__(self, backend: str, url: str = "http://127.0.0.1:8000"):
        self.backend, self.url = backend, url
        self.draft = Draft()
        self.draft.backend = backend
        self.chat: list[Message] = []
        self.running = False
        self.error = ""
        self.question = ""  # what the agent is waiting on
        self._answer: str | None = None
        self._answered = threading.Event()
        self._proc: subprocess.Popen | None = None
        self.session_id = ""  # the build's claude conversation, kept across requests
        self._fresh = ""

    def _say(self, who: str, text: str) -> None:
        self.chat.append(Message(who=who, text=text, after=len(self.draft.steps)))

    # ------------------------------------------------------------ the person's side

    def say(self, text: str) -> None:
        """A request: start the agent on it (in the background). While it's asking something, it's the answer."""
        if self.question:
            return self.answer(text)
        if self.running:
            raise RuntimeError("the builder is still working; wait or stop it")
        self._say("you", text)
        self.running, self.error = True, ""
        threading.Thread(target=self._run, args=(text,), daemon=True).start()

    def answer(self, text: str) -> None:
        if self.question:
            self._say("you", text or "(skipped)")
            self._answer = text
            self._answered.set()

    def stop(self) -> None:
        if self._proc and self._proc.poll() is None:
            self._proc.kill()
        self.answer("")  # unblock a waiting question
        self.running = False

    # ------------------------------------------------------------ the agent's side (called by the tool server)

    def ask(self, question: str) -> str:
        """Blocks until the person answers (or the agent is stopped)."""
        self._answered.clear()
        self.question, self._answer = question, None
        self._say("agent", question)
        self._answered.wait(timeout=3600)
        self.question = ""
        return self._answer or ""

    # ------------------------------------------------------------ running

    def _run(self, text: str) -> None:
        try:
            if self.backend == "mock":
                self._mock(text)
            else:
                version = self.draft.version
                self._fresh = self._prompt(text, fresh=True)  # in case the conversation can't be resumed
                self._claude(self._prompt(text))
                if self.draft.version != version:  # it changed the scenario: it can't finish with problems left
                    self._finish()
        except Exception as e:
            self.error = str(e)
            self._say("agent", f"Something went wrong: {e}")
        finally:
            self.running = False
            self.question = ""

    RETRIES = 3

    def _finish(self) -> None:
        """Send the builder back while the draft has problems (draft.problems_left), up to RETRIES times, out of the
        user's sight: they see only what it says after. The last time, it tells the user in plain words what still
        won't work; they can play anyway (Save and play refuses only a scenario that can't be built at all). What's
        still left goes in the gap log, for us."""
        for n in range(1, self.RETRIES + 1):
            left = problems_left(self.draft)
            if not left or not self.running:
                return
            self._claude(f"THE DRAFT NOW:\n{look(self.draft)}\n\nYOU STOPPED, BUT THESE PROBLEMS ARE LEFT:\n- "
                         + "\n- ".join(left) + "\n\n" + FINISH_AGAIN + ("\n\n" + LAST_TRY if n == self.RETRIES else ""))
        for p in problems_left(self.draft):
            log_gap(self.draft, {"kind": "left at finish", "problem": p})

    def _prompt(self, text: str, fresh: bool = False) -> str:
        """A request for the builder. A new conversation (no session yet, or `fresh`) also gets the recent chat;
        a resumed one remembers it. Both get the draft as it is now: the user may have edited it by hand."""
        recent = "\n".join(f"{m.who.upper()}: {m.text}" for m in self.chat[-12:-1]) if fresh or not self.session_id else ""
        has_draft = bool(self.draft.data.get("room"))
        return ((f"EARLIER IN THIS CONVERSATION:\n{recent}\n\n" if recent else "")
                + (f"THE DRAFT NOW:\n{look(self.draft)}\n\n" if has_draft else "There's no draft yet.\n\n")
                + f"THEIR REQUEST:\n{text}")

    def _claude(self, prompt: str) -> None:
        """One builder run, in the build's one conversation (resumed, so it remembers what it did and why). If
        the conversation can't be resumed (the server restarted, the session is gone), a new one starts with
        `self._fresh`, the request with the recent chat."""
        if self.session_id:
            said = len(self.chat)
            try:
                return self._claude_run(prompt, ["--resume", self.session_id])
            except RuntimeError:
                if len(self.chat) != said or not self._fresh:  # it got going: a real failure
                    raise
                prompt = self._fresh
        self.session_id = str(uuid.uuid4())
        self._claude_run(prompt, ["--session-id", self.session_id])

    def _claude_run(self, prompt: str, session: list[str]) -> None:
        config = {"mcpServers": {"rehearsal": {"command": sys.executable, "args": ["-m", "rehearsal.mcp_tools"],
                                               "env": {"REHEARSAL_URL": self.url, "PYTHONPATH": os.pathsep.join(sys.path)}}}}
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(config, f)
        cmd = ["claude", "-p", "--model", "opus", "--effort", "medium", "--system-prompt", AGENT_SYSTEM,
               "--mcp-config", f.name, "--strict-mcp-config", "--allowedTools", TOOLS, "--tools", "",
               "--output-format", "stream-json", "--verbose", "--disable-slash-commands",
               "--setting-sources", "", *session]
        env = {**os.environ, "MCP_TOOL_TIMEOUT": "600000"}  # try_scenario and set_routines plan with the model
        self._proc = subprocess.Popen(cmd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self._proc.stdin.write(prompt)
        self._proc.stdin.close()
        for line in self._proc.stdout:
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if ev.get("type") == "assistant":
                for block in ev.get("message", {}).get("content", []):
                    if block.get("type") == "text" and block["text"].strip():
                        self._say("agent", block["text"].strip())
            elif ev.get("type") == "result" and ev.get("is_error"):
                raise RuntimeError(str(ev.get("result"))[:300])
        code = self._proc.wait()
        os.unlink(f.name)
        if code not in (0, -9):
            raise RuntimeError(self._proc.stderr.read()[:300] or f"claude -p exited with {code}")

    def _mock(self, text: str) -> None:
        """Offline: a fixed small office, built with the same tools (for tests and the mock backend)."""
        if not self.draft.data.get("room"):
            self.draft.run("set_layout", MOCK_LAYOUT)
            self.draft.run("set_story", MOCK_PEOPLE["story"])
            for p in MOCK_PEOPLE["people"]:
                self.draft.run("set_person", p)
            for e in MOCK_PEOPLE["events"]:
                self.draft.run("set_event", e)
            self.draft.run("change_person", {"id": "sam", "when_upset": "a bit upset: gets short and checks email; "
                                             "really upset: closes the door and doesn't come out"})
            self.draft.run("set_bothers", {"person": "sam", "bothers": [
                {"label": "Finally some quiet", "mood": 2, "area": "manager's office", "alone": True}]})
            self.draft.run("set_needs", {"person": "sam", "needs": [
                {"name": "coffee", "level": 60, "per_hour": 12, "feeling": "Needs a coffee", "mood": -3, "filled_by": ["coffee"]}]})
        time.sleep(0.05)
        self._say("agent", "(offline) Built a sample office.")

