# Windows-Ebene des Katalogs

Der Katalog aller FL-Aktionen ist der des Mac (`data/catalog/`). Hier steht nur, was unter Windows anders ist.
Geladen wird das von `src/fl_mcp/windows/katalog.py`, aber nur, wenn der Windows-Teil eingeschaltet ist
(`fl_mcp.windows.einschalten()`, das macht der Windows-Startbefehl). Der Mac sieht diese Dateien nie.

## Form

Jede `*.json` in diesem Ordner:

```json
{
  "ersetzen": {
    "<id>": {"vorher": {"shortcut_mac": "cmd+s"}, "nachher": {"shortcut_mac": "ctrl+s"}}
  },
  "aus": {
    "<id>": "Grund in Klartext, warum es das unter Windows nicht gibt"
  }
}
```

- `vorher` und `nachher` nennen dieselben Felder eines Eintrags (`catalog.Action`, nicht `id`).
- `vorher` hält fest, worauf sich die Änderung bezieht. Hat die Mac-Seite den Eintrag inzwischen anders, bricht das Laden
  mit id und Feld ab. Dann die Windows-Änderung neu prüfen.
- `aus` löscht nicht still: Der Grund erscheint in der Antwort „Unbekannte Aktion: … (unter Windows aus: Grund)“.
- Jede id darf in allen Dateien zusammen nur einmal vorkommen. Eine unbekannte id bricht das Laden ab.
- Plugin-Einträge (`plugin.<slug>.param.<i>`, `plugin.<slug>.klick.<element>`) gehen genauso.

## Nebenan

- `data/windows/clickmaps/`: Klick-Karten unter Windows (Form wie `data/clickmaps/`). Die Mac-Karten gelten hier nicht,
  weil Schrift, Rahmen und Bilder anders aussehen.
- `data/windows/fenster/`: Dialog-Tabelle `dialoge.json` und Referenzbilder unter Windows (Form wie `data/fenster/`).

Solange dort nichts liegt, melden Karten und Dialog-Prüfung laut „fehlt“, nie still die Mac-Fassung.
