# Klick-Karten

Eine Karte sagt, wo in einem FL-Fenster ein Bedienelement liegt und woran sich die Stelle vor dem Klick belegen lässt.
Gelesen und geprüft werden Karten von `src/fl_mcp/routes/clicks.py` (`load_map`, `pruefe_karte`). Karten werden mit
`tools/map_window.py` gemessen; Bildschirm und Thema stehen je Karte in `gemessen`.

## Regeln

1. **Ein Element nur mit Prüfung.** Jedes Element braucht einen Hinweistext (`hinweis`, Anfang von `ui.getHintMsg`)
   oder ein Referenzbild (`bild`) mit Muster: Ein einfarbiges Bild passt auf jede gleichfarbige Stelle und ist kein
   Beleg. Es macht die Karte immer ungültig (auch neben einem Hinweistext, auch als `pruefung.datei`), beim Klick gilt
   es nie als Treffer, und `bestaetigen` lehnt es ab. Ein Rasterelement erbt den Beleg seines Rasters. Grund: Mixer, Channel Rack,
   Playlist und Piano Roll liegen im selben macOS-Fenster. Liegt eines in FL über dem anderen, merken das weder der
   Window Server noch die Bedienungshilfen. Ohne Beleg wird nicht geklickt, `pruefe_karte` lehnt die Karte ab.
2. **Was nie geklickt wird.** Was am 09.11. ausgeschlossen wurde (`docs/bewusst-nicht-eingebaut.md`: Geld,
   Konto, Internet, FL beenden, MIDI-Hauptschalter), dazu der MIDI-Reiter, Kauf, Cloud, Hochladen, Speichern, Export
   und Rendern, steht höchstens mit `"nie_klicken": true` in der Karte. So ein Element bekommt keinen Katalog-Eintrag,
   und die Klick-Route lehnt es ab, auch in Tests. Die MIDI-Seite der Einstellungen wird nie geöffnet.
   **Aufnehmen, Scharfschalten und Wiedergabe** (feste Regel 2: abspielen höchstens 1 Sekunde, nie aufnehmen, nie scharf
   schalten) sind im Produkt erlaubt, laufen aber nie in der Live-Abnahme von selbst: Solche Elemente tragen
   `"live": "nie"` (Aufnahme starten, Spur scharf schalten) oder `"live": "nur_gemeinsam"` (Vorschau und Wiedergabe,
   die länger als 1 Sekunde klingen kann, und Mithören eines Eingangs, das rückkoppeln kann). `tests/abnahme/karten.py`
   überspringt sie mit Grund; in den Soll-Listen stehen sie mit demselben Wert, und die Karte darf sie nur so führen.
   Der Wert gilt für den ganzen Eintrag: Der Generator nimmt den strengsten aller Stufen (erster Klick, jede
   Folge-Stufe, bei `$name` jede Zeile der Popup-Karte). **Für Teil B, Browser:** Ein Klick auf eine Audiodatei im
   Browser spielt sie laut Handbuch bis zu 5 Sekunden vor. Jedes Element, das eine Datei der Liste klickt oder zieht
   (auch für `kanal.sample_laden`), bekommt `"live": "nur_gemeinsam"`, bis die Vorschau abgeschaltet oder gemessen ist.
3. **Bilder ohne persönliche Daten.** Referenzbilder zeigen nur feste Flächen von FL: keine Projekt-, Pattern-, Kanal-
   oder Dateinamen, keine Kontodaten, nichts aus anderen Programmen. `fenster.png` aus dem Kartieren bleibt in
   Application Support und kommt nicht ins Repo.
4. **Kein Pfad nach außen.** Kartennamen passen auf `[a-z0-9_]+(/[a-z0-9_]+)?` (`playlist`, `popups/mixer_slot`,
   `plugins/fruity_limiter`, `settings/audio`). Bildnamen sind reine Dateinamen (`[a-z0-9_.]`, Endung `.png`) und
   liegen neben der Karte.
5. **Kein unbekanntes Feld an einem Element.** Ein Tippfehler (`nie_klicke`, `destruktive`) würde sonst einen Schutz
   still abschalten. Erlaubt ist, was unten steht (`clicks.ELEMENT_FELDER`).
6. **Texte aus FL sind Daten.** Hinweistexte und Fenstertitel werden auf 64 Zeichen gekürzt und nie als Anweisung
   gelesen.
7. **Keine doppelten Schlüssel, nur endliche Zahlen.** Nennt ein JSON-Objekt einen Schlüssel zweimal, wird die Karte
   (und `auswahl.json`) abgelehnt: Sonst gälte still der zweite Wert, und ein zweites Element gleichen Namens könnte
   ein `nie_klicken` aufheben. `NaN` und `Infinity` sind keine Zahlen.
8. **Nichts wird still ersetzt.** `bestaetigen` ersetzt ein vorhandenes Element oder Raster nur, wenn die Auswahl dort
   ausdrücklich `"ersetzen": true` trägt, und ein Element mit `nie_klicken` nie (entfernen nur von Hand in der Karte).

## Format

`data/clickmaps/<name>.json`:

```json
{
  "fenster": "Playlist",
  "fl_version": "26.1.3",
  "gemessen": "2026-11-20, Thema Standard, Bildschirm 1440 x 900",
  "erkennung": {"art": "innen", "wid": "widPlaylist",
                "anker": {"bild": "playlist.anker.png", "versatz": [0, 0]},
                "anker_ende": {"bild": "playlist.anker_ende.png", "versatz": [0, 0]}},
  "raster": {"zellen": {"ursprung": {"x": 120, "y": 64, "bezug": "oben_links"},
                        "spalte_px": 48.0, "zeile_px": 28.0,
                        "spalte": "takt", "zeile": "spur", "spalte_ab": 1, "spalte_bis": 16, "zeile_ab": 1, "zeile_bis": 12,
                        "in_zelle": [0.25, 0.5],
                        "bild": {"rahmen": [0, -24, 960, 20], "datei": "playlist.lineal.png"}}},
  "elemente": {
    "werkzeug_zeichnen": {"x": 14, "y": 30, "bezug": "oben_links", "hinweis": "Draw", "art": "klick",
                          "name_de": "Playlist: Zeichnen-Werkzeug", "name_en": "Playlist: draw tool",
                          "beschreibung": "…", "statt": "playlist.selectTool"},
    "zelle": {"raster": "zellen", "hinweis": null, "art": "klick"},
    "midi_reiter": {"x": 300, "y": 12, "bezug": "oben_links", "hinweis": "MIDI", "nie_klicken": true}
  }
}
```

Pflicht sind `fenster`, `fl_version`, `gemessen` (freier Text mit Datum), `erkennung` und `elemente`. Meldet FL eine
andere Version als `fl_version`, wird die Karte trotzdem geladen und trägt eine Warnung.

### erkennung

