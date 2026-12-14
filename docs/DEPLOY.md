# Deploying to Fly.io

One Fly app runs the whole game: the built web app, the backend, and Claude Code (`claude -p`) signed in with
your Claude plan's token.

## How it works

- `backend/src/rehearsal/gate.py` is the front server on port 8000. It shows the login and sign-up pages,
  serves the web app, and forwards `/api/...` to the logged-in account's game server.
- Accounts are in a SQLite database, `/data/users.db`: a name and a salted scrypt hash of the password.
  Logging in sets a signed cookie for 30 days.
- Each account gets its own folder (`/data/users/<name>/`: sessions, scenarios, characters, catalog, gaps, leaks)
  and its own game server (`rehearsal.server` on a local port), started on that account's first request. So
  two accounts never see each other's games, scenarios, people or catalog.
- Making an account needs the invite code (`REHEARSAL_INVITE`), so a stranger who finds the address can't.
- `/data` is a Fly volume, so all of this survives restarts and new deploys.
- Locally nothing changes: `./dev.sh` runs the game server directly, with no login.

Your plan's token is for your own use: the accounts are for you (for example, to try the game as a new player).
Don't give the invite code to other people, since their turns would run on your plan.

## First deploy

Run these in your own Terminal, from the repo folder:

```sh
fly auth login
fly apps create rehearsal-daniel            # or another name; then change `app` in fly.toml to match
fly volumes create rehearsal_data --region sjc --size 1 -a rehearsal-daniel
fly secrets set -a rehearsal-daniel CLAUDE_CODE_OAUTH_TOKEN=<from claude setup-token> REHEARSAL_INVITE=<a code you pick>
fly deploy
```

Then open `https://rehearsal-daniel.fly.dev`, choose "Make an account", and use your invite code.

## Later

- New version: `fly deploy`.
- Logs: `fly logs`.
- The token from `claude setup-token` lasts a year. Make a new one and run `fly secrets set` again when it ends.
- The machine sleeps when nobody's playing and wakes on the next visit (a few seconds).

## Testing the image locally

```sh
docker build -t rehearsal-test .
docker run --rm -p 8090:8000 -e REHEARSAL_BACKEND=mock -e REHEARSAL_INVITE=test -e REHEARSAL_HTTPS=0 rehearsal-test
```

`REHEARSAL_BACKEND=mock` plays without Claude. `REHEARSAL_HTTPS=0` lets the login cookie work over plain http.
