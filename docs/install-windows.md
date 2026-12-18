# Install on Windows

Written for people and for Claude Code. If Claude Code installs it for you, it does the PowerShell steps and asks you
for the steps marked **(you)**.

Tested with FL Studio 2026 (26.1, 26.2) at **100 % display scaling and 1920 × 1080**. With other scaling, menus and
click maps don't match yet. FL has to run in **English or German**; in any other language the server doesn't use FL's
menus or click.

## First: English or German? (you)

**Claude Code: ask this before any other step and wait for the answer.**

> This server works in English and in German. Which language do you want to use with Claude and FL Studio?
>
> Diesen Server gibt es auf Englisch und auf Deutsch. In welcher Sprache möchtest du mit Claude und FL Studio reden?

Without a clear answer it's English. The choice sets the language Claude talks to you in and the text on the button that
asks you before something is deleted or overwritten. It doesn't change FL: the server sees by itself whether FL runs in
English or German. The choice is saved in step 2.

## 1. Tools

In PowerShell:

```powershell
winget install --id Git.Git -e
```
```powershell
winget install --id astral-sh.uv -e
```
```powershell
uv python install 3.12
```

## 2. Get the repository

Not inside a OneDrive folder:

```powershell
git clone -c core.autocrlf=false https://github.com/adam-classic/mcp-server-for-fl-studio.git $HOME\mcp-server-for-fl-studio
```
```powershell
cd $HOME\mcp-server-for-fl-studio; uv sync --locked
```

`core.autocrlf=false` is required; otherwise Git for Windows changes the line endings of many files.

Save the language from the first question, `en` or `de`:

```powershell
uv run python -m fl_mcp.antwortsprache en
```

To change it later, run this again with the other one and restart Claude Code. Updates keep your choice.

## 3. Two virtual MIDI ports

Windows has no built-in virtual MIDI cable. Use loopMIDI by Tobias Erichsen:

```powershell
winget install --id TobiasErichsen.loopMIDI -e
```

**(you)** In loopMIDI, add two ports (type the name bottom left, then **+**), named exactly `Claude FL RX`
(server → FL) and `Claude FL TX` (FL → server). loopMIDI starts with Windows and remembers them.

**Always start loopMIDI before FL.** If FL starts without it, FL resets the controller type of `Claude FL RX` and
doesn't answer. After a Windows restart (for example by updates) the Windows MIDI service can start before loopMIDI;
then run `Restart-Service MidiSrv` in an administrator PowerShell and restart FL.

Check without FL running; both names must appear:

```powershell
uv run python -c "import mido; print(mido.get_input_names(), mido.get_output_names())"
```

## 4. Controller script and key

Quit FL first, then:

```powershell
uv run python windows/install_fl.py
```

The installer copies the controller script `Claude FL` and the Piano Roll script `Claude Notes` into FL's user folder
(normally `Documents\Image-Line\FL Studio`, it follows OneDrive; another folder: environment variable
`FL_MCP_FL_ORDNER`). It never overwrites a file that isn't its own. It also creates the key that signs every command
(`%USERPROFILE%\fl-studio-mcp-daten\midi_schluessel`). Never share this file. A new key: delete the file, run the
installer again, restart FL.

## 5. FL's MIDI settings (you)

Start FL **yourself** (Start menu or taskbar, not as administrator, not from a Claude session), open
**Options › MIDI settings** (F10):

- Input `Claude FL RX`: enable it, controller type **Claude FL**, port **2**.
- Input `Claude FL TX`: leave it off.
- Output `Claude FL TX`: port **2**.
- Output `Claude FL RX`: no port (**---**).

Restart FL once, so it loads the key.

Why yourself: the Claude desktop app is an MSIX package. Settings that FL writes while started from it end up in a
private copy of the registry, and an FL you start normally doesn't see them.

## 6. Add the plugin to Claude Code

In a Claude Code session:

```
/plugin marketplace add adam-classic/mcp-server-for-fl-studio
/plugin install fl-studio-mcp@fl-studio-mcp
```

Or from PowerShell: `claude plugin install fl-studio-mcp --marketplace adam-classic/mcp-server-for-fl-studio`.

Then let uv finish setting up the plugin in PowerShell (up to a minute, longer on a slow connection). Without this, the
first start can take longer than the 30 seconds Claude Code waits, and the server doesn't connect:

```powershell
uv sync --frozen --compile-bytecode --directory ((claude plugin list --json | ConvertFrom-Json) | Where-Object id -eq 'fl-studio-mcp@fl-studio-mcp').installPath
```

Restart Claude Code. Test it by asking: "What's the tempo of my FL project?"

The menu route reads FL's menus with Windows' built-in text recognition. It needs the language pack of your Windows
display language, which is already installed.

## 7. Let the server read your plugin names

With FL open, once after installing:

```powershell
cd $HOME\mcp-server-for-fl-studio; uv run python -c "from fl_mcp import windows; windows.einschalten(); from fl_mcp.windows import pfade; pfade.setzen(); from fl_mcp import names; print(names.plugin_cache_auffrischen())"
```

It takes about five seconds and clicks nothing. It prints `True`. Without this step, "insert a reverb" doesn't find any of
your effects. After you install new plugins, run it again with `plugin_cache_auffrischen(True)`; without `True` it keeps
the existing list.

## 8. Optional: manual index

```powershell
uv run python windows/handbuch.py
```

Reads FL's online manual from image-line.com for your personal use (a few minutes) and writes
`%USERPROFILE%\fl-studio-mcp-daten\manual.db`.

## Updating

**The plugin** updates itself once you turn that on: type `/plugin` in Claude Code, open **Marketplaces**, choose
`fl-studio-mcp` and enable auto-update. A new version is used from the next start of Claude Code. If Claude Code then can't
connect to the server, run the `uv sync` command from step 6 and restart it once more. By hand:
`claude plugin update fl-studio-mcp@fl-studio-mcp`, the same `uv sync` command, then restart Claude Code.

**The script in FL** only needs an update when the [release](https://github.com/adam-classic/mcp-server-for-fl-studio/releases)
says "New FL script". Run this, then restart FL:

```powershell
cd $HOME\mcp-server-for-fl-studio; git pull; uv sync --locked; uv run python windows/install_fl.py
```

## When something doesn't work

- **Claude Code can't connect to the server (timeout) after installing or updating:** The first start was still setting
  things up. Run the `uv sync` command from step 6, then restart Claude Code.
- **"FL doesn't answer":** Is loopMIDI running, and is `Claude FL RX` still set to controller type `Claude FL`? After a
  new install of the script, restart FL.
- **Removing or replacing an effect fails:** Make the mixer fill the whole width of FL's workspace (the area next to the
  Browser), close plugin windows that cover it, then try again.
- **"FL ist neu … damit habe ich noch nicht getestet":** Your FL version isn't the one this server was last tested with
  (on Windows: 26.2, build 5858). Nothing is blocked because of it, most things still work.
- **"FL antwortet auf der RX-Leitung statt auf TX":** FL sometimes assigns the output `Claude FL RX` by itself. Everything
  still works. To get rid of the note, set that output back to **---** (step 5).
- **Clicks in the wrong place:** check that display scaling is 100 %. After changing FL's theme or layout, ask the AI
  to calibrate (`fl_kalibrieren`).