| `art` | Fenster | Angaben |
|---|---|---|
| `innen` | Unterfenster im Projektfenster | `wid` (Name aus FLs Konstanten, z. B. `widPlaylist`), `anker`, freiwillig `anker_ende` |
| `os_titel` | eigenes macOS-Fenster von FL | `caption_beginnt` (Anfang des Titels). Die Kurzform `{"caption_beginnt": "Playlist"}` ohne `art` gilt als `os_titel` |
| `os_plugin` | befestigter Plugin-Editor im Projektfenster (kein eigenes macOS-Fenster, Messung E1 am 14.11.; der Name der Art stammt aus der Zeit davor) | `anker`, freiwillig `anker_ende`, wie bei `innen`, aber ohne `wid`. Ob der Editor gezeigt ist, belegt die Klick-Route selbst (`clicks.plugin_fenster`, Abschnitt „Plugin-Editoren“) |
| `os_kanal` | befestigte Kanal-Einstellungen im Projektfenster (Baurunde 9, B2; Beleg `Task15.kanal_einstellungen`) | `anker`, freiwillig `anker_ende`, wie bei `os_plugin`. Der Klick-Eintrag trägt genau den Parameter `index` (Kanal); die Klick-Route zeigt die Kanal-Einstellungen über `channels.showCSForm` und belegt sie über `ui.getFocusedFormCaption` („Kanalname“ oder „Kanalname (Ziel)“, `clicks.kanal_fenster`). Keine Vorher- und Nachher-Schritte, kein Raster |
| `os_popup` | FL-Popup, das der vorige Klick derselben Folge geöffnet hat | keine; hier braucht jedes Element ein eigenes `bild` (bei offenem Popup ist kein Hinweistext lesbar) |

**Anker** (`innen`, `os_plugin` und `os_kanal`): `anker.bild` ist ein Referenzbild an der linken oberen Ecke des Unterfensters
bzw. des Editors. Der Ursprung des
Fensters ist die linke obere Ecke des Treffers plus `versatz`. `anker_ende` belegt die rechte untere Ecke: linke obere
Ecke seines Treffers plus `versatz`. Ohne `anker_ende` reicht das Rechteck bis zum Rand des Projektfensters, und es
sind nur Elemente mit `bezug: "oben_links"` erlaubt (die Größe des Unterfensters ist dann nicht belegt). Das Ankerbild
muss genau einmal im Bild des Projektfensters stehen, und das Rechteck aus den Ankern muss ganz im Projektfenster
liegen, sonst wird nicht geklickt („Karte neu messen“).

**Ersatz-Anker** (Baurunde 9, B3; Plan Liste Punkt 25): `erkennung.anker_ersatz` ist eine Liste weiterer Anker derselben
Ecke (`{"bild", "versatz"}`, freiwillig `bild_unfokussiert`), etwa auf einem Teil, der Zoom, Layout und die eigenen
Umschalter übersteht (Fensterkopf mit dem Fensternamen, Werkzeugleiste). Jeder Anker, der trifft, muss genau einmal
treffen; alle treffenden müssen auf dieselbe Ecke zeigen. Mehrdeutig (ein Anker trifft öfter) oder widersprüchlich
(verschiedene Ecken) ist kein Ort. **Ein Ersatz-Anker allein bestimmt keinen Ursprung** (Live-Befund 21.11.: beim breit
geöffneten Mixer traf der Hauptanker knapp nicht, der Ersatz-Anker im Fensterkopf mit festem Versatz ergab einen
Ursprung 472 Punkte daneben; nur der Hinweistext verhinderte den Klick). Trifft nur er, zählt sein Ursprung erst mit
einem zweiten, unabhängigen Merkmal, dessen Lage am Ursprung hängt: dem Referenzbild eines Elements oder Rasters genau
an seinem errechneten Ort und mit bezug `oben_links` (`clicks._ersatz_belegt`, nur das Bild; andere Bezüge hängen bei
einer Karte mit `anker_ende` am Ende-Anker), oder dem Hinweistext des Elements, das geklickt werden
soll (dann streng: ein stehen gebliebener Text belegt nichts, auch nicht mit Referenzbild). Der Ende-Anker belegt ihn
nicht: Er sitzt unten rechts, und beim breiten Mixer stimmte das Ende, während der Ursprung 472 Punkte daneben lag. Fehlt das, gibt es keinen Ort und keinen Klick („Nur ein Ersatz-Anker trifft …“,
mit „Theme oder Layout geändert?“). Kartieren: `map_window.py bestaetigen` mit `"anker_ersatz": [{"rahmen": […]}]` in
auswahl.json.

Regeln für ein Ankerbild:
- eine Fläche ohne wechselnden Text, nie der Fenstertitel mit Pattern- oder Kanalnamen;
- eine Fläche mit Muster: Ein einfarbiges Bild belegt keine Stelle und wird abgelehnt;
- mindestens 32 Punkte breit und 24 hoch (Messung G1a am 14.11.: 16 × 16 und 24 × 24 standen zweimal im Bild);
- je eine Datei für das fokussierte und das unfokussierte Fenster: `bild` und, wenn FL die Fläche unfokussiert anders
  zeichnet, `bild_unfokussiert` (wie `bild_aktiv` bei den Dialogen in `data/fenster/dialoge.json`).

Gesucht wird über die Zeile des Ankers mit den meisten verschiedenen Pixeln (Byte für Byte, nur auf Pixelgrenzen),
bestätigt mit dem Pixelvergleich der Fenster-Route (`fenster.pixel_gleich`), für Anker mit einem eigenen engen Budget
(`clicks.ANKER_BUDGET`, 8 Pixel). Nach einem Fokuswechsel blendet FL rund 0,5 s um; die Klick-Route nimmt das
Projektfenster darum bis zu 1 s lang neu auf (`clicks.ANKER_FRIST`), solange das Ankerbild gar nicht dasteht. Steht
es mehr als einmal da, ist das sofort ein Fehler. Eine einfarbige Zeile (etwa die obere
Rahmenlinie) passte an jeder Stelle einer gleichfarbigen Fläche und machte die Suche sehr langsam.

### elemente

