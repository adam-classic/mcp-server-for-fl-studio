> [!WARNING]
> **BETA: Das hier ist eine Testversion.** Sie kann Fehler haben und in deinem Projekt etwas ändern, das du nicht wolltest.
> **Speicher dein Projekt, bevor du Claude daran arbeiten lässt.**

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-de-dark.svg">
    <img src="docs/assets/banner-de-light.svg" width="100%" alt="MCP Server for FL Studio. Jemand tippt: Gib jedem Sound eine eigene Mixer-Spur. Pack Reeverb 2 auf die Instrumente, Mix auf 30 %. Fünfzehn Sounds verlassen den übersteuerten Master und bekommen eigene benannte Mixer-Spuren, dann bekommen die fünf Instrumente Hall mit 30 %.">
  </picture>
</p>

<h1 align="center">Sprich mit FL Studio in deinen eigenen Worten (Beta)</h1>

<p align="center">
  <img alt="macOS und Windows" src="https://img.shields.io/badge/macOS_%7C_Windows-0B1747?style=flat-square">
  <img alt="FL Studio 2026" src="https://img.shields.io/badge/FL_Studio-2026-1F52F5?style=flat-square&labelColor=0B1747">
  <img alt="Gemacht für Claude Code" src="https://img.shields.io/badge/gemacht_f%C3%BCr-Claude_Code-1F52F5?style=flat-square&labelColor=0B1747">
  <a href="LICENSE"><img alt="Lizenz: MIT" src="https://img.shields.io/badge/Lizenz-MIT-1F52F5?style=flat-square&labelColor=0B1747"></a>
</p>

<p align="center">
  <a href="#installieren">Installieren</a> &nbsp;&nbsp; <a href="#was-du-sagen-kannst">Was du sagen kannst</a> &nbsp;&nbsp; <a href="#dein-projekt-bleibt-sicher">Sicherheit</a> &nbsp;&nbsp; <a href="#so-funktioniert-es">So funktioniert es</a> &nbsp;&nbsp; <a href="README.md">English</a>
</p>

<p align="center">
  <a href="https://ko-fi.com/adam_classic"><img src="docs/assets/tip-de.svg" height="40" alt="Schick mir auf Ko-fi einen Taler"></a>
</p>

