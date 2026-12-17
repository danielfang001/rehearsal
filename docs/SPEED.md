# Speed

Where a turn's time goes, and what's been done about it. Every model call is timed: the log shows
"model call SceneOut 7.8s (model 6.9s, start-up 0.9s)", and `llm.TIMINGS` keeps the last 500.

## Measured (roommates, Opus on low effort, 2026-12-14)

| Turn | Before | After |
|---|---|---|
| Say something to Sam (1 scene) | 10.8 s | 7.8 s |
| Do "grab a glass of water" (plan + scene) | 11.7 s | 9.5 s |
| Wait 5 minutes (scene) | 9.6 s | 8.1 s |

The scene call itself is 5 to 7.5 s of model time. That's now most of a turn.

## Done

- **No thing check.** It was a second call after some scenes (2 to 3 s). Now a scene's beats are checked in code,
  and only a scene with a problem costs one more answer, in the same conversation (`llm.ask_checked`).
- **claude -p is started ahead of time** (`llm._cli`, cli backend only). Starting claude takes about 1 s
  (4.6 s on the first call). After each call, the next claude for the same system prompt and answer format is
  started and left waiting for its prompt, in streaming input mode (plain `-p` gives up after 3 s with no
  prompt). Start-up drops to about 0.5 s. No claude is left behind: a waiting one is closed after 10 idle
  minutes, at most 6 wait at once, all are closed when the server exits, and each reads from a pipe the server
  holds, so if the server dies claude exits by itself.

  How many wait for one kind of call: as many as were seen running at once for it, up to 4 (`PER_KEY`). Each
  one that is closed after 10 idle minutes lowers that number by one, down to 1. A second one starts only if
  there are at least 436 MB of free memory (300 to spare, plus about 136 for the claude itself). Free memory
  is only read on Linux; elsewhere it isn't checked.
- **The first turn's claudes start with the server** (`LLMDirector.warm_up`): the scene (line by line and in
  summary) and the Do planner. On Fly, starting claude takes about 9 s, so without this the
  first turn after the machine wakes waited for it.

## Next

- **Show lines as they're written.** The scene call returns all of a scene at once, after 5 to 7 s. Streaming
  its output and playing each line as soon as it's complete would put the first line on screen in about 2 s.
  Needs the server to send lines as they come and the browser to play them as they arrive.