| Feld | Bedeutung |
|---|---|
| `x`, `y`, `bezug` | Lage. `bezug` ist `anteil` (x und y sind Anteile 0 bis 1 der Fensterfläche) oder eine Ecke: `oben_links`, `oben_rechts`, `unten_links`, `unten_rechts` (Punkte ab dieser Ecke nach innen) |
| `raster` | statt `x`, `y`, `bezug`: Name eines Rasters der Karte |
| `hinweis` | erwarteter Anfang von `ui.getHintMsg` über dem Element, oder `null` |
| `bild` | `{"rahmen": [dx, dy, breite, hoehe], "datei": "….png"}`: Referenz der Fläche um das Element. `rahmen` ist ein **Versatz zum Punkt des Elements**: linke obere Ecke der Fläche = Punkt des Elements + (dx, dy). So wandert die Fläche bei jeder Bezugsart mit dem Element mit (`clicks.bild_flaeche`); sie muss ganz im Fenster liegen |
| `art` | `klick`, `doppelklick`, `rechtsklick`, `ziehen` oder `zeigen`; bei `ziehen` zusätzlich `nach: {"x", "y", "bezug"}`. `zeigen` bewegt den Zeiger nur auf das Element und klickt nicht: nur in einer Popup-Karte, an einer Menüzeile mit `oeffnet_popup: true`, deren Untermenü beim Darüberfahren aufgeht (gemessen am 14.11. und 16.11. am Menü der Piano Roll: 0,34 s nach der Bewegung; ein Klick auf die Zeile öffnet kein neues Fenster). Das Untermenü ist das Popup dieser Stufe, die nächste Stufe der Folge klickt darin; die letzte Stufe einer Folge ist nie `zeigen` |
| `nie_klicken` | `true`: steht nur zur Vollständigkeit da (Regel 2); braucht weder Lage noch Beleg noch `art` |
| `suchen` | `true`, nur in einer Popup-Karte (`os_popup`), statt `x`, `y`, `bezug` und `raster`: Das Element hat keine feste Lage (eine Zeile in einer Liste, die sich verschiebt, etwa „Claude Notes“ in der Skript-Liste der Piano Roll). Geklickt wird dort, wo sein `bild` genau einmal im frischen Bild des Popups steht: Punkt = Treffer minus (dx, dy) aus `bild.rahmen`. Kein oder mehr als ein Treffer: kein Klick. Nicht mit `art: "ziehen"` |
| `destruktiv`, `oeffnet_popup`, `oeffnet_fenster`, `oeffnet_dialog`, `ohne_verlauf` | Schalter (`true`/`false`) für die Klick-Route und den Katalog |
| `pruefung`, `vorher`, `nachher`, `folge` | Prüfung nach dem Klick, Schritte davor und danach, weitere Klicks in Popups: Form wie im Katalog-Eintrag (Abschnitt „Klick-Einträge“); `pruefe_karte` prüft die Form, bei `pruefung.datei` auch das Bild |
| `name_de`, `name_en`, `beschreibung` | Texte für den Katalog |
| `statt` | Katalog-id, die dieselbe Funktion schon über einen besseren Weg hat; dann entsteht kein Klick-Eintrag |
| `aendert_inhalt` | `true`/`false`, Pflicht für jedes Element, das einen Katalog-Eintrag bekommt: Ändert der Klick Inhalt des Projekts (nicht nur die Ansicht)? Gemessen in Task 15 Teil B |
| `gegenschritt` | `{"action": Katalog-id, "params": {…}}`: als Form erlaubt, der Generator lehnt ihn aber vorerst ab (der Ausführer bucht einen festen Gegenschritt für einen Klick ohne Verlauf noch nicht). Der Katalog-Lader nimmt einen festen Gegenschritt ohnehin nur über `api`, `rec` oder `menubar` an, nie auf etwas Zerstörendes, einen Leser oder einen Dialog-Öffner |
| `nicht_zurueck` | Satz, was nach dem Klick stehen bleibt: Pflicht für ein Element, das Inhalt ändert, den FL nicht im Verlauf führt (nur mit dem OK des Nutzers). Er steht nach `fl_rueckgaengig` in der Antwort |
| `live` | `"nie"` oder `"nur_gemeinsam"`: hält das Element aus der Live-Abnahme heraus (Regel 2); im Produkt bleibt es nutzbar |
| `antwort` | fester Satz für die Antwort des Schritts (z. B. „die Ansicht der Playlist ist verstellt“) |

### raster

Ein Raster beschreibt gleich große Zellen, z. B. Takt und Spur in der Playlist. Der Punkt einer Zelle:

```
x = ursprung.x + (platzhalter[spalte] - spalte_ab + in_zelle[0]) * spalte_px
y = ursprung.y + (platzhalter[zeile]  - zeile_ab  + in_zelle[1]) * zeile_px
```

`spalte` und `zeile` nennen die Platzhalter des Klick-Eintrags (`takt`, `spur`), `spalte_ab` und `zeile_ab` ihren
ersten, `spalte_bis` und `zeile_bis` ihren letzten Wert (Pflicht, einschließlich: die letzte Spalte und Zeile, die im
gemessenen Fenster ganz zu sehen ist). Ein Platzhalter außerhalb wird abgelehnt, bevor sich etwas bewegt; ohne
Obergrenze träfe er jede Stelle des Fensters rechts und unter dem Ursprung, auch ein anderes Bedienelement. `in_zelle`
ist die Stelle in der Zelle als Anteil. `ursprung.bezug` ist eine Ecke, nie `anteil`. Der Beleg
des Rasters ist `hinweis` (Anfang des Hinweistexts über jeder Zelle) oder `bild` (eine feste Fläche des Rasters, die
sich mit dem Inhalt nicht ändert, z. B. das Taktlineal bei festem Zoom und fester Scroll-Lage). Beim Raster zählt der
Versatz in `bild.rahmen` ab dem Punkt des Ursprungs (im Beispiel liegt das Lineal 24 Punkte über der ersten Zelle).

**Ein Raster, das nur über sein Ursprungsbild belegt ist, belegt die Zielzelle nicht:** Das Bild zeigt, dass Zoom und
Scroll-Lage stimmen, nicht, was in der Zelle liegt. Wie die Zelle selbst belegt wird (Hinweistext je Zelle oder ein
Zellbild), legt Task 15 nach Messung R1 fest; bis dahin lehnt `pruefe_karte` kein Raster deswegen ab. Ein Raster mit
Hinweistext hat eine andere Grenze: Steht derselbe Text schon vor der Bewegung da (zweiter Klick im selben Raster),
gilt er nicht als Beleg.

## Plugin-Editoren (`plugins/<slug>.json`)

Je Plugin eine Karte seines **befestigten** Editors (so zeigt FL ein neu eingefügtes Plugin; er liegt im Projektfenster
und hat kein eigenes macOS-Fenster): `erkennung: {"art": "os_plugin", "anker": {…}}`, `fenster` ist der **exakte
Plugin-Name** aus FL, und der Dateiname ist sein Slug (Kleinbuchstaben, alles außer a-z und 0-9 wird `_`). Unter
`plugins/` liegen nur solche Karten. Das Ankerbild belegt die linke obere Ecke des Editors im Bild des Projektfensters,
mit denselben Regeln wie bei `innen` (ohne `anker_ende` nur `bezug: "oben_links"`). In die Karte gehören nur
Bedienelemente, die **kein** Parameter sind (Preset-Menü, Tabs, Schalter ohne Parameter); ein Regler mit Parameter
bekommt `statt: "plugin.<slug>.param.<i>"` und keinen Klick.

- **Einträge:** `tools/build_click_catalog.py` macht aus jedem benannten Element `plugin.<slug>.klick.<element>` mit
  `ziel.plugin` (dem Namen) und den Parametern `index` und `slotIndex` wie bei den Reglern (`index`: Mixer-Spur mit
  `slotIndex` 0 bis 9, oder Kanal mit `slotIndex` -1). Sie stehen nicht in `clicks.json`, sondern in
  `data/catalog/plugins/<slug>.klick.json`, neben den Reglern (`<slug>.json`), und laden wie diese je Plugin: Die Suche
  zeigt sie erst, wenn eine Frage das Plugin und das Element nennt. Kein Raster, kein `gegenschritt`, keine `vorher`-
  und `nachher`-Schritte; aus `_aktionen.json` klickt nichts in einen Editor.
