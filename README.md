# Home Assistant Sensor & Calendar Component for Afvalbeheer

[![Open your Home Assistant instance and open this repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=pippyn&repository=Home-Assistant-Sensor-Afvalbeheer) 

[![hacs_badge](https://img.shields.io/badge/HACS-Default-orange.svg?style=for-the-badge)](https://github.com/hacs/integration) 

[![Buy Me A Coffee](https://img.shields.io/badge/Buy%20me%20a%20coffee-Support-orange?logo=buymeacoffee&logoColor=white)](https://www.buymeacoffee.com/pippyn)

Afvalbeheer provides Home Assistant sensors and a calendar entity for multiple Dutch and Belgian waste collectors using REST APIs.

> **⚠️ Important Notice:** YAML configuration is deprecated as of v6.0.0. All new installations and configurations should use the Home Assistant UI (Config Flow). Existing YAML configurations will automatically be imported and should be removed from configuration.yaml after migration.

---

## Supported Waste Collectors

This integration works with many waste collectors, including:

ACV, Afval3xBeter, Afvalstoffendienstkalender, AfvalAlert, Alkmaar, Almere, AlphenAanDenRijn, AreaReiniging, Assen, Avalex, Avri, BAR, Berkelland, Best, Blink, Breda, Circulus, Cleanprofs, Cranendonck, Cure (use MijnAfvalwijzer), Cyclus, DAR, DeAfvalApp, DeFryskeMarren, DenHaag, Drimmelen, FrisseKliko, GAD, Hellendoorn, HVC, Irado, Leiden, Limburg.NET (requires `streetname` and `cityname`), Lingewaard, Maassluis, Meerlanden, Meppel, Middelburg, Middelburg-Vlissingen, MijnAfvalwijzer, Mijnafvalzaken, Montferland, Montfoort, Nijkerk, Ôffalkalinder, Omrin, Oostzaan, OudeIJsselstreek, PeelEnMaas, PreZero, Purmerend, RAD, RecycleApp (requires `streetname`), RD4, RWM, Reinis, ROVA, RMN, Saver, Schouwen-Duiveland, Sliedrecht, Spaarnelanden, SudwestFryslan, Tilburg, TwenteMilieu, Uithoorn, Utrecht, Venlo, Venray, Voorschoten, Waalre, Waardlanden, Westland, Woerden, ZRD, Groningen.

For Middelburg addresses, switch from **Middelburg-Vlissingen** to **Middelburg** in the integration options. For Vlissingen, keep **Middelburg-Vlissingen**.

With default settings, switching creates new `middelburg` sensor and calendar entities and leaves the old `middelburg_vlissingen` entities unavailable, so update your automations and dashboards before deleting the old entities.

---

![Example](https://raw.githubusercontent.com/pippyn/Home-Assistant-Sensor-Afvalbeheer/master/example.png)

---

## Installation

### Marketplace (Recommended)
- On Home Assistant 2026.11 or newer, go to **Settings** → **Marketplace**, search for "Afvalbeheer" and install. Included by default.
- To try a pre-release, go to **Settings** → **Devices & services** → **Marketplace**, open the Afvalbeheer device, enable its **Pre-release** entity and turn it on.

### HACS
- On Home Assistant 2026.10 or older, search for "Afvalbeheer" in HACS and install. Included by default.

### Manual
- Copy the files from `/custom_components/afvalbeheer/` to `[homeassistant]/config/custom_components/afvalbeheer/`.

---

## Features

- **Sensor entities** for each waste type and for upcoming collections (today, tomorrow, next upcoming)
- **Calendar entity** showing all upcoming waste collection events (see below)
- Support for custom naming, icons, translations, and advanced mapping
- Easy configuration through Home Assistant UI (Config Flow)

---

## Calendar Entity

This integration automatically creates a calendar entity (`calendar.afvalbeheer_<name>`) that shows all upcoming waste collection events for your address and selected waste types. You can use this entity in Home Assistant dashboards, automations, or notifications just like any other calendar.

---

## Configuration

### Adding the Integration (Recommended)

1. Go to **Settings** → **Devices & Services** in Home Assistant
2. Click **Add Integration** and search for "Afvalbeheer"
3. Follow the multi-step configuration wizard:
   - **Step 1:** Select your waste collector from the dropdown
   - **Step 2:** Enter your address details (postcode, street number, and suffix if applicable)
   - **Step 3:** Select which waste types you want sensors for
   - **Step 4:** Configure display options (date format, icons, naming, etc.)

All configuration options are available through the UI, including:
- Waste collector selection
- Address information (postcode, street number, suffix)
- Special address fields (streetname for RecycleApp/Limburg.NET, cityname for Limburg.NET)
- Waste type selection from available resources
- Display options (date format, upcoming sensors, icons, Dutch translation)
- Custom naming and prefixes

### Multiple Instances

To set up multiple instances (e.g., for different addresses), simply add the integration multiple times through the UI. Each instance will have its own set of sensors and calendar entity with unique naming based on your configuration.

---

## YAML Configuration (Deprecated)

> **⚠️ YAML configuration is deprecated as of v6.0.0** and will be removed in a future version. Please migrate to Config Flow (UI configuration) for new installations.

<details>
<summary>Click to view legacy YAML configuration examples</summary>

### Single Instance
```yaml
afvalbeheer:
  wastecollector: Blink
  resources:
    - restafval
    - gft
    - papier
    - pmd
  postcode: 1111AA
  streetnumber: 1
  suffix: a                        # (optional)
  upcomingsensor: 0                # (optional)
  dateformat: '%d-%m-%Y'           # (optional)
  dateonly: 0                      # (optional)
  name: ""                         # (optional)
  nameprefix: 1                    # (optional)
  builtinicons: 0                  # (optional)
  dutch: 0                         # (optional)
```

### Multiple Instances
```yaml
afvalbeheer:
  - wastecollector: Blink
    resources:
      - restafval
      - gft
      - papier
      - pmd
    postcode: 1111AA
    streetnumber: 1
  - wastecollector: Blink
    resources:
      - restafval
      - gft
      - papier
      - pmd
    postcode: 1111AA
    streetnumber: 2
```
</details>

---

## Entity Naming

### Sensor Entities
Sensor names are built as: `[WasteCollector] [CustomName] WasteType`
- If **Name Prefix** is enabled (default): `WasteCollector CustomName WasteType`
- If **Name Prefix** is disabled: `CustomName WasteType`  
- If **Custom Name** is empty: `WasteCollector WasteType`

Examples:
- With waste collector "Blink", custom name "Buiten", name prefix enabled: `sensor.blink_buiten_restafval`
- With waste collector "Blink", no custom name, name prefix enabled: `sensor.blink_restafval`
- With custom name "Buiten", name prefix disabled: `sensor.buiten_restafval`

### Calendar Entity
Calendar names are always: `Afvalbeheer WasteCollector`
- Example: `calendar.afvalbeheer_blink`

---

## Configuration Options Reference

All configuration options are available through the Home Assistant UI (Config Flow). Here's what each option does:

### Waste Collector
Choose from the supported list above. This determines which API the integration will use to fetch your waste collection data.

### Address Information
- **Postcode**: Required for all collectors
- **Street Number**: Required for all collectors  
- **Suffix**: Optional (e.g., "a", "bis")
- **Street Name**: Required for Limburg.NET and RecycleApp collectors
- **City Name**: Required for Limburg.NET collector

### Waste Types (Resources)
Select which waste types you want sensors for. At least one is required. Available options depend on your collector:

**Common types:**
- restafval (residual waste)
- gft (organic waste)
- papier (paper)
- pmd (plastic/metal/drink cartons)

**Additional types (collector-dependent):**
- gftgratis, textiel, glas, grofvuil, asbest, apparaten, chemisch, sloopafval, takken, pbd, duobak, restwagen, sortibak

### Display Options

- **Upcoming Sensor**: Adds 3 extra sensors (today, tomorrow, next upcoming) for automations
- **Date Format**: Customize how dates are displayed using [Python strftime options](http://strftime.org/). Default: '%d-%m-%Y'
- **Date Only**: Remove day name/today/tomorrow prefix from sensor states
- **Day of Week**: Add day name to sensor state if collection is within 7 days
- **Day of Week Only**: Show only day name when `Day of Week` is enabled
- **Always Show Day**: Remove 7-day limit for showing day names
- **Date Object**: Return sensor state as date-time object instead of string

### Naming Options

- **Name**: Custom name for your sensors (useful for multiple instances)
- **Name Prefix**: Include waste collector name in sensor names (enabled by default)

### Icon Options

Choose one icon set in the **Icons** dropdown:

- **None (Home Assistant default)**: No built-in icons; Home Assistant's default sensor icon is used, so you can set your own MDI icons
- **Classic** / **Classic bold**: Single-color icons that follow your theme's icon color
- **Modern** / **Modern bold** (default for new setups): Colored icons shown as entity pictures

The bold variants use thicker lines. In YAML, use `builtinicons: 1` (classic) or `builtiniconsnew: 1` (modern), and add `boldicons: 1` for the bold variant.

**Built-in Icons:**

<img width="230" height="471" src="https://github.com/user-attachments/assets/57c8b4fd-5978-41e5-8da0-671e982c2870" />

**New Built-in Icons:**

<img width="270" height="931" src="https://github.com/user-attachments/assets/7dc264ce-642d-41a4-bbd1-18374f4adb12" />


### Language Options

- **Dutch**: Display day names in Dutch instead of English

---

## Error Handling

If the integration cannot retrieve data from your waste collector (e.g., due to network issues or API changes), the previous valid data will be kept and a persistent notification may be shown in Home Assistant. Check the Home Assistant logs for more details if you encounter issues.

Collection updates are published only after parsing completes successfully. Sensor attributes expose refresh health:

- `Last_update_success`: `true` or `false` after a refresh, or `null` before the first attempt.
- `Last_successful_update`: the UTC timestamp of the most recent successful refresh in the current session.
- `Data_stale`: `true` before the first successful refresh or when the latest refresh failed. This is a refresh-health indicator, not an age-based expiry of individual collection dates.

A failed refresh retains the last valid calendar, including when a response contains a malformed item after valid ones. A provider-confirmed empty calendar can replace existing dates; ambiguous empty responses from DeAfvalApp, Opzet and Frisse Kliko are treated as failures instead. Refresh-health timestamps are reset when the integration restarts.

Cached collection dates remain usable after a failed refresh, but past dates are excluded from upcoming results. When no matching cached entry exists, today/tomorrow and upcoming sensors show `unknown` if refresh health is stale, rather than implying there is definitely no collection. After a successful refresh, no matching collection is displayed as the translated “none” value. Waste-type date sensors continue to show `unknown` when no upcoming date is known.

---

## Credits
- Omrin API - @Jordi1990

[![Buy Me A Coffee](https://img.shields.io/badge/Buy%20me%20a%20coffee-Support-orange?logo=buymeacoffee&logoColor=white)](https://www.buymeacoffee.com/pippyn)