Das hier ist ein [MCP](https://modelcontextprotocol.io)-Server für FL Studio, also ein kleines Programm, das Claude mit
dem FL Studio auf deinem Rechner verbindet. Du schreibst oder diktierst, was du willst, und Claude übernimmt die Klicks in FL: Es fügt
den Effekt ein, legt den Kanal auf die richtige Spur oder richtet den Sidechain ein. Oder du fragst, wie etwas geht, und
bekommst das Tastenkürzel und den Weg durchs Menü.

> **Ein unabhängiges, kostenloses Hobby-Projekt, nicht mit Image-Line oder Anthropic verbunden.** Getestet ist es nur mit
> Claude Code. Andere KI-Programme, die MCP-Server können, gehen vielleicht auch, eine Garantie gibt es nicht.

## Was du sagen kannst

| Du schreibst | Was passiert |
|---|---|
| *Füll bei der Kick jeden vierten Step.* | Die Steps werden im Channel Rack gesetzt. |
| *Die Kick soll den Reese Bass per Sidechain ducken.* | Die Bass-Spur bekommt einen Fruity Limiter, und die Kick wird mit seinem Sidechain-Eingang verbunden. |
| *Mach einen Bus aus Kick, Snare und Hat und nenn ihn Drums.* | Die drei Spuren laufen über eine neue Mixer-Spur namens Drums. |
| *Wo finde ich die Riff Machine?* | Du bekommst den Menüweg und das Tastenkürzel. In deinem Projekt ändert sich nichts. |
| *Der Gesang soll klingen, als wär er in einer Kirche.* | Claude schlägt dir FLs eigene Hall-Effekte vor und fragt, bevor es einen einfügt. |
| *Mach das rückgängig.* | Was Claude für deinen letzten Auftrag getan hat, wird in einem Schritt zurückgenommen. |

Claude erreicht rund 850 Aktionen in FL und versteht Deutsch, Englisch und jede andere Sprache, die es spricht. Melodien
und Songaufbau bleiben bei dir, deinen Track schreibt es nicht.

## Installieren

Füg das hier in Claude Code ein:

```
Installier mir diesen MCP-Server und sag Bescheid, wenn ich dran bin:
https://github.com/adam-classic/mcp-server-for-fl-studio
```

Claude fragt dich zuerst, in welcher Sprache du mit ihm und FL Studio reden willst, **Englisch oder Deutsch**. Ohne
Antwort gilt Englisch. Dann folgt es der Anleitung für dein System und fragt dich nur nach den paar Schritten, die du
selbst machen musst, zum Beispiel Freigaben und FLs MIDI-Einstellungen. Willst du es lieber selbst machen, nimm dieselben Anleitungen:
[macOS](docs/install-mac.md), [Windows](docs/install-windows.md) (auf Englisch).

**Du brauchst**

- FL Studio 2026 (getestet mit 26.1 und 26.2), auf Deutsch oder Englisch
- macOS (getestet mit macOS 27) oder Windows (getestet mit 1920 × 1080 bei 100 % Skalierung, andere Skalierung geht noch nicht)
- [Claude Code](https://code.claude.com) und [uv](https://docs.astral.sh/uv/), das Python und alles Weitere holt
- Unter Windows zusätzlich [loopMIDI](https://www.tobias-erichsen.de/software/loopmidi.html), ein kostenloses virtuelles MIDI-Kabel

## Dein Projekt bleibt sicher

- **Vor dem Löschen und Überschreiben wirst du gefragt.** Claude Code zeigt dafür einen Knopf, den Claude nicht selbst
  drücken kann.
- **Ein Auftrag, ein Rückgängig.** Was Claude für einen Auftrag getan hat, nimmst du in einem Schritt zurück. Manche
  Schritte kann FL selbst nicht zurücknehmen. War so einer dabei, erfährst du, welcher.
- **FL hört nur auf Claude.** Jeder Befehl ist mit einem Schlüssel unterschrieben, der auf deinem Rechner angelegt wird.
  Alles andere auf demselben MIDI-Anschluss wird ignoriert.
- **Der Server selbst bleibt offline.** Er läuft auf deinem Rechner und lädt nichts hoch, auch nicht das kurze Protokoll
  über FL-Dialoge, die er nicht kannte. Claude sieht aber, was es aus deinem Projekt liest, zum Beispiel Spurnamen und
  Bilder von FLs Fenstern, so wie alles andere in deinem Chat.
- **Bewusst nicht eingebaut:** alles mit Geld, Konten oder Internet und das Beenden von FL.

Speichere dein Projekt, bevor du anfängst. Der Server speichert nur, wenn du es ausdrücklich verlangst.

## Updates und Feedback

Schalte einmal die automatischen Updates ein: In Claude Code `/plugin` eingeben, **Marketplaces** öffnen, `fl-studio-mcp`
wählen und Auto-Update anschalten. Bei Plugins von außerhalb lässt Claude Code das von sich aus aus. Was neu ist, steht
unter [Releases](https://github.com/adam-classic/mcp-server-for-fl-studio/releases) (auf Englisch). Ab und zu braucht ein
Update auch ein neues Skript in FL. Dann steht es dort dabei, und den Befehl findest du in der Anleitung für dein System.

Etwas geht nicht oder eine Funktion fehlt?
[Sag es uns hier](https://github.com/adam-classic/mcp-server-for-fl-studio/issues/new/choose), gern auch auf Deutsch.

## So funktioniert es

Ein Controller-Skript in FL spricht über zwei virtuelle MIDI-Anschlüsse mit dem Server. Alles, was FLs
Skript-Schnittstelle kann, läuft darüber. Für den Rest nutzt der Server Tastenkürzel, FLs Menüs und Klicks. Die richtige
Stelle findet er, indem er FLs Fenster mit kleinen Vergleichsbildern abgleicht. Ist er nicht sicher, hört er auf und
sagt dir Bescheid.

<details>
<summary><b>Die neun Werkzeuge</b></summary>

| Werkzeug | Was es tut |
|---|---|
| `fl_suchen` | Findet FL-Aktionen (mit Tastenkürzel und Menüweg) und Stellen aus FLs Online-Handbuch zu einer Frage |
| `fl_zustand` | Liest das Projekt: Tempo, Kanäle, benutzte Mixer-Spuren, Patterns |
| `fl_ausfuehren` | Führt Aktionen in FL aus, über FLs Skript-Schnittstelle, Tastenkürzel, Menüleiste und Klicks |
| `fl_rezept` | Erledigt mehrere Schritte in einem: Effekt einfügen, Bus anlegen, Sidechain, Automation-Clip |
| `fl_noten` | Schreibt Noten in die Piano Roll eines Kanals |
| `fl_fenster` | Listet FLs Fenster und Dialoge, zeigt sie als Bild, drückt einen Knopf in einem bekannten Dialog |
| `fl_rueckgaengig` | Nimmt alles zurück, was Claude für seinen letzten Auftrag getan hat |
| `fl_aussehen_pruefen` | Prüft, ob sich FLs Theme oder die Anordnung der Fenster geändert hat (nur lesen) |
| `fl_kalibrieren` | Lernt danach neu, wo FLs Fenster liegen (bewegt den Mauszeiger, klickt nie) |

</details>

<details>
<summary><b>Bessere Antworten mit FLs Handbuch</b></summary>

Das Handbuch ist nicht in diesem Repo. Einen lokalen Suchindex kannst du dir für deinen persönlichen Gebrauch aus
Image-Lines Website bauen. Das dauert etwa sechs Minuten und liest höchstens zwei Seiten je Sekunde.

```
uv run tools/build_manual_index.py        # macOS
uv run python windows/handbuch.py         # Windows
```

</details>

## Lizenz

MIT, siehe [LICENSE](LICENSE). Die Funktionsbeschreibungen aus den FL Studio API Stubs stehen unter LGPL-3.0, Einzelheiten
und Quellen in [NOTICE](NOTICE). FL Studio ist eine Marke von Image-Line Software, Claude eine Marke von Anthropic.