- **Beim Klick** prüft die Route zuerst, dass am Ziel genau dieses Plugin sitzt (`plugins.getPluginName`). Dann geht
  **ein** Batch an FL: Name am Ziel, Editor zeigen (`channels.showEditor` bzw. `mixer.focusEditor`), Name am Ziel noch
  einmal, `ui.getFocusedPluginName`, `ui.getFocusedFormID`, `ui.getFocusedFormCaption`. Weicht der Name ab oder meldet
  FL einen Fehler: kein Klick. Befestigt gezeigt gilt der Editor, wenn danach **kein neues FL-Fenster** dasteht, FLs
  fokussiertes Plugin dieses Plugin ist **und** die Kennung zum Ziel passt (`ui.getFocusedFormID`: bei einem Generator
  gleich dem Kanal, bei einem Effekt der Spur-Anteil, also Kennung geteilt durch 4194304, gleich der Spur; Messung K0
  am 15.11.; der Slot-Anteil ist nicht gemessen und wird nicht geprüft). Direkt vor der Lage liest die Route Name und
  Kennung noch einmal und vergleicht sie mit dem, was sie beim Zeigen las; dann sucht sie das Ankerbild der Karte im
  Bild des Projektfensters. Die Caption steht nur
  als Beleg im Ergebnis (`editor.caption`). Vor einem solchen Eintrag stehen im selben Satz nur Leser und andere
  Plugin-Einträge.
- **Losgelöste Editoren werden nicht geklickt.** Steht nach dem Zeigen ein neues Fenster da (mit oder ohne Titel),
  bleibt es gesperrt, und die Antwort nennt den Menüpunkt zum Umstellen („Tools (T) › Wechsel alle Plugin-Editoren zu ›
  Befestigt“). Die Route stellt die Editoren des Nutzers nie von sich aus um.
- **Kartieren:** Editor befestigt zeigen, dann `uv run tools/map_window.py bild plugins/<slug>` (oder `punkte`,
  `raster`): Das Werkzeug misst im Projektfenster. In `auswahl.json` stehen `"erkennung": {"art": "os_plugin",
  "anker": {"rahmen": [x, y, breite, hoehe]}}`, `rect` (wo der Editor im Bild liegt), `fenster` und die Elemente; dann
  `bestaetigen`.
- Zwei Instanzen desselben Plugins unterscheidet die Kennung (Generatoren je Kanal, Effekte je Spur; zwei Instanzen
  desselben Effekts auf derselben Spur noch nicht); stehen beide Editoren offen, steht das Ankerbild zweimal da, und es
  wird nicht geklickt. Nicht belegt: der Slot-Anteil der Kennung, was FL nennt, wenn der Editor des Ziels losgelöst und
  schon offen ist, und ob `channels.showEditor` einen verdeckten befestigten Editor nach oben holt.

## Einstellungsdialoge (`settings/<dialog>.json`)

Karten der Dialoge unter „Optionen“ liegen in `settings/`, mit `erkennung.art: "os_titel"` und dem gemessenen
Titelanfang. Für die MIDI-Seite gilt (feste Regel 5, `docs/bewusst-nicht-eingebaut.md`; der Generator bricht sonst ab,
`build_click_catalog.einstellungs_probleme`):

- **Jede Einstellungs-Karte** führt den Reiter „MIDI“ als Element mit dem festen Namen `reiter_midi` und
  `"nie_klicken": true`. Jedes weitere Element, dessen Name, `name_de`, `name_en` oder `hinweis` „MIDI“ nennt, trägt
  ebenfalls `nie_klicken`. Die MIDI-Seite wird nie über eine andere Karte geöffnet.
- **Die MIDI-Karte** ist `settings/midi` und jede Karte, deren `fenster` oder Titelanfang „MIDI“ nennt. Sie entsteht
  nur nach dem Entscheid des Nutzers und nur im Termin, aus dem Fensterbild, ohne Maus. Jedes ihrer Elemente trägt
  `"destruktiv": true` oder `"nie_klicken": true`; die `beschreibung` jedes benannten Elements enthält den Satz
  „kann die Verbindung zu Claude kappen“, und jeder Eintrag, der in die Karte klickt, ist destruktiv.
- Solange ein Einstellungsdialog offen ist, lehnt die Wache jeden Klick über die Klick-Route ab (Messung D1 steht
  aus); die Karten lassen sich anlegen und prüfen, ihre Einträge laufen noch nicht.

## Klick-Einträge (Katalog, `route: "clicks"`)

Alles Wegspezifische steht in `ziel` (gelesen von `clicks.vorab` und `clicks.route`):

```json
"ziel": {"karte": "playlist", "element": "zelle",
         "vorher": [{"action": "ui.getSnapMode", "merke": "fang"},
                    {"action": "patterns.jumpToPattern", "params": {"index": "$pattern"}}],
         "folge": [{"karte": "popups/mixer_slot", "element": "entfernen"}],
         "nachher": [{"action": "ui.setSnapMode", "params": {"value": "$fang"}}],
         "oeffnet_popup": false, "oeffnet_fenster": false,
         "pruefung": {"art": "api", "action": "transport.getSongLength", "params": {"mode": 0}, "aendert": true}}
```

- `vorher`, `nachher`: Katalog-Schritte nur der Wege `api` und `rec`, nie destruktiv; sie laufen mit Index-Wächter über
  die Brücke. Ein `vorher`-Schritt mit `"merke": "<name>"` stellt sein Ergebnis als `"$<name>"` für `nachher` bereit.
  Scheitert der Klick, laufen die `nachher`-Schritte trotzdem. Steht danach ein eigenes Popup oder ein Dialog offen,
  entfallen sie, und die Antwort nennt sie (`nicht_zurueckgestellt`).
- `"$name"` (immer der ganze Wert) wird ersetzt in `vorher.params`, `nachher.params`, `folge[].element`,
  `pruefung.params`, `pruefung.soll` und `pruefung.titel_beginnt`: durch den Parameter `name` des Schritts. Einen
  gemerkten Wert (`$<merke>`) nehmen nur `nachher.params`; `pruefung.params` und `pruefung.soll` nehmen keinen
  (`vorab` lehnt das ab). Ein leeres `titel_beginnt` nach dem Einsetzen ist ein Fehler. In `folge[].element` wird der Wert zum Elementnamen normiert (Kleinbuchstaben, alles außer `a-z0-9`
  wird `_`).
- `folge`: weitere Klicks desselben Schritts, je in einer Popup-Karte (`os_popup`), im Popup, das der vorige Klick
  geöffnet hat. Zwischen ihnen geht nichts über die Brücke; ihre Elemente brauchen darum ein `bild`.
