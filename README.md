# Wily, your CS2 coach

Wily is a free, open source coach for Counter-Strike 2 that runs on your PC. It replays your real deaths on a local
training server: bots come back exactly where they killed you, so you can take the duel again. It also analyzes your
matchmaking demos and gives you live advice on a second screen during your matches.

**Download:** [wily.valentingassend.com](https://wily.valentingassend.com/) (Windows installer, Linux script) ·
**Releases with checksums:** [GitHub releases](https://github.com/ValentinGassend/wily-coach/releases) ·
**Status:** public alpha, expect rough edges.

## What it does

- **Live (during the match, second screen):** what to buy this round and the next, where the Ts are likely to go
  (updated with the round clock and what you call), your paths and strong spots on the radar, the grenades worth
  throwing now, the post-plant and the retake. Numpad binds tell your team the plan in one chat line ("Rush B").
- **Prepare (before you play):** a timed warm-up built on your weak points, on a local training server where bots
  replay your real deaths and clutches, with grenade drills from the spots you actually play.
- **Review (after the session):** what changed against your previous matches and why, your focus of the week, every
  match round by round, compared with a base of thousands of anonymized matches and with pro demos.

## See it

[![Your own deaths, replayed: bots come back where they killed you (round 8 on Nuke), take the duel again](docs/media/deaths.jpg)](docs/media/deaths.mp4)

**Your own deaths, replayed.** Bots come back exactly where they killed you in your real match (here round 8 on Nuke,
recorded in French). The gold line leads you to the spot, outlined in blue: take the duel again until you win it.

| Live on the second screen (a round on Nuke, 6× speed) | Training server (a grenade drill on Mirage) |
|---|---|
| [![Live: this round's plan with its odds, the ways and the grenades on the radar](docs/media/live.jpg)](docs/media/live.mp4) | [![Training server: where to stand, where to aim, where the grenade lands, and what the enemies see](docs/media/training.jpg)](docs/media/training.mp4) |

![Prepare: a warning sign marks the maps where you lose rounds lately](docs/media/prepare.jpg)

Click any of the first three pictures for its short clip (muted).

## Can I trust it?

You should be careful with any tool you run next to your game. Here is what you can check yourself:

- **The code is public.** Every line of the app is in this repository (Python, plus a small C# plugin for the
  training server). The releases are built from it.
- **Same checksums everywhere.** Each [GitHub release](https://github.com/ValentinGassend/wily-coach/releases) names
  the commit that holds its code and lists the SHA-256 of `WilySetup.exe` and of the Linux installer, the same values
  the website shows.
- **Signed updates.** Every update (code, base, Python runtime) is described in `latest.json`, signed with the
  author's Ed25519 key; the app and the Linux installer check that signature and each file's SHA-256 before installing
  anything. The public key ships with the app (`release_key.pub`).
- **Not code-signed yet.** `WilySetup.exe` has no paid Windows certificate, so SmartScreen warns once ("More info",
  then "Run anyway").
- **No anti-cheat risk.** From the game, Wily only uses what Valve provides: Game State Integration (the official
  feature used by HUDs and RGB keyboards), the console log CS2 writes, the Steam Web API and your match demos. It never
  reads the game's memory or network traffic, never injects anything, and never plays for you. The training server is a
  separate local copy of the game that only you join.

## Your data

- **Stays on your PC:** your demos, your profile and analyses, your voice recordings (if you turn that feature on),
  your settings.
- **Goes to Steam and Leetify:** your Steam history code only goes to Steam, through Wily's site if you have no Steam
  key of your own. Your public stats come from Leetify, asked with your SteamID.
- **Shared by default, anonymized:** the tables Wily extracts from your new matches (positions, duels, grenades, buys,
  rounds) join the reference base, with every SteamID replaced by a random id used for that match only, no names and
  no match id. Also anonymous usage counters (pages opened, buttons used, errors). The first launch tells you and turns
  both off in one click; Settings does it at any time.
- Details: [privacy policy](https://wily.valentingassend.com/privacy.html).

## Requirements

- Windows 10 or 11 (64-bit), or Linux with Python 3.11+ (review and Live; the training server is experimental there).
- CS2 on Steam, 8 GB of RAM, 4 GB of free disk space to install, then about 250 MB per match for your demos.

## Install

- **Windows:** download `WilySetup.exe` from the website and run it. It downloads the parts, checks them and installs
  Wily for your account (no administrator rights).
- **Linux:** download `wily-linux.sh`, then run `sh wily-linux.sh`. It checks the release's signature and installs
  Wily into `~/.local/share/wily` with its own Python environment, plus a menu entry.

At the first launch, three steps: your Steam account, CS2 connected (one launch option to paste), your match history
code. Your matches are then analyzed on your PC.

## Run from source

```
pip install -r requirements.txt
python serve.py            # the app, at http://127.0.0.1:8765
```

Useful entry points:

| Command | What it does |
|---|---|
| `python serve.py` | The local app (Review, Live, Prepare, Settings) |
| `python -m wily.app.pipeline` | Fetches and analyzes your latest matches (signed-in Steam account) |
| `python -m wily.app.pipeline --sharecode CSGO-...` | The same, plus the match of this share code |
| `python tools/make_beta.py --release <version> --notes "..."` | Builds a release (code, base, runtime, installers, signed `latest.json`) |

## Project layout

```
serve.py            the launcher: python serve.py (installers, Wily.bat and wily.sh start this file)
wily/               the app, a Python package
  core/             paths and settings, languages, anonymization, map data, callouts
  demos/            reading the demos: duels, rounds, positions, grenades, per player and per map
  matches/          getting your matches: Steam, Valve's match history, Leetify, FACEIT
  base/             the reference base: how it grows, what every page reads from it
  insights/         what the base teaches per map: T sides, rotations, buys, weapons, grenades, boosts, wallbangs
  coaching/         what the coach says: advice, plan, session review, profile, team, experiments
  live/             during a match: the game's state (GSI), Live's calls, your voice, Wily's commands
  training/         the training server: situations played again, the warm-up's drills, Crossfire
  sharing/          what the app shares: matches and usage statistics (anonymized, on by default), the bug reports you send
  app/              the local web server, its page, the player pipeline, the updates
ui/                 the page's sources (ui/assemble.py writes app_template_next.html, to copy over app_template.html)
templates/          the built page and the report's template
resources/          the maps' data and radars, the translation catalogs
plugin/             the training server's plugin (C#, CounterStrikeSharp)
website/            wily.valentingassend.com: its pages, its API (root/), its deploy
tools/              the coach's tools: the release, the messages to the players' apps, the catalogs' check
installer/          the Windows (Inno Setup) and Linux installers
```

Modules with a command line run from the root: `python -m wily.<folder>.<module>` (for example
`python -m wily.demos.analyze <demo.dem>`).

`cache/` (demos) and `out/` (analyses, settings, keys) are local and never versioned. The training server's plugin is in
`plugin/CoachReplay` (C#, CounterStrikeSharp).

## Contributing

Issues and pull requests are welcome. Bug reports from the app itself (the **alpha · report** tag) show you exactly
what is sent before sending it.

## Contributors

- [Mathieu Dubart](https://github.com/MathieuDubart): the first Linux tests, and the Downloads folder found on Linux (#1)

## Credits

- [demoparser2](https://github.com/LaihoE/demoparser): demo parsing
- [boiler-writter](https://github.com/akiver/boiler-writter) (MIT): the match list through Steam's Game Coordinator
- Radars and map metadata from [CS Demo Manager](https://github.com/akiver/cs-demo-manager)
- [Metamod:Source](https://www.metamodsource.net/) and [CounterStrikeSharp](https://github.com/roflmuffin/CounterStrikeSharp): the training server's plugin framework
- [Leetify](https://leetify.com) and [HLTV](https://www.hltv.org): public stats and pro demos

## License

Copyright 2026 [Valentin Gassend](https://valentingassend.com/).

Licensed under the [Apache License, Version 2.0](LICENSE): you may use, modify, redistribute and contribute to this
work, provided you keep the copyright and the [NOTICE](NOTICE) file, which credits its author, Valentin Gassend,
with a link to [valentingassend.com](https://valentingassend.com/). Contributions are accepted under the same
license. The CoachReplay plugin is under the MIT License; third-party components keep their own licenses.
