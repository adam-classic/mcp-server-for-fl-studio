# Install on macOS

Written for people and for Claude Code. If Claude Code installs it for you, it does the terminal steps and asks you
for the steps marked **(you)**.

Tested on macOS 27 with FL Studio 2026 (26.1, 26.2). FL has to run in **English or German**; in any other language the
server doesn't use FL's menus or click.

## First: English or German? (you)

**Claude Code: ask this before any other step and wait for the answer.**

> This server works in English and in German. Which language do you want to use with Claude and FL Studio?
>
> Diesen Server gibt es auf Englisch und auf Deutsch. In welcher Sprache möchtest du mit Claude und FL Studio reden?

Without a clear answer it's English. The choice sets the language Claude talks to you in and the text on the button that
asks you before something is deleted or overwritten. It doesn't change FL: the server sees by itself whether FL runs in
English or German. The choice is saved in step 2.

## 1. Tools

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) if you don't have it. Then:

```bash
uv python install 3.12
```

## 2. Get the repository

```bash
git clone https://github.com/adam-classic/mcp-server-for-fl-studio.git ~/mcp-server-for-fl-studio
cd ~/mcp-server-for-fl-studio
uv sync --locked
```

Save the language from the first question, `en` or `de`:

```bash
uv run python -m fl_mcp.antwortsprache en
```

To change it later, run this again with the other one and restart Claude Code. Updates keep your choice.

## 3. Two virtual MIDI ports (you)

macOS has a built-in virtual MIDI cable, the IAC driver.

1. Open **Audio MIDI Setup** (in Applications › Utilities), menu **Window › Show MIDI Studio**.
2. Double-click **IAC Driver**, tick **Device is online**.
3. Add two ports (the **+** below the list) and name them exactly `Claude FL RX` (server → FL) and `Claude FL TX`
   (FL → server). Click **Apply**.

## 4. Controller script and key

Quit FL first, then:

```bash
uv run tools/install_fl.py
```

The installer copies the controller script `Claude FL` and the Piano Roll script `Claude Notes` into
`~/Documents/Image-Line/FL Studio/Settings/`. It never overwrites a file that isn't its own. It also creates the key
that signs every command (`~/Library/Application Support/fl-studio-mcp/midi_schluessel`). Never share this file.
A new key: delete the file, run the installer again, restart FL.

## 5. FL's MIDI settings (you)

Start FL, open **Options › MIDI settings** (F10):

- Input `Claude FL RX`: enable it, controller type **Claude FL**, port **2**.
- Output `Claude FL TX`: port **2**.
- Output `Claude FL RX`: no port (**---**).

Restart FL once, so it loads the key.

## 6. Permissions (you)

The server reads FL's menu bar and takes pictures of FL's windows. In **System Settings › Privacy & Security**, allow
both for the app that starts the server: the Claude app, or your terminal app if you use Claude Code in a terminal.

- **Accessibility**
- **Screen & System Audio Recording**

macOS asks for a restart of that app after a change.

## 7. Add the plugin to Claude Code

In a Claude Code session:

```
/plugin marketplace add adam-classic/mcp-server-for-fl-studio
/plugin install fl-studio-mcp@fl-studio-mcp
```

Or from the shell: `claude plugin install fl-studio-mcp --marketplace adam-classic/mcp-server-for-fl-studio`.
Restart Claude Code. Test it by asking: "What's the tempo of my FL project?"

## 8. Let the server read your plugin names

With FL open, once after installing:

```bash
uv run python -c "from fl_mcp import names; print(names.plugin_cache_auffrischen())"
```

It reads the plugin names from FL's **Add** menu (nothing is clicked), so that "insert a reverb" finds your effects from
the first question on. It prints `True`. The app you run it from needs the Accessibility permission from step 6.
After you install new plugins, run it again with `plugin_cache_auffrischen(True)`; without `True` it keeps the existing list.

## 9. Optional: manual index

```bash
uv run tools/build_manual_index.py
```

Reads FL's online manual from image-line.com for your personal use (about six minutes) and writes
`~/Library/Application Support/fl-studio-mcp/manual.db`.

## Updating

**The plugin** updates itself once you turn that on: type `/plugin` in Claude Code, open **Marketplaces**, choose
`fl-studio-mcp` and enable auto-update. A new version is used from the next start of Claude Code. By hand:
`claude plugin update fl-studio-mcp@fl-studio-mcp`, then restart Claude Code.

**The script in FL** only needs an update when the [release](https://github.com/adam-classic/mcp-server-for-fl-studio/releases)
says "New FL script". Run this, then restart FL:

```bash
cd ~/mcp-server-for-fl-studio && git pull && uv sync --locked && uv run tools/install_fl.py
```

## When something doesn't work

- **Claude Code can't connect to the server (timeout) after installing or updating:** The very first start sets up the
  plugin and can take longer on a slow computer. Restart Claude Code once.
- **"FL doesn't answer":** Is the input `Claude FL RX` still set to controller type `Claude FL`? After a new install of
  the script, restart FL.
- **"FL antwortet auf der RX-Leitung statt auf TX":** FL sometimes assigns the output `Claude FL RX` by itself. Everything
  still works. To get rid of the note, set that output back to **---** (step 5).
- **Menu commands or windows fail:** check both permissions in step 6 for the right app.
- **Clicks in the wrong place after changing FL's theme or layout:** ask the AI to calibrate (`fl_kalibrieren`).