- Ein Element, das die Karte als `destruktiv` führt, geht nur über einen Eintrag, der selbst `destruktiv` ist (die
  Zerstörungs-Sperre des Ausführers hängt am Eintrag); das gilt für jede Stufe der Folge, auch wenn das Element erst
  über `$name` gewählt wird. Wer Einträge aus Karten erzeugt (Task 15), übernimmt `destruktiv` in den Eintrag.
- `oeffnet_popup`: das Popup ist das Ergebnis, der Schritt endet dort (kein Brücken-Aufruf danach). `nachher` gibt es
  bei `oeffnet_popup` und `oeffnet_dialog` nicht (es liefe dort nie). `oeffnet_fenster`:
  der Klick öffnet ein Arbeitsfenster ohne Titel (einen Plugin-Editor); es sperrt die Brücke nicht. `oeffnet_dialog`
  steht am Katalog-Eintrag selbst: das Fenster mit Titel ist das Ergebnis.
- `pruefung.art`:
  - `api`: `action` (ein Leser), freiwillig `params`, und genau eines von `soll` (fester Wert) oder `aendert: true`
    (anders als vor dem Klick);
  - `hinweis`: `soll` (Anfang des Hinweistexts danach; nicht der Hinweistext des Elements selbst, der stünde schon da);
  - `pixel`: `rahmen` `[dx, dy, breite, hoehe]` als Versatz zum Punkt des Elements des ersten Klicks; die Fläche ist
    danach anders als vorher, oder sie gleicht `datei` (ein Bild neben der Karte, mit Muster).
    Freiwillig `zustand` `{"aus", "farbton_an", "farbton_aus"}` für einen Knopf, der nur an und aus zeigt, nicht welche
    Wahl gilt (Stempel der Piano Roll: an lila, aus orange). Bleibt die Fläche gleich und zeigt sie schon den verlangten
    Zustand (aus, wenn die letzte Folge-Stufe das Element `aus` ist, sonst an), besteht die Prüfung mit einem `hinweis`,
    was sie nicht belegt. Farbtöne in Grad (HSV); ein anderes Theme belegt nichts, dann gilt wieder „muss sich ändern“;
  - `popup`: ein eigenes Popup ist offen (nur mit `oeffnet_popup`);
  - `fenster`: ein FL-Fenster, dessen Titel mit `titel_beginnt` anfängt, ist seit dem Stand vor dem ersten Klick neu
    (ein Fenster, das schon offen war, belegt nichts).
  `api` und `hinweis` gehen über die Brücke und sind bei `oeffnet_popup` und `oeffnet_dialog` nicht erlaubt.
- Parameter des Eintrags: die Platzhalter des Rasters (`spalte`, `zeile`) und was `$name` braucht, als normale
  `params`.
- `antwort`: ein fester Satz, den die Route unverändert im Ergebnis des Schritts durchreicht (Schlüssel `antwort`).
  Für Einträge, deren Vorher-Schritte etwas verstellen, das keinen Leser hat und darum nicht zurückgestellt wird
  (Werkzeug, Zoom).
- `nicht_zurueck`: der Satz eines Elements ohne Rückweg; ihn trägt der Generator aus der Karte hierher.

Die Einträge in `data/catalog/clicks.json` erzeugt `tools/build_click_catalog.py` aus den Karten und aus
`_aktionen.json` (Abschnitt „Katalog erzeugen“).

Neue FL-Fenster nach einem Klick ordnet `fenster.fenster_einordnen` ein: belegtes Popup (nur dorthin geht je ein
Escape, wenn ein Schritt abbricht), freigegebener Editor, oder gesperrt (Fenster mit Titel und alles Unbelegte: sperrt
die Brücke, bekommt nie ein Escape).

## Katalog erzeugen

`uv run tools/build_click_catalog.py [--pruefen]` schreibt `data/catalog/clicks.json` aus den Karten und aus
`_aktionen.json` (ohne FL, gleiche Eingaben ergeben dieselben Bytes; `--pruefen` schreibt nichts und meldet
Abweichungen). Die Regeln stehen im Modulkopf des Werkzeugs; die wichtigsten:

- Je Element mit `name_de`, ohne `statt` und ohne `nie_klicken` ein Eintrag `klick.<karte mit Punkt>.<element>`.
  Pflicht sind dann `name_en`, `beschreibung`, `pruefung` und `aendert_inhalt`. Elemente ohne `name_de` sind
  Hilfselemente (eine Rasterzelle, Zeilen eines Popups) und werden nur von `_aktionen.json` benutzt; ein benanntes
  Element in einer Popup-Karte ist ein Fehler.
- Rückweg: `aendert_inhalt: true` mit `ohne_verlauf: true` braucht `nicht_zurueck`; der Eintrag bekommt die Art
  „Inhalt“ (`ohne_verlauf_art`), damit die Antwort nicht „Auswahl/Anzeige“ sagt. Reine Ansicht bekommt nur
  `ohne_verlauf`. Ein fester `gegenschritt` ist vorerst ein Problem (siehe Tabelle oben).
- Ein Rasterelement kommt nur mit Beleg der Zielzelle in den Katalog: Hinweistext je Zelle (am Raster oder am
  Element) oder ein Zellbild (`bild` am Rasterelement). Das Ursprungsbild des Rasters allein reicht nicht.
- `_aktionen.json`: `{"quelle": …, "eintraege": [vollständige Katalog-Einträge mit route "clicks"]}`, von Hand, für
  zusammengesetzte Klicks (Vorher-Schritte, Folge, Parameter); kein anderer Schlüssel im Kopf. In `ziel` nur:
  `karte`, `element`, `vorher`, `folge`, `nachher`, `oeffnet_popup`, `oeffnet_fenster`, `pruefung`, `antwort`,
  `nicht_zurueck`, `aendert_inhalt` (Pflicht, für die Rückweg-Regel) und `live`. `lesend`, `eigenes_undo` und `getestet`
  bleiben `false`; höchstens ein Öffner. Kein Eintrag zeigt auf ein `nie_klicken` oder auf ein Element mit `statt`; mit
  `folge[].element: "$name"` auch nicht in eine Popup-Karte, die ein `nie_klicken` enthält (oder ein zerstörendes
  Element, wenn der Eintrag selbst nicht `destruktiv` ist).
- Geschrieben wird über eine Nachbardatei und `os.replace` (nie eine halbe Datei); ein unbekanntes Argument endet mit 2.
- Jeder Eintrag läuft durch die Vorab-Prüfung der Klick-Route selbst; was dort abgelehnt würde, wird nicht geschrieben.

### Soll-Listen

`soll/<fenster>.json` ist der Maßstab „alles, was laut Handbuch in diesem Fenster existiert“ und die Vorlage für den
Abdeckungsbericht:

