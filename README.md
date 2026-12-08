![Version](https://img.shields.io/badge/version-0.1.0-blue.svg)
![Home Assistant](https://img.shields.io/badge/home%20assistant-component-orange.svg)

# Namnsdag (`nameday`) – Home Assistant Custom Component

**Namnsdag** är en helt asynkron Home Assistant-integration som skapar två sensorer för **dagens** respektive **morgondagens** namnsdagsbarn. Integrationen innehåller **inga hårdkodade namnsdagslistor** – all namnsdagsdata hämtas dynamiskt från öppna REST-API:er som du väljer och konfigurerar direkt i Home Assistants gränssnitt.

---

## Funktioner

- **Två färdiga sensorer:** Visar både **Dagens namnsdag** och **Morgondagens namnsdag** som kommaseparerad text (t.ex. `Alfred, Alfrida`) eller valfri text på namnsdagsfria dagar (standard `(ingen namnsdag)`).
- **Inga hårdkodade namn eller låsta adresser:** Bas-URL, API-leverantör, landskod, valfri API-nyckel (`Bearer`-token), text vid namnsdagsfri dag samt uppdateringsintervall konfigureras i UI och kan ändras när som helst.
- **Stöd för två öppna API-profiler:**
  1. **Svenska Dagar API (`sholiday.faboul.se/dagar/v2.1`)** *(förval)* – Svenska Akademiens officiella svenska namnsdagslängd, helt öppet utan krav på registrering eller API-nyckel.
  2. **Abalin Nameday API (`nameday.abalin.net/api/V2`)** – Internationellt öppet namnsdags-API med stöd för landskoder (t.ex. `se`, `fi`, `dk`, `de`, `fr`, `pl` m.fl.).
- **Exakt midnattsuppdatering:** Utöver periodisk bakgrundspollning uppdateras sensorerna automatiskt varje natt kl. `00:00:05` lokal Home Assistant-tid så att dygnsomslaget syns direkt.
- **Datumkontrollerad återställning (`RestoreSensor`):** Om Home Assistant startas om medan internet tillfälligt ligger nere återställs senaste kända namnsdag automatiskt så länge det sparade datumet matchar innevarande dygn (och markeras som `unavailable` först om dygnet slagit om utan API-kontakt).

---

## Installation

### Alternativ 1: Via HACS (rekommenderas)

1. Öppna **HACS** i Home Assistant.
2. Klicka på menyn uppe till höger (⋮) och välj **Anpassade arkiv** (*Custom repositories*).
3. Klistra in `https://github.com/AlleHj/nameday` och välj kategori **Integration**.
4. Sök upp **Namnsdag**, klicka på **Ladda ner** och starta om Home Assistant.

### Alternativ 2: Manuell installation

1. Kopiera mappen `custom_components/nameday` från detta repo till `<config>/custom_components/nameday` i din Home Assistant-installation.
2. Starta om Home Assistant.

---

## Konfiguration i Home Assistant

Integrationen konfigureras helt via gränssnittet (ingen YAML-konfiguration krävs):

1. Gå till **Inställningar** → **Enheter och tjänster** → **Lägg till integration**.
2. Sök efter **Namnsdag**.
3. **Steg 1 – Välj API-leverantör:**
   - **Namn:** Visningsnamn för tjänsten (standard `Namnsdag`).
   - **API-leverantör:** Välj *Svenska Dagar API (`sholiday.faboul.se`)* eller *Abalin Nameday API (`nameday.abalin.net`)*.
4. **Steg 2 – Konfigurera API-anslutning:**
   - **Bas-URL:** Förifylls automatiskt utifrån vald leverantör (`https://sholiday.faboul.se/dagar/v2.1` respektive `https://nameday.abalin.net/api/V2`), men kan fritt redigeras om du t.ex. kör en egen spegel eller proxy.
   - **Landskod:** Tvåbokstavig landskod som används av Abalin (standard `se`).
   - **API-nyckel (valfri):** Om du pekar Bas-URL mot en egen nyckelskyddad proxy skickas värdet som `Authorization: Bearer <api_key>`. Lämnas tom för de öppna standard-API:erna.
   - **Text vid namnsdagsfri dag:** Värde som visas på dagar utan namnsdag, t.ex. nyårsdagen eller juldagen (standard `(ingen namnsdag)`).
   - **Uppdateringsintervall (timmar):** Pollningsintervall mellan `1` och `24` timmar (standard `6` timmar).

Alla inställningar kan ändras i efterhand genom att klicka på **Konfigurera** på integrationen under **Enheter och tjänster** – integrationen validerar då den nya anslutningen direkt och laddar om automatiskt.

---

## Entiteter och attribut

Integrationen skapar en tjänsteenhet med två sensorer:

| Sensor | Exempel på `entity_id` | Exempelvärde (`state`) | Beskrivning |
| :--- | :--- | :--- | :--- |
| **Dagens namnsdag** | `sensor.namnsdag_dagens_namnsdag` | `Alfred, Alfrida` | Dagens namnsdagsbarn (eller konfigurerad tomtext). |
| **Morgondagens namnsdag** | `sensor.namnsdag_morgondagens_namnsdag` | `Rut` | Morgondagens namnsdagsbarn (eller konfigurerad tomtext). |

### Extra attribut på båda sensorerna

Varje sensor exponerar fyra rena namnsdagsattribut:

| Attribut | Typ | Exempel | Beskrivning |
| :--- | :--- | :--- | :--- |
| `date` | `str` | `"2026-01-03"` | ISO-datum (`YYYY-MM-DD`) som sensorn avser. |
| `names` | `list[str]` | `["Alfred", "Alfrida"]` | Namnen som ren lista (tom lista `[]` på namnsdagsfria dagar). |
| `has_nameday` | `bool` | `true` | `true` om minst ett namn har namnsdag, annars `false`. |
| `source` | `str` | `"svenska_dagar"` | Aktiv API-leverantör (`"svenska_dagar"` eller `"abalin"`). |

---

## Exempel på automationer och kort

### 1. Skicka morgonnotis om en familjemedlem eller vän har namnsdag imorgon

Eftersom attributet `names` är en ren lista blir det enkelt att kontrollera exakt namnmatchning i mallar:

```yaml
automation:
  - alias: "Påminnelse kvällen före namnsdag"
    trigger:
      - trigger: time
        at: "20:00:00"
    condition:
      - condition: template
        value_template: >
          {% set bevakade = ['Anna', 'Erik', 'Sofia', 'Linnea', 'Karl'] %}
          {% set imorgon = state_attr('sensor.namnsdag_morgondagens_namnsdag', 'names') or [] %}
          {{ imorgon | select('in', bevakade) | list | count > 0 }}
    action:
      - action: notify.notify
        data:
          title: "Namnsdag imorgon!"
          message: >
            Glöm inte att fira {{ states('sensor.namnsdag_morgondagens_namnsdag') }} imorgon!
```

### 2. Markdown-kort på översiktspanelen (Dashboard)

```yaml
type: markdown
title: Namnsdagar
content: >
  **Idag ({{ state_attr('sensor.namnsdag_dagens_namnsdag', 'date') }}):**
  {{ states('sensor.namnsdag_dagens_namnsdag') }}

  **Imorgon ({{ state_attr('sensor.namnsdag_morgondagens_namnsdag', 'date') }}):**
  {{ states('sensor.namnsdag_morgondagens_namnsdag') }}
```

---

## Licens

Detta projekt licensieras under [MIT License](LICENSE) (`Copyright (c) 2026 AlleHj`).
