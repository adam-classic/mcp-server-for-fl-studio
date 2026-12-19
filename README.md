> [!WARNING]
> **BETA: this is a test version.** It can have bugs and change something in your project you didn't want.
> **Save your project before you let Claude work in it.**

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-en-dark.svg">
    <img src="docs/assets/banner-en-light.svg" width="100%" alt="MCP Server for FL Studio. Someone types: Give every sound its own mixer track. Put Reeverb 2 on the instruments, mix at 30%. Fifteen sounds leave the overloaded master for their own named mixer tracks, then the five instruments get a reverb at 30%.">
  </picture>
</p>

<h1 align="center">Talk to FL Studio in your own words (Beta)</h1>

<p align="center">
  <img alt="macOS and Windows" src="https://img.shields.io/badge/macOS_%7C_Windows-0B1747?style=flat-square">
  <img alt="FL Studio 2026" src="https://img.shields.io/badge/FL_Studio-2026-1F52F5?style=flat-square&labelColor=0B1747">
  <img alt="Made for Claude Code" src="https://img.shields.io/badge/made_for-Claude_Code-1F52F5?style=flat-square&labelColor=0B1747">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-1F52F5?style=flat-square&labelColor=0B1747"></a>
</p>

<p align="center">
  <a href="#install">Install</a> &nbsp;&nbsp; <a href="#what-you-can-say">What you can say</a> &nbsp;&nbsp; <a href="#your-project-stays-safe">Safety</a> &nbsp;&nbsp; <a href="#how-it-works">How it works</a> &nbsp;&nbsp; <a href="README.de.md">Deutsch</a>
</p>

<p align="center">
  <a href="https://ko-fi.com/adam_classic"><img src="docs/assets/tip-en.svg" height="40" alt="Send me a tip on Ko-fi"></a>
</p>

This is an FL Studio [MCP](https://modelcontextprotocol.io) server, a small program that connects Claude to the FL Studio
on your computer. You write or dictate what you want, and Claude does the clicking in FL for you: it inserts the effect, routes
the channel, sets up the sidechain. Or you ask how something works, and it tells you the shortcut and where to find it
in the menus.

> **An independent, free hobby project, not affiliated with Image-Line or Anthropic.** It has only been tested with
> Claude Code. Other AI apps that support MCP servers may work, but there is no guarantee.

## What you can say

| You write | What happens |
|---|---|
| *Put the kick on every fourth step.* | The steps are set in the Channel Rack. |
| *The kick should duck the Reese bass.* | The bass track gets a Fruity Limiter, and the kick is wired to its sidechain input. |
| *Make a bus from kick, snare and hat and call it Drums.* | The three tracks run through a new mixer track named Drums. |
| *Where do I find the Riff Machine?* | You get the menu path and the shortcut. Nothing changes in your project. |
| *The vocals should sound like they're in a church.* | Claude suggests FL's own reverbs and asks before it inserts one. |
| *Undo that.* | What Claude did for your last request is taken back in one go. |

Claude can reach about 850 actions in FL, and it understands English, German and any other language it speaks. Melodies
and arrangements are up to you: it won't write your track.

## Install

Paste this into Claude Code:

```
Install this MCP server for me and tell me when it's my turn:
https://github.com/adam-classic/mcp-server-for-fl-studio
```

Claude first asks which language you want to use with it and FL Studio, **English or German**. English is the default.
Then it follows the guide for your system and asks you for the few steps only you can do, such as permissions and FL's
MIDI settings. If you'd rather do it yourself, use the same guides: [macOS](docs/install-mac.md),
[Windows](docs/install-windows.md).

**You need**

- FL Studio 2026 (tested with 26.1 and 26.2), in English or German
- macOS (tested on macOS 27) or Windows (tested with 1920 × 1080 at 100 % display scaling, other scaling doesn't work yet)
- [Claude Code](https://code.claude.com) and [uv](https://docs.astral.sh/uv/), which fetches Python and everything else
- On Windows also [loopMIDI](https://www.tobias-erichsen.de/software/loopmidi.html), a free virtual MIDI cable

## Your project stays safe

- **It asks before it deletes or overwrites anything.** Claude Code shows a button for this that Claude can't press itself.
- **One request, one undo.** What Claude did for a request is taken back in one go. FL can't undo every kind of step, and
  if one of those was part of it, you're told which.
- **It only listens to Claude.** FL accepts commands signed with a key that is created on your computer and ignores
  everything else on that MIDI port.
- **The server itself stays offline.** It runs on your computer and uploads nothing, not even the short log it keeps of FL
  dialogs it didn't know. Claude does see what it reads from your project, such as track names and pictures of FL's
  windows, the same way it sees everything else in your chat.
- **Some things are left out on purpose:** anything involving money, accounts or the internet, and quitting FL.

Save your project before you start. The server never saves for you unless you ask it to.

## Updates and feedback

Turn on automatic updates once: type `/plugin` in Claude Code, open **Marketplaces**, choose `fl-studio-mcp` and enable
auto-update. Claude Code leaves this off for plugins from outside its own marketplace. What's new is listed under
[Releases](https://github.com/adam-classic/mcp-server-for-fl-studio/releases). Now and then an update also needs a new script
in FL. The release then says so, and you find the command in the guide for your system.

Something doesn't work, or a function is missing?
[Tell us here](https://github.com/adam-classic/mcp-server-for-fl-studio/issues/new/choose).

## How it works

A controller script inside FL talks to the server over two virtual MIDI ports. Everything FL's script API offers runs
there. For the rest, the server uses shortcuts, FL's menus and clicks. To find the right spot it compares FL's windows
with small reference images, and if it isn't sure, it stops and tells you.

<details>
<summary><b>The nine tools</b></summary>

| Tool | What it does |
|---|---|
| `fl_suchen` | Finds FL actions (with shortcut and menu path) and passages from FL's online manual for a question |
| `fl_zustand` | Reads the current project: tempo, channels, mixer tracks in use, patterns |
| `fl_ausfuehren` | Runs actions in FL, via FL's script API, shortcuts, the menu bar and clicks |
| `fl_rezept` | Runs a multi-step task as one step: insert an effect, create a bus, sidechain, automation clip |
| `fl_noten` | Writes notes into the Piano Roll of a channel |
| `fl_fenster` | Lists FL's windows and dialogs, shows them as an image, presses a button in a known dialog |
| `fl_rueckgaengig` | Undoes everything Claude did for its last request |
| `fl_aussehen_pruefen` | Checks whether FL's theme or window layout changed (read-only) |
| `fl_kalibrieren` | Re-learns where FL's windows are after such a change (moves the pointer, never clicks) |

The tool names and the server's own messages are in German. You can ignore that: Claude talks to you in your language.

</details>

<details>
<summary><b>Better answers with FL's manual</b></summary>

The manual isn't part of this repository. You can build a local search index from Image-Line's website for your personal
use. It takes about six minutes and reads at most two pages per second.

```
uv run tools/build_manual_index.py        # macOS
uv run python windows/handbuch.py         # Windows
```

</details>

## License

MIT, see [LICENSE](LICENSE). The function descriptions taken from the FL Studio API Stubs are under LGPL-3.0, details and
credits are in [NOTICE](NOTICE). FL Studio is a trademark of Image-Line Software, Claude is a trademark of Anthropic.