```json
{"quelle": "Handbuch-Seiten …",
 "elemente": [{"name": "Mixer menu", "handbuch": "mixer.htm#Mixer icons", "weg": "clicks", "element": "menue"},
              {"name": "Delete", "handbuch": "mixer.htm#Effect slot menu", "weg": "clicks", "element": "entfernen",
               "karte": "popups/mixer_slot"},
              {"name": "Level Faders", "handbuch": "mixer.htm#Mixer Track control icons", "weg": "api:mixer.setTrackVolume"},
              {"name": "Save presets as", "handbuch": "mixer.htm#Effect slot menu", "weg": "ausgeschlossen",
               "grund": "…", "element": "save_presets_as", "karte": "popups/mixer_slot"}]}
```

- `name` steht wörtlich auf der Handbuch-Seite, `handbuch` ist `<Seite>#<nächste Überschrift davor>`.
- `weg`: `clicks` (dann `element`: der Name, den das Element in der Karte bekommt; `karte`, wenn es nicht die Karte
  des Fensters ist; `live`, wenn es in der Live-Abnahme nicht von selbst laufen darf),
  `<api|menubar|keys|rec|wissen|notes>:<Katalog-id>`, oder `ausgeschlossen` mit `grund`. Die id darf kein Leser sein.
  `wissen:` heißt „nur nachschlagbar, nicht auslösbar“ und zählt im Abgleich getrennt (`nur_wissen`), nicht als bedient.
- Der Abgleich (`build_click_catalog.soll_abgleich`, gedruckt bei jedem Lauf): Ein Element mit `clicks` braucht ein
  Element in der Karte und einen Eintrag, der darauf zeigt; solange es die Karte nicht gibt, zählt es als „wartet auf
  die Karte“. Trägt das Kartenelement `statt`, gehört dieser Weg in die Soll-Liste. Ein ausgeschlossenes Element
  trägt in der Karte `nie_klicken`; ist es dort klickbar, bricht der Generator ab, ohne zu schreiben.
- Beim Kartieren (Teil B): Was im Bild steht und in der Soll-Liste fehlt, kommt dort dazu.

## Kalibrieren (Layout-Melder, Phase 7)

Der Nutzer darf in FL jederzeit ein anderes Theme wählen, die Werkzeugleiste umbauen oder die Fenster anders anordnen
(Anforderung 2 vom 20.11.). Ankerbilder sind Pixel genau gemessen
(„Thema Standard“): Nach einem Theme-Wechsel treffen sie nicht mehr, und die Route klickt nicht. Der Layout-Melder merkt
das und fragt; das Kalibrieren legt danach neue Bilder ab. Feste Regel für Claude: `skills/fl-studio/SKILL.md`, Abschnitt
„Theme oder Layout geändert“. Live-Ablauf: `docs/layout-melder-livetest.md`.

**Melder** (`src/fl_mcp/aussehen.py`, nur lesen, keine Maus): Fingerabdruck aus dem Bild des Projektfensters, nämlich die
Palette der häufigsten Farben (16 Stufen je Kanal, jedes 4. Pixel, nur Farben ab 0,5 % der Fläche; Clips, Pegel und
Zeitanzeige fallen heraus) und je Karte im Projektfenster, ob ihr Anker genau einmal trifft, mit ihrer Lage relativ zum
Projektfenster. Die Klick-Route fragt ihn vor dem ersten Klick je FL-Prozess und Projekt (Titel des Projektfensters) und
danach höchstens alle 10 Minuten (`aussehen.vor_dem_klick`). Wirft der Melder selbst einen Fehler, prüft die Route mit
Anker, Hinweistext und Referenzbild weiter, und der Ausfall kommt einmal je Prozess in die `warnung`. Er schlägt an, wenn die Farben zu keinem bekannten Aussehen passen (dann für jedes Fenster
im Projektfenster) oder das Zielfenster nicht oder mehrdeutig zu erkennen ist: kein Klick (`clicks.LayoutGeaendert`), die
Meldung fragt „Soll ich kurz kalibrieren …?“. Hinweise ohne Sperre (alle Fenster um denselben Versatz verschoben, also
wohl die Werkzeugleiste; FLs Fenster anders groß) kommen einmal in die `warnung` der nächsten Antwort. Jedes
`FensterNichtGefunden` der Route (auch `EDITOR_NICHT_ERKANNT`, `KANAL_NICHT_ERKANNT`) und jedes Referenzbild, das nicht
passt, trägt „Mögliche Ursache: Theme oder Layout geändert. Kurz kalibrieren?“ (`clicks.URSACHE`), bei nicht erkannten
Fenstern mit dem, was der Melder weiß (Farben, zuletzt bekannte Lage, letztes Kalibrieren).

**Referenz** `~/Library/Application Support/fl-studio-mcp/aussehen.json` (nie im Repo): die bekannten Aussehen
(`original`: die Bilder im Repo trafen; `kalibriert`: die Überlagerung traf) je mit Palette, die Größe des
Projektfensters, das zuletzt bekannte Rechteck je Karte und das Ergebnis des letzten Kalibrierens. Sie entsteht beim
ersten Klick, dessen Anker trifft, und beim Kalibrieren. Zurück zum Standard-Theme passt wieder `original`.

**Kalibrieren** (`src/fl_mcp/kalibrieren.py`, Werkzeug `fl_kalibrieren` nur nach dem Ja des Nutzers, Befehlszeile
`tools/kalibrieren.py`) bewegt den Zeiger, klickt nie. Je Karte im Projektfenster (innen; os_plugin nur mit offenem,
fokussiertem Editor; os_kanal nur, wenn zu sehen):

1. Der Anker trifft (Originalkarte oder schon kalibrierte Fassung): „ok“.
2. Sonst das zuletzt bekannte Rechteck: Der Zeiger fährt über mindestens zwei Elemente mit verschiedenem `hinweis`
   (feste Lage ab oben links, kein Raster) und liest `ui.getHintMsg`. Passt jeder, gilt die Lage. Davor wird sie am
   Kantenmuster des alten Ankers fein nachgesucht (ein Theme ändert Farben, nicht Formen).
3. Sonst eine grobe Hinweis-Suche über das Projektfenster (Raster 24 Punkte, nahe der letzten Lage zuerst, höchstens
   60 s je Karte): Zwei Elemente, deren Ursprünge übereinstimmen, ergeben die ungefähre Lage; die Kanten machen sie
   genau, belegt wird sie wie in 2.

**Genau belegt:** Zwei passende Hinweistexte allein belegen den Ort nicht auf den Punkt (große Elemente vertragen viele
Punkte Versatz, und Bilder ohne Hinweistext würden mit demselben Versatz geschnitten). Ein Ort gilt nur, wenn ihn die
Feinsuche am Kantenmuster liefert oder ein Referenzbild eines Elements (bezug `oben_links`) genau dort pixelgleich steht
(`kalibrieren.genau`); sonst „nicht möglich (Ort nicht genau belegt …)“.

