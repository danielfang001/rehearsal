import type { Looks } from "./face";
import type { CastMember, MapPreview } from "./preview";
// Types mirror backend/src/rehearsal/state.py (World.view()) and actions.py.

export type Tile = [number, number];

export interface Thought { label: string; mood: number; minutes_left: number; situational?: boolean } // situational: while something around them is true
export interface Memory { about: string; delta: number; reason: string; minutes_left: number }

export interface Character {
  looks: Looks;
  profile?: string; // their character file in the library, if any
  id: string;
  name: string;
  role: string;
  color: string;
  is_player: boolean;
  traits: string[];
  conditions?: { label: string; effects: Record<string, number> }[]; // what changes how they hear and see
  private: string;
  base_mood: number;
  thoughts: Thought[];
  memories: Memory[];
  pos: Tile;
  path: Tile[];
  status: "present" | "left";
  action: string;
  hears: string;
  activity: string;
  holding?: string[]; // things in their hands: "a coffee"
  errand?: { goal: string; why: string; step: number; steps: { text: string }[] } | null; // what they're doing on their own
  beliefs: string[];
  plan: { label: string; place: string; since: number } | null;
  mood_now: number;
  needs?: Need[]; // what runs down and gets filled: hunger, a smoke
  breaking?: { tier: "minor" | "major" | "extreme"; since: number } | null; // at their limit: the next scene plays the break
  opinions: Record<string, number>;
  area: string;
}

export interface Furniture { id: string; label: string; kind: string; x: number; y: number; w: number; h: number; state: string;
  spec: string; spec_n: number; link?: string /* stairs: the stairs at the other end */ }
/** A floor above or below the ground floor: its own block of the grid; `over` is the ground tile under its corner. */
export interface Floor { name: string; level: number; x: number; y: number; w: number; h: number; over: Tile }
/** An object off the map: in someone's hands, or inside another object (World.things). */
export interface Thing extends Furniture { held_by: string; inside: string; condition: string; carried_by?: string }
export interface Rect { x: number; y: number; w: number; h: number }
export interface Area { name: string; x: number; y: number; w: number; h: number; door: string; desc: string; floor: string }

export interface LogLine {
  turn: number;
  time: number;
  kind: "speech" | "action" | "event" | "system" | "clip";
  speaker: string | null;
  text: string;
  witnesses: Record<string, string>; // character id -> clear | partial | saw
  clip: string;
  walk?: [number, number][]; // the route the speaker walked just before this line
  errand?: string; // the goal of the errand this line was a step of
  changes?: ObjectChange[]; // objects that changed since the line before: the map shows each when this line plays
}
/** One object before and after a line; null = not there (made, or finished and gone). */
export interface ObjectChange { id: string; before: Thing | null; after: Thing | null }

export interface Moment { at: number; text: string }
export interface Beat { at: number; character: string; says: string; action: string; move_to: string; door?: string; causes: string[] }
export interface ClipEffect { id: string; character: string; kind: "thought" | "opinion"; label: string; delta: number; minutes: number; about: string }
export interface Clip {
  id: string;
  turn: number;
  round: number;
  start: number;
  duration: number;
  members: string[];
  summary: string;
  moments: Moment[];
  effects: ClipEffect[];
  ends: { character: string; move_to: string; activity: string; new_beliefs: string[] }[];
  beats: Beat[];
  cut_at: number | null;
}

/** one kind of map tile: floor colour ("" = grass), the area it belongs to ("" = open ground), wall or not */
export interface Cell { floor: string; area: string; wall: boolean }

export interface World {
  scenario_id: string;
  title: string;
  premise: string;
  player_goal: string;
  turn: number;
  clock: number;
  time: string;
  start_time: string;
  room: { width: number; height: number; building: Rect | null; tiles: string[]; key: Record<string, Cell>; furniture: Furniture[]; areas: Area[]; spots: Record<string, Tile>;
    floors?: Floor[] };
  things?: Thing[]; // objects off the map: in hands or inside containers
  suggestion: { label: string; move_to: string; companions: string[] } | null;
  clips: Clip[];
  pause_reason: string;
  pending_plan: ActionPlan | null; // steps left of your action after someone stopped you
  characters: Character[];
  log: LogLine[];
}

export interface ScenarioInfo {
  id: string; title: string; premise: string; goal: string; people: string[]; places: string[]; mine: boolean; time: string;
  cast: CastMember[]; map: MapPreview;
}

export interface Payload { world: World; turns: number; reactor: string; notice: string }

