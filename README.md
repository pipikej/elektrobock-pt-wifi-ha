# Elektrobock EOB PT-WiFi pro Home Assistant

Custom integrace pro **Home Assistant** pro termostaty **Elektrobock BT725 WiFi** (a další termostaty řady EOB PT-WiFi komunikující binárním TLV protokolem přes `mqtt.elbock.cz:8883`).

## Funkce

- **Climate entita (`climate.*`)**:
  - Aktuální teplota v místnosti a nastavení cílové teploty (3,0–39,0 °C po 0,5 °C)
  - Přepínání režimů: **AUTO** (týdenní program), **HEAT** (MANU), **OFF**
  - Výběr týdenního programu (1–9, včetně vlastních názvů z termostatu) jako `preset_mode`
  - Okamžité push aktualizace při změně v aplikaci nebo na termostatu
- **Senzory (`sensor.*`)**:
  - Aktuální teplota, cílová teplota, aktivní týdenní program
- **Binární senzory (`binary_sensor.*`)**:
  - Topení (stav relé kotle), dočasná změna teploty v AUTO režimu

## Instalace do Home Assistantu

### Ruční instalace
1. Zkopíruj složku `custom_components/eob_pt_wifi` do `<config>/custom_components/eob_pt_wifi` na svém Home Assistantu.
2. Restartuj Home Assistant.
3. Přejdi do **Nastavení → Zařízení a služby → Přidat integraci → Elektrobock EOB PT-WiFi**.
4. Zadej e-mail a heslo ze svého účtu **EOB PT-WiFi**.

### Přes HACS (vlastní repozitář)
1. V HACS → **Integrace** → menu `⋮` → **Vlastní repozitáře** → přidej URL `https://github.com/pipikej/elektrobock-pt-wifi-ha` (kategorie **Integrace**).
2. Nainstaluj, restartuj Home Assistant a přidej integraci **Elektrobock EOB PT-WiFi** přes *Nastavení → Zařízení a služby*.

## Úprava týdenních programů z Home Assistantu

Integrace registruje akci `eob_pt_wifi.set_program`, kterou lze volat z *Nástroje pro vývojáře → Akce* nebo z libovolné automatizace (nevyplněné dny a název zůstanou zachovány):

```yaml
action: eob_pt_wifi.set_program
data:
  program_id: 5
  name: "Vikend"
  weekdays:
    - time: "06:00"
      temp: 18.0
    - time: "07:00"
      temp: 21.0
    - time: "21:00"
      temp: 18.0
  weekend:
    - time: "08:00"
      temp: 21.5
    - time: "22:00"
      temp: 18.0
```