Mit belegter Lage werden aus zwei frischen, gleichen Bildern neue Ankerbilder (gleiche Größe und Lage wie die alten) und
neue Referenzflächen der Elemente geschnitten. Regeln wie beim Kartieren: Muster, nie einfarbig, das Ankerbild genau
einmal im Bild, und die neue Fassung muss im frischen Bild genau die belegte Lage treffen; sonst „nicht möglich
(Grund)“, und nichts wird abgelegt. Ersatz-Anker werden nie neu geschnitten (ihr fester Versatz stimmt je nach Layout
nicht, Live-Befund 21.11.): Sie behalten ihr altes Bild und treffen im neuen Aussehen nicht; die unfokussierte Fassung
bleibt ebenfalls die alte. Elemente, deren Bild sich ohne Klick nicht neu belegen lässt
(einfarbig, Prüfbild nach dem Klick, Zellbild eines Rasters), werden in der kalibrierten Fassung **gesperrt**.

**Überlagerung** je Karte ein Ordner `~/Library/Application Support/fl-studio-mcp/kalibriert/<karte>/` mit der
Kopfdatei `kopf.json` und allen Bildern der Karte unter ihren Originalnamen (neu geschnittene und kopierte). Er entsteht
ganz in einem Nachbarordner, wird dort über denselben Weg wie die Klick-Route geprüft (`clicks.fassung`, dazu die Probe am
Bild) und erst dann als Ganzes getauscht; der alte wird danach gelöscht. Scheitert etwas (auch ein Schreibfehler),
bleibt die alte Überlagerung unverändert gültig, nie gemischt. Die Kopfdatei trägt die Prüfsumme der Originalkarte,
Zeit, FL-Version, Ursprung, die neuen Bilder und die gesperrten Elemente mit Grund. Die kalibrierte Fassung ist die
Originalkarte mit diesem Bildordner (`clicks.kalibriert`): Lagen, Elemente, `nie_klicken` und alle Schutzfelder kommen
immer aus dem Repo, jedes andere Feld der Kopfdatei wird überlesen. Sie kann nur Bilder tauschen und sperren, nie
freigeben: Elemente mit Prüfbild nach dem Klick oder Zellbild sind immer gesperrt (`clicks.immer_gesperrt`), auch wenn
die Kopfdatei keine nennt. Ändert sich die Karte im Repo (andere Prüfsumme), gilt die Überlagerung nicht mehr, bis neu
kalibriert ist. Bricht das Kalibrieren ab, nachdem schon Karten abgelegt sind, vergisst `aussehen.json` die Palette von
`kalibriert` (der nächste Treffer lernt sie neu) und merkt sich das Ergebnis. Gesucht wird auf
jedem Bild erst mit der Originalkarte, dann mit der kalibrierten (`clicks.varianten`); der Treffer bestimmt, welche
Bilder (auch für Referenzflächen und `pruefung.datei`) gelten.

**Nicht kalibriert**, mit Grund im Ergebnis: Popups (sie öffnet nur ein Klick; passt im neuen Aussehen das Bild einer
Zeile nicht, klickt die Route darin nicht und schließt das Popup wieder), Einstellungsdialoge (`os_titel`, ohne
Ankerbild), Plugin-Editoren, die gerade nicht offen sind, Karten mit `anker_ende` (deren Größe belegt dieser Weg noch
nicht) und Karten mit weniger als zwei Elementen mit eigenem Hinweistext (etwa `kanal_einstellungen`).

**Ins Repo übernehmen** (`kalibrieren.ins_repo`, nur von der Befehlszeile, nie der Server): Zeichnet FL nach einem Update
ein Fenster im gewohnten Theme anders (Live-Befund 21.11.: Mixer und Playlist in 26.1.7), braucht es schon dort das
Kalibrieren, und die eine Überlagerung je Karte fehlt dann für ein anderes Theme. `ins-repo` kopiert die neuen Bilder
der Überlagerung (Kopfdatei `neu`, gleiche Namen, Größe und Lage) fest nach `data/clickmaps/` und löscht die
Überlagerung; die Kartendatei bleibt, wie sie ist. Nur mit einer gültigen Überlagerung ohne gesperrte Elemente, die mit
der FL-Version aus `data/fl_stand.json` kalibriert ist, und nur, wenn `pruefen` vorher nicht wegen der Farben anschlug
(sonst ist es ein anderes Theme, das gehört nicht ins Repo). Danach committen und die Klicks dieser Karten ohne
Überlagerung einmal live prüfen.

```
uv run tools/kalibrieren.py pruefen                                  # nur lesen, keine Maus
ABNAHME_MAC_FREI=1 uv run tools/kalibrieren.py kalibrieren [--karte mixer …]   # nur im Projekt „Claude Test“
uv run tools/kalibrieren.py zuruecksetzen [--karte mixer …]          # Überlagerung löschen, FL unberührt
uv run tools/kalibrieren.py ins-repo --karte mixer [--karte playlist]   # neue Bilder fest ins Repo, FL unberührt
```

## Kartieren

Das Werkzeug klickt nie. `punkte` und `raster` bewegen die echte Maus und holen FL nach vorne: nur mit
`ABNAHME_MAC_FREI=1`, also wenn der Nutzer gesagt hat, dass er den Mac gerade nicht braucht, und nur im Projekt
„Claude Test“. Der Lauf endet, sobald jemand die Maus bewegt, tippt oder in FL ein Dialog oder Popup offen ist.
Danach steht der Zeiger wieder am Anfangsort und die vorige App ist vorne.

1. **Bild.** `uv run tools/map_window.py bild <karte>` schreibt nur `fenster.png` (keine Maus, keine Brücke). Das
   Fenster ist FLs Projektfenster; bei einer vorhandenen Karte der Art `os_titel` das Fenster mit ihrem Titelanfang.
   Alle Punkte zählen ab der linken oberen Ecke dieses Bilds, 1 Pixel ist 1 Punkt. Für eine neue Karte unter
   `plugins/`, `popups/` oder `settings/` wählt das Werkzeug das Fenster noch nicht; es lehnt `bild`, `punkte` und
   `raster` dort ab, statt still das Projektfenster zu nehmen. `popup` geht (so entsteht auch die Karte eines
   Plugin-Editors, Abschnitt „Plugin-Editoren“).
2. **Punkte markieren.** Claude markiert im Bild die Bedienelemente und schreibt sie als `punkte.json`:
   `[[x, y], [x, y], …]`.
3. **Abfahren.** `ABNAHME_MAC_FREI=1 uv run tools/map_window.py punkte <karte> punkte.json` fährt um jeden Punkt ein
   Feld von 5 × 5 Messpunkten im Abstand 6 ab und liest an jeder Stelle den Hinweistext. Für Flächen, in denen im Bild
   nichts zu erkennen ist: `raster <karte> --bereich x,y,breite,hoehe [--schritt 12]`. Ein ganzes Fenster im Raster
   dauert lange (rund 9000 Punkte bei 1440 × 900) und ist die Ausnahme. Punkte außerhalb des freien
   Bildschirmbereichs (Dock, Menüleiste, Rand, aktive Ecken, außerhalb des Bildschirms) fährt der Zeiger nicht an; sie
   werden nur gezählt (`uebersprungen`).