export interface PlanStep {
  text: string; move_to: string; door: string; minutes: number;
  use?: string; // "<object id>:<use>", including things in hand: "apple_1:Give {the} to {name}@grandma"
  conditions?: { thing: string; condition: string }[]; // objects whose condition the step changes ("half-eaten", "gone")
  brings_out?: { what: string; from_where: string }[]; // something new taken out (a pen from a drawer), checked
  say?: string; // a line said during the step: the planner's best guess, editable in the preview
  checks?: string[]; // conditions checked when the step comes: "here:marcus", "has:cooler:beer"
  if_fails?: "stop" | "skip"; // if it can't happen: drop the rest of the plan, or go on
  through?: boolean; // goes through the door in this step
  problem?: string; // set by the game: what the planner still got wrong after it was sent back; the step won't run
}

export interface ActionPlan {
  summary: string;
  steps: PlanStep[];
  feasible: boolean;
  why_not: string;
}

export interface PlayerAction {
  say?: string | null;
  walk_to?: Tile | null;
  plan?: ActionPlan | null;
  wait_minutes?: number;
  follow_suggestion?: boolean;
  continue_plan?: boolean;
  detail?: boolean; // play scenes you're in line by line
  leak_check?: boolean; // check scenes for things people couldn't know, and rewrite them
}

export interface MenuItem { label: string; plan: ActionPlan | null; prefill: string | null; mode: "say" | "do" }

async function call<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api/${path}`, body === undefined
    ? {}
    : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok) throw new Error(`${res.status}: ${(await res.json().catch(() => ({}))).detail ?? res.statusText}`);
  return res.json();
}

export const api = {
  state: () => call<Payload>("state"),
  act: (a: PlayerAction) => call<Payload>("act", a),
  plan: (text: string) => call<ActionPlan>("plan", { text }),
  menu: (x: number, y: number) => call<MenuItem[]>(`menu?x=${x}&y=${y}`),
  rewind: (turn: number) => call<Payload>("rewind", { turn }),
  expand: (clip: string) => call<Payload>("expand", { clip }),
  breakIn: (clip: string, at: number) => call<Payload>("breakin", { clip, at }),
  reset: (scenario?: string) => call<Payload>("reset", scenario ? { scenario } : {}),
  scenarios: () => call<ScenarioInfo[]>("scenarios"),
  build: {
    state: () => call<BuildState>("build"),
    menu: (id: string) => call<string[]>(`build/menu?id=${encodeURIComponent(id)}`),
    toLibrary: (id: string) => call<{ profile: string }>("build/to_library", { id }),
    start: (scenario = "") => call<BuildState>("build/new", { scenario }),
    say: (text: string) => call<BuildState>("build/say", { text }),
    answer: (text: string) => call<BuildState>("build/answer", { text }),
    stop: () => call<BuildState>("build/stop", {}),
    undo: () => call<BuildState>("build/undo", {}),
    save: () => call<Payload>("build/save", {}),
    // the hand editor: the same edit operations the agent uses
    tool: (name: string, args: Record<string, unknown>) => call<{ text: string; ok: boolean }>("build/tool", { name, args, who: "you" }),
  },
};

export interface BuildStep { n: number; who: string; tool: string; args: Record<string, unknown>; result: string; ok: boolean }

/** Something someone does on their own now and then (backend state.Routine). */
export interface Routine {
  what: string; steps: { text: string; move_to?: string; use?: string; door?: string; minutes?: number; say?: string }[];
  needs?: string[]; every?: number; start?: string; end?: string; at?: string;
}

export interface DraftPerson {
  id: string; name: string; role: string; is_player?: boolean; traits?: string[]; private?: string; profile?: string;
  activity?: string; start?: string; color: string; base_mood?: number;
  routines?: Routine[]; // what they do on their own now and then
  bothers?: Situation[]; // what around them changes their mood while it's true
  needs?: Partial<Need>[]; // what runs down and gets filled
  when_upset?: string;
}

/** Something that runs down over time and gets filled (backend state.Need). */
export interface Need { name: string; level: number; per_hour: number; low: number; feeling: string; mood: number; filled_by: string[] }

/** Something around a person that changes their mood while it's true (backend state.Situation). */
export interface Situation { label: string; mood: number; near?: string; state?: string; person?: string; area?: string;
  crowd?: number; alone?: boolean }

export interface BuildState {
  draft: { title: string; premise: string; setting: string; player_goal: string; start_time: string;
           characters: DraftPerson[]; events: { id: string; text: string; earliest_minute: number }[] };
  version: number;
  catalog_version: number;
  world: World | null;
  problems: string[];
  chat: { who: string; text: string; after: number }[];
  steps: BuildStep[];
  running: boolean;
  question: string;
  error: string;
  can_undo: boolean;
  rooms: { name: string; x: number; y: number; w: number; h: number; floor: string; outside: boolean }[];
}