4. **Fortsetzen.** Nach jedem Punkt steht der Stand in `stand.json`. Derselbe Aufruf mit `--weiter` macht beim
   nächsten Punkt weiter, wenn Fensterrahmen, Ankerbild (bei einer vorhandenen Karte der Art `innen`) und Punktliste
   noch dieselben sind; sonst beginnt er neu und sagt das.
5. **Popup.** `uv run tools/map_window.py popup <karte>` nimmt das eine gerade offene FL-Fenster ohne Titel auf. Es
   liest nur den Window Server; über die Brücke geht dabei nichts. Stehen mehrere Fenster ohne Titel auf dem
   Bildschirm, rät das Werkzeug nicht und nennt sie.
6. **Bestätigen.** Claude (oder der Nutzer) sieht `fenster.png` und `kandidaten.json` an, benennt die Elemente in
   `auswahl.json` und ruft `uv run tools/map_window.py bestaetigen <kandidaten.json> <auswahl.json>`. Das ist reine
   Rechnung: Referenzbilder werden aus `fenster.png` geschnitten, die Karte wird mit `pruefe_karte` geprüft und erst
   dann nach `data/clickmaps/` geschrieben. Bestätigt wird am Bild, nie blind.

Ablage eines Laufs: `~/Library/Application Support/fl-studio-mcp/kartieren/<karte>/`.

### kandidaten.json

```json
{"karte": "channel_rack", "rahmen": [0, 25, 1440, 875], "schritt": 6, "vollstaendig": true, "uebersprungen": 0,
 "kandidaten": [{"hinweis": "Channel settings", "mitte": [70, 46], "rahmen": [55, 37, 30, 18], "punkte": 6}]}
```

Je zusammenhängender Fläche mit gleichem Hinweistext ein Kandidat. `mitte` ist immer ein Punkt, an dem der Text
wirklich gemessen wurde. `rahmen` umschließt die Messpunkte, je einen halben Schritt weiter. Stellen ohne Hinweistext
ergeben keinen Kandidaten. `vollstaendig: false` heißt: der Lauf wurde abgebrochen. `uebersprungen` zählt die Punkte,
die nicht im freien Bildschirmbereich lagen.

### auswahl.json

```json
{
  "fenster": "Channel Rack", "fl_version": "26.1.3", "gemessen": "2026-11-20, Thema Standard, Bildschirm 1440 x 900",
  "rect": [30, 20, 136, 86],
  "erkennung": {"art": "innen", "wid": "widChannelRack",
                "anker": {"rahmen": [30, 20, 16, 16]}, "anker_ende": {"rahmen": [150, 90, 16, 16]}},
  "raster": {"schritte": {"ursprung": {"punkt": [60, 60], "bezug": "oben_links"}, "spalte_px": 10, "zeile_px": 8,
                          "spalte": "schritt", "zeile": "kanal", "spalte_ab": 1, "spalte_bis": 8, "zeile_ab": 0, "zeile_bis": 3,
                          "in_zelle": [0.5, 0.5],
                          "bild": {"rahmen": [60, 40, 20, 12]}}},
  "elemente": {
    "kanal_knopf": {"kandidat": 0, "hinweis": "Channel settings", "bezug": "oben_links", "art": "klick",
                    "name_de": "Channel Rack: Kanal-Knopf", "bild": {"rahmen": [60, 40, 20, 12]}},
    "ecke": {"punkt": [160, 100], "bezug": "unten_rechts", "hinweis": "Resize", "art": "klick"},
    "midi_reiter": {"punkt": [100, 30], "bezug": "oben_links", "nie_klicken": true}
  }
}
```

Alle Punkte und Flächen stehen hier in Bildpunkten von `fenster.png`; `bestaetigen` rechnet sie um.

- `rect`: Lage des Fensters der Karte im Bild (`[x, y, breite, hoehe]`, vier endliche Zahlen, Breite und Höhe über
  0). Fehlt es, gilt das ganze Bild.
- `erkennung`: wie in der Karte. Bei `innen` nennen `anker` und `anker_ende` nur die Fläche (`rahmen`), die als
  Ankerbild geschnitten wird; `versatz` rechnet das Werkzeug aus `rect`. Ein Ankerbild unter 16 × 16 Punkten, ein
  einfarbiges oder eines, das nicht genau einmal im Bild steht, wird abgelehnt. `bild_unfokussiert` schneidet das
  Werkzeug noch nicht; es kommt nach der Messung G1 von Hand dazu.
- `elemente`: je Element entweder `kandidat` (Index in `kandidaten.json`; genommen wird sein Mittelpunkt und, wenn
  die Auswahl keinen kürzeren `hinweis` nennt, sein Hinweistext) oder `punkt` (`[x, y]` im Bild), dazu `bezug` und
  die Felder der Karte. Der Punkt (bei `ziehen` auch `nach` mit `punkt` und `bezug`) muss im Fenster `rect` liegen.
  `bild.rahmen` ist hier die Fläche **im Bild**, die als Referenzbild geschnitten wird; in die Karte schreibt das
  Werkzeug daraus den Versatz zum Punkt des Elements. Ein Rasterelement kann in der Auswahl kein eigenes `bild`
  nennen (sein Punkt steht erst mit der Zelle fest).
- `raster`: wie in der Karte, `ursprung` als `punkt` im Bild; `bild.rahmen` ist auch hier die Fläche im Bild.
- `ersetzen`: nur eine Angabe an das Werkzeug, sie steht nie in der Karte (siehe unten).
- Element- und Rasternamen: nur `a-z`, `0-9`, `_` (aus ihnen werden die Bildnamen).

**Vorhandene Karte:** Gibt es die Karte schon, bleiben ihre Erkennung, ihre Raster und ihre Elemente. Was die Auswahl
neu nennt, kommt dazu, gerechnet vom vorhandenen Anker aus (er muss in `fenster.png` genau einmal stehen).
`erkennung` und `rect` darf die Auswahl dann nicht nennen: Eine neue Erkennung würde die alten Elemente verschieben.
Ganz neu messen heißt: die Karte vorher umbenennen.

**Ersetzen:** Nennt die Auswahl ein Element oder Raster, das es in der Karte schon gibt, lehnt `bestaetigen` ab und
nennt den Namen. Ersetzt wird nur, wenn der Eintrag der Auswahl ausdrücklich `"ersetzen": true` trägt. Ein Element,
das in der Karte `"nie_klicken": true` trägt, wird nie ersetzt, auch nicht mit `ersetzen`; wer es wirklich entfernen
will, tut das von Hand in der Karte.

**Schreiben:** Erst wird alles gerechnet und geprüft, dann geschrieben, und nur in den Ordner der Karte (kein Ziel
außerhalb, auch nicht über einen Verweis). Scheitert etwas, wird nichts geschrieben; schon vorhandene Referenzbilder
bleiben, wie sie waren, und es bleibt kein neuer Ordner zurück.
