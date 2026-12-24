# Handleiding: Qingping Air Monitor Lite (CGDN1) lokaal in Home Assistant

Deze handleiding gaat van een nieuwe of gereset apparaat tot een werkende, cloudvrije koppeling
met Home Assistant. Reken op 20 tot 30 minuten per apparaat, de eerste keer iets langer.

**Inhoud**

1. [Wat je nodig hebt](#1-wat-je-nodig-hebt)
2. [Hoe het werkt](#2-hoe-het-werkt)
3. [De MQTT-broker voorbereiden](#3-de-mqtt-broker-voorbereiden)
4. [De integratie installeren](#4-de-integratie-installeren)
5. [Het apparaat naar je broker laten wijzen](#5-het-apparaat-naar-je-broker-laten-wijzen)
   - [5A. Aanbevolen: via Bluetooth](#5a-aanbevolen-via-bluetooth-geen-account-geen-cloud)
   - [5B. Alternatief: via de developer portal](#5b-alternatief-via-de-qingping-developer-portal)
6. [Controleren of er berichten binnenkomen](#6-controleren-of-er-berichten-binnenkomen)
7. [Het apparaat toevoegen](#7-het-apparaat-toevoegen)
8. [Instellen en gebruiken](#8-instellen-en-gebruiken)
9. [Temperatuurfilter](#9-temperatuurfilter)
10. [Database en logboek klein houden](#10-database-en-logboek-klein-houden)
11. [Privacy en beveiliging dichtzetten](#11-privacy-en-beveiliging-dichtzetten)
12. [Terug naar HomeKit of de Qingping-app](#12-terug-naar-homekit-of-de-qingping-app)
13. [Problemen oplossen](#13-problemen-oplossen)

---

## 1. Wat je nodig hebt

- Home Assistant **2026.2 of nieuwer**, met de **MQTT-integratie**.
- Een MQTT-broker. De officiële **Mosquitto broker**-add-on is prima.
- Een **Qingping Air Monitor Lite (CGDN1)** met de originele firmware 4.x. Getest met 4.8.5; je
  versie staat in de Qingping-app of later in Home Assistant.
- Eenmalig, voor de koppeling, **een** van deze:
  - **Bluetooth in Home Assistant** (adapter of ESPHome-proxy met actieve verbindingen bij de monitor),
    aanbevolen en het makkelijkst;
  - een **pc met Bluetooth**: de Windows 11-app, of de commandoregel op Windows, macOS of Linux;
  - een **Qingping-account** voor de developer portal (alternatief, via de cloud van Qingping).

> **Wat kies ik?** Via **Bluetooth** heb je geen account en geen cloud nodig, en blijven je wachtwoorden
> in huis. Via de **developer portal** bewaart Qingping je broker-adres en het MQTT-wachtwoord van de
> monitor op hun servers.

## 2. Hoe het werkt

Het apparaat stuurt zijn metingen als JSON naar `qingping/<MAC>/up` en luistert naar commando's op
`qingping/<MAC>/down`. `<MAC>` is het **wifi-MAC-adres** in hoofdletters, zonder dubbele punten,
bijvoorbeeld `7CC29400BEEF`.

De integratie:
- beantwoordt het verplichte "hallo"-bericht (type 10 → 11). Zonder dat antwoord stuurt het apparaat niets;
- vraagt elke paar seconden om realtime-metingen (type 12);
- bevestigt historische berichten (type 17 → 18);
- leest en schrijft de instellingen van het apparaat (type 28/17) en controleert elke wijziging.

Meer detail staat in [PROTOCOL.md](PROTOCOL.md) (Engels).

## 3. De MQTT-broker voorbereiden

### 3.1 Een aparte gebruiker voor de monitors

Geef de monitors hun **eigen** gebruiker. Gebruik niet de gebruiker van Home Assistant.

**Mosquitto-add-on:** Instellingen → Add-ons → Mosquitto broker → *Configuratie* → **Logins**:

```yaml
logins:
  - username: qingping
    password: "kies-een-lang-wachtwoord"
```

### 3.2 Rechten beperken (ACL)

Dit is belangrijker dan het lijkt. Het apparaat accepteert via het down-topic een opdracht om
**nieuwe firmware te installeren, zonder handtekeningcontrole**. Wie naar `qingping/<MAC>/down`
mag schrijven, kan het apparaat dus overnemen.

1. Zet in de Mosquitto-configuratie onder **Customize**:
   ```yaml
   customize:
     active: true
     folder: mosquitto
   ```
2. Maak in `/share/mosquitto/` twee bestanden. Voorbeelden staan in
   [`examples/mosquitto/`](../examples/mosquitto/):
   - `acl.conf` met:
     ```
     acl_file /share/mosquitto/accesscontrollist
     ```
   - `accesscontrollist` met:
     ```
     # Home Assistant (de gebruiker die de MQTT-integratie gebruikt)
     user homeassistant
     topic readwrite #

     # Qingping-monitors: alleen eigen up schrijven, down lezen
     user qingping
     topic write qingping/+/up
     topic read  qingping/+/down
     ```
     Pas `homeassistant` aan naar de gebruiker die jouw MQTT-integratie gebruikt. Geef andere
     gebruikers (Zigbee2MQTT, ESPHome en dergelijke) **geen** schrijfrecht op `qingping/#`.
3. Herstart de Mosquitto-add-on.

> Zet de broker **nooit** open naar het internet. Het apparaat praat MQTT zonder versleuteling.

## 4. De integratie installeren

**Via HACS:** open [deze repository in HACS](https://my.home-assistant.io/redirect/hacs_repository/?owner=GruttePier013&repository=mqtt_qingping_air_monitor&category=integration),
of ga naar HACS → ⋮ → *Aangepaste repositories* → `https://github.com/GruttePier013/mqtt_qingping_air_monitor`,
categorie *Integratie*. Zoek **QingPing CGDN1** → *Downloaden* → herstart Home Assistant.

**Handmatig:** download `qingping_cgdn1.zip` van de
[nieuwste release](https://github.com/GruttePier013/mqtt_qingping_air_monitor/releases/latest), pak hem
uit in `config/custom_components/qingping_cgdn1/` en herstart Home Assistant.

## 5. Het apparaat naar je broker laten wijzen

> **Publiceert de monitor al naar deze broker**, bijvoorbeeld na een migratie naar een nieuwe Home Assistant met
> dezelfde broker? Sla deze stap over en ga naar [stap 7](#7-het-apparaat-toevoegen). **Zit hij op je wifi, maar nog
> met de oude broker?** Kies dan bij variant 1 *nieuwe MQTT-instellingen pushen*; je wifi-wachtwoord is niet nodig.

De monitor moet één keer je wifi-netwerk en broker leren. Behalve bij een poging
om alleen nieuwe MQTT-instellingen te pushen, staat de monitor daarvoor in
**koppelmodus**: houd de **balk bovenop ongeveer 8 seconden** ingedrukt tot het grote wifi-icoon verschijnt.

### 5A. Aanbevolen: via Bluetooth, geen account, geen cloud

Hierbij gaan je wifi- en MQTT-gegevens rechtstreeks via Bluetooth naar de monitor. Je hebt **geen
Qingping-account, geen app en geen internet** nodig, en Qingping krijgt niets te zien. Het **wifi-MAC** voor de topics is het **Bluetooth-MAC min 2** (bevestigd op de CGDN1);
dat rekent de integratie of de tool zelf uit.

#### Variant 1: vanuit Home Assistant (het makkelijkst)

Nodig: Bluetooth in Home Assistant bij de monitor, dus een Bluetooth-adapter of een **ESPHome
Bluetooth-proxy met actieve verbindingen** (`bluetooth_proxy: active: true`).

1. Installeer eerst de integratie ([stap 4](#4-de-integratie-installeren)). Onder Instellingen → Apparaten &
   diensten verschijnt **"Ontdekt: QingPing (MQTT) …"** → *Toevoegen*, ook als de monitor niet in koppelmodus staat.
2. Kies:
   - **Zit al op mijn wifi: nieuwe MQTT-instellingen pushen** om alleen de broker te wijzigen. Dit wordt eerst
     zonder koppelmodus geprobeerd. Weigert de monitor of blijft hij stil, zet hem dan in koppelmodus en
     kies *Opnieuw schrijven*.
   - **Wifi- en MQTT-instellingen allemaal opnieuw instellen** voor een nieuwe of geresette monitor, of een
     ander wifi-netwerk. Zet de monitor eerst in koppelmodus.
3. Vul in:
   | Veld | Waarde |
   |---|---|
   | Wifi-netwerk / -wachtwoord (alleen bij allemaal opnieuw) | je 2,4 GHz-netwerk (bij voorkeur het IoT-netwerk) |
   | MQTT-broker (LAN-IP) | het IP van Home Assistant/Mosquitto, al voor-ingevuld |
   | MQTT-poort | `1883` |
   | MQTT-gebruiker / -wachtwoord | de aparte gebruiker uit stap 3.1 |
4. Home Assistant schrijft de gegevens via Bluetooth, wacht tot de monitor publiceert (maximaal 2
   minuten) en voegt hem toe. Klaar; stap 6 en 7 kun je overslaan.

> De wachtwoorden worden alleen tijdens deze wizard gebruikt. Ze worden niet opgeslagen en niet
> gelogd. Daarom is dit bewust geen *action*: de data van een action komt als `call_service`-event in
> de database terecht, en dan zouden de wachtwoorden leesbaar in `home-assistant_v2.db` staan.

**Lukt het niet?** Bij "monitor niet bereikbaar" staat er geen verbindbare Bluetooth-adapter of
proxy dicht genoeg bij, of de monitor staat niet meer in koppelmodus (die vervalt na een tijdje).
Bij "nog geen bericht" na het pushen van alleen MQTT: zet de monitor in koppelmodus en schrijf opnieuw.
In andere gevallen kloppen dan meestal het wifi-wachtwoord, het IP of de ACL niet.

#### Variant 2: vanaf een pc (Windows-app of commandoregel)

**Windows 11, met een venster (aanbevolen op een pc):**

1. Download `QingpingProvision.exe` van de
   [releases-pagina](https://github.com/GruttePier013/mqtt_qingping_air_monitor/releases) en dubbelklik
   erop. Python is dan niet nodig. Waarschuwt SmartScreen, klik dan op *Meer informatie → Toch uitvoeren*.
   Heb je Python, dan kun je ook dubbelklikken op `tools\qingping-provision\start_gui.bat`.
2. Zet de monitor in koppelmodus en klik op **Zoeken**. Kies de monitor; het wifi-MAC wordt ingevuld.
3. Vul het wifi-netwerk en de MQTT-broker in (LAN-IP, poort, gebruiker, wachtwoord).
4. **Controleren** laat zien wat er geschreven wordt. **Naar monitor schrijven** stelt hem in.
5. Na ongeveer een minuut staat hij in Home Assistant onder *Ontdekt*.

De wachtwoorden worden nooit opgeslagen. De overige velden onthoudt het programma voor de volgende monitor.

**Via de commandoregel** (Windows, macOS, Linux): gebruik
[`tools/qingping-provision`](../tools/qingping-provision/README.md).

1. **Windows:** installeer Python 3.11+ van python.org (vink *Add python.exe to PATH* aan) en zet Bluetooth aan.
2. Installeren (PowerShell, in de repo-map):
   ```powershell
   cd tools\qingping-provision
   py -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
3. Monitor in koppelmodus, dan zoeken:
   ```powershell
   python qingping_provision.py scan
   ```
   Je ziet het Bluetooth-adres en het berekende wifi-MAC.
4. Schrijven (de wachtwoorden worden gevraagd zonder dat ze op het scherm verschijnen):
   ```powershell
   python qingping_provision.py provision --address 7C:C2:94:00:BE:F1 `
       --ssid MijnIoTNetwerk --mqtt-host 192.168.x.x --mqtt-user qingping
   ```
   Met `--dry-run` controleer je eerst wat er geschreven zou worden.
5. Na ongeveer een minuut verschijnt de monitor in Home Assistant onder *Ontdekt*.

Op macOS toont Bluetooth geen MAC-adres maar een UUID. Geef dan `--wifi-mac` op, of laat de
monitor het zelf vertellen met `--read-wifi-mac`.

#### Variant 3: de originele Linux-tool

[`tools/qingping-ble-setup`](../tools/qingping-ble-setup/README.md) bevat de oorspronkelijke tool
van bitrate16 (AGPL-3.0, ongewijzigd). Die heeft Linux met `gatttool` nodig. Gebruik bij voorkeur
variant 1 of 2.

**Beperkingen voor alle varianten:** geen spaties in MQTT-host, -gebruiker of -wachtwoord en geen
`"` in de wifi-naam of het wifi-wachtwoord, want het instelprotocol scheidt velden met spaties en
aanhalingstekens. TLS kan het protocol niet instellen.

### 5B. Alternatief: via de Qingping developer portal

Gebruik dit als Bluetooth niet lukt. De portal stuurt de configuratie via de cloud van Qingping:
Qingping **bewaart dan je broker-adres en de MQTT-gebruiker en het wachtwoord van de monitor**, en
de monitor heeft tijdens het instellen internet nodig.


1. Installeer **Qingping+** of **Qingping IoT** en voeg de monitor toe. Krijg je hem niet gevonden,
   zet hem dan eerst in koppelmodus.
2. Log met hetzelfde account in op <https://developer.qingping.co>. Gebruik een pc; de site werkt
   slecht op een telefoon.
3. Ga naar **Private Access Config → Configurations → Add Configuration**:
   | Veld | Waarde |
   |---|---|
   | Device model | Qingping Air Monitor Lite |
   | Private type | **Self-built MQTT** |
   | Host | het **LAN-IP** van je broker (bijv. `192.168.x.x`) |
   | Port | `1883` |
   | User name / Password | de gebruiker uit stap 3.1 |
   | Up topic | `qingping/{mac}/up` |
   | Down topic | `qingping/{mac}/down` |
4. Ga naar **Push Configuration** (of *Device*), kies je monitor en koppel de configuratie eraan.
5. Zet de monitor in koppelmodus en stel wifi opnieuw in via de app. Bij het opnieuw
   verbinden haalt de monitor de MQTT-configuratie op. **Wacht ongeveer een minuut**; het eerste
   bericht komt niet meteen.
6. Blokkeer daarna bij voorkeur het internet van de monitor (zie [stap 11](#11-privacy-en-beveiliging-dichtzetten)).
7. Ga door naar [stap 6](#6-controleren-of-er-berichten-binnenkomen).

## 6. Controleren of er berichten binnenkomen

Instellingen → Apparaten & diensten → **MQTT** → *Configureren* → **Luisteren naar een topic** →
`qingping/#` → *Begin met luisteren*.

Binnen een minuut hoort een bericht als dit te verschijnen:

```json
{"type": "13", "wifi_mac": "7CC29400BEEF", "sw_version": "4.8.5", ...}
```

| Wat je ziet | Betekenis |
|---|---|
| Niets | De monitor bereikt de broker niet: verkeerd IP, gebruiker of wachtwoord, of geen wifi. Kijk in het log van de Mosquitto-add-on. |
| `Not authorized` in het Mosquitto-log | De ACL klopt niet (stap 3.2). |
| Type 10 dat steeds terugkomt | Normaal zolang de integratie nog niet draait; die beantwoordt het. |

## 7. Het apparaat toevoegen

- **Automatisch:** onder Instellingen → Apparaten & diensten verschijnt **"Ontdekt: Qingping Air
  Monitor Lite"**. Klik op *Toevoegen* en geef hem een naam, bijv. "Woonkamer".
- **Handmatig:** *Integratie toevoegen* → **QingPing CGDN1**. De integratie luistert 10 seconden
  en toont de monitors die hij hoort. Anders vul je het MAC uit het topic in.

Na een paar seconden lopen temperatuur, vocht, CO₂ en PM binnen. In de eerste minuut stelt de
integratie ook de klok, de tijdzone en het interval van de geschiedenis in.

## 8. Instellen en gebruiken

Op de apparaatpagina vind je drie groepen:

**Sensoren:** temperatuur (gefilterd), vocht, CO₂, PM2.5, PM10. "Temperatuur ongefilterd" staat
standaard uit.

**Configuratie** (wordt naar het apparaat geschreven en teruggelezen):

| Entiteit | Toelichting |
|---|---|
| Verversingsinterval | Hoe vaak realtime-metingen binnenkomen, 5–120 s (standaard 15 s) |
| Temperatuur-/vocht-/CO₂-/PM-offset | Correctie in eenheden; bij temperatuur en CO₂ ook in procenten |
| Schermweergave | Wisselend, huidige meting, klok + wisselend, klok + huidige |
| Nachtmodus start/einde | Scherm gedimd of uit in dit venster |
| Automatisch uitschakelen | Alleen op batterij, 0 = nooit |
| Klokweergave, Temperatuureenheid scherm | 24/12 uur, °C/°F |
| CO2 automatische kalibratie (ASC) | Laat aan, tenzij de monitor nooit buitenlucht ziet |
| Tijdzone | Wordt automatisch bijgehouden, inclusief zomertijd |
| PM-/CO₂-meetinterval | Standaard uit; eenheid niet gedocumenteerd, alleen voor experimenten |

> "Scherm uit na" doet op recente firmware niets; Qingping noemt die instelling zelf nutteloos.

**Diagnose:** status (realtime/online/offline, met als attributen laatste rapport, rapporttype en
verwacht interval), batterij en laadstatus, firmware, wifi-signaal, sensorstatus, CO₂-kalibratiestatus.

| Status | Betekenis |
|---|---|
| `realtime` | Realtime-rapporten (type 12) komen binnen |
| `online` | Er komen berichten binnen, maar geen realtime (alleen historie/info) |
| `offline` | 5 minuten niets ontvangen |

## 9. Temperatuurfilter

De CGDN1 corrigeert zijn temperatuur voor de eigen warmte van scherm, wifi en laden. Als die
correctie omschakelt, **springt** de temperatuur binnen seconden een graad of meer. Het filter:

1. ziet een sprong van **≥ 1,0 °C binnen 120 s** eerst als *kandidaat* en houdt de oude waarde vast:
   - terug op het oude niveau (binnen 0,4 °C) voordat hij bevestigd is: kortstondig, genegeerd, geen melding;
   - zakt de waarde langzaam terug naar het oude niveau (onder 75 % van de sprong): een
     zelfopwarmingseffect. Dat wordt **nooit gecorrigeerd**; het oude niveau blijft staan tot de meting
     terug is (binnen 0,2 °C, of 10 minuten vlak binnen 0,4 °C), hooguit 2 uur;
   - blijft het nieuwe niveau 2 minuten vlak (spreiding ≤ 0,2 °C, zakt niet terug): een echte sprong. Die
     gaat in een *correctie* (maximaal ±5 °C) en er komt een melding onder *Reparaties*. Bij een daling is
     de correctie positief (er wordt bij opgeteld), bij een stijging negatief;
   - springt de waarde terug naar een niveau dat de laatste 6 uur minstens 15 minuten stabiel was (na een
     langzame drift): het apparaat is hersteld, de sprong wordt niet gecorrigeerd;
   - een correctie is **voorlopig**: ze verdwijnt als de meting binnen 2 uur terugzakt (het oude niveau
     blijft dan staan), als de meting 10 minuten minstens halverwege terug is, en ze vervalt na 6 uur
     tenzij je haar in de melding houdt. Correctie, status en de niveaugeschiedenis blijven bewaard na een
     herstart;
2. negeert uitschieters van meer dan 0,5 °C ten opzichte van de mediaan van de laatste 6 metingen;
3. dempt licht (ongeveer 4 metingen).

De melding onder Reparaties vraagt welk niveau klopt: *Het oude niveau klopt: correctie houden*
(vervalt dan niet meer) of *Het nieuwe niveau klopt: correctie op 0 zetten*. Je kunt de entiteit
*Temperatuur-sprongcorrectie* ook zelf instellen; een handmatige waarde vervalt niet.

Elke melding begint met een link naar de apparaatpagina en gebruikt de naam zoals die in Home
Assistant staat (een naam die je het apparaat of de integratie gaf, anders de naam van de installatie).

## 10. Database en logboek klein houden

Aanbevolen in `configuration.yaml`; een volledig voorbeeld staat in
[`examples/recorder.yaml`](../examples/recorder.yaml):

**Laatste bericht zonder logboekspam.** Er is geen losse sensor "Laatst gezien" of "Rapporttype"
meer; die staan als attributen op **Status**. Een tijdstempel die bij elk bericht verandert, geeft
bij elk bericht een regel in *Activiteit*, en `logbook: exclude` helpt daar op de apparaatpagina niet
tegen. Daarom:

- verandert de status alleen bij een echte overgang (`realtime` / `online` / `offline`);
- wordt het attribuut `last_report` hooguit eens per minuut bijgewerkt (niet opgenomen in de recorder);
- wordt Status bij elk bericht opnieuw gemeld zonder wijziging. HA werkt dan alleen `last_reported`
  bij: geen event, geen logboekregel, geen extra databaserij.

Laatste bericht op je dashboard (Markdown-kaart):

```yaml
type: markdown
content: >-
  Laatste bericht: {{ relative_time(states.sensor.woonkamer_status.last_reported) }} geleden
```

```yaml
recorder:
  exclude:
    entity_globs:
      - sensor.*_extra_data
```

## 11. Privacy en beveiliging dichtzetten

Na de koppeling heeft het apparaat **geen internet** meer nodig. De volledige analyse staat in
[PRIVACY.md](PRIVACY.md) (Engels). In het kort:

0. **TLS of HTTPS?** Lokaal niet mogelijk: het instelprotocol kent geen TLS-optie, en de
   HTTPS-push van Qingping loopt via hun cloud. Afscherming via het netwerk is daarom de echte beveiliging.
1. **Zet de monitors in een IoT-VLAN of gastnetwerk** zonder toegang tot de rest van je netwerk,
   behalve MQTT (TCP 1883) naar je broker.
2. **Blokkeer internet** voor de monitors in je router of firewall. Laat je DNS de domeinen
   `*.cleargrass.com`, `*.qingping.co` en `*.mi.com` lokaal beantwoorden (bijvoorbeeld met
   `0.0.0.0`) in plaats van te laten verlopen; anders blijft het apparaat DNS-verzoeken sturen.
3. **ACL op de broker** zoals in stap 3.2: alleen Home Assistant mag naar `qingping/+/down` schrijven.
4. **Firmware-updates:** wil je updaten, zet internet dan tijdelijk open, update via de app en sluit
   daarna weer af. Let op: na een Bluetooth-koppeling hangt de monitor niet in de app.
5. De integratie bewaart **geen SSID, BSSID of HomeKit-salt**, ook al stuurt het apparaat die mee.

## 12. Terug naar HomeKit of de Qingping-app

HomeKit is geen schakelaar maar een **andere manier van koppelen**. Portal, MQTT en de
Bluetooth-tool kunnen HomeKit dus niet aanzetten.

- **Naar HomeKit:** reset het netwerk (balk 8 s), voeg de monitor toe in de **Woning**-app (of in HA
  met *HomeKit Device*) met de code op het apparaat.
- **Naar de Qingping-app:** reset het netwerk en voeg hem toe in Qingping+ of Qingping IoT.
- **Helemaal opnieuw:** fabrieksreset volgens de handleiding van Qingping.

Verwijder daarna de oude invoer van deze integratie, anders blijft de melding "offline" staan.

## 13. Problemen oplossen

| Probleem | Oplossing |
|---|---|
| Niets ontdekt | Stap 6: komen er berichten binnen op `qingping/#`? |
| Berichten komen binnen, entiteiten blijven "niet beschikbaar" | De HA-gebruiker mag niet naar `qingping/+/down` schrijven, dus het type-11-antwoord komt niet aan. Controleer de ACL. |
| Maar één update per 15 minuten | Zelfde oorzaak: het realtime-verzoek komt niet aan. |
| Instelling springt terug | Download de diagnostiek: onder `settings.raw` staat wat het apparaat zelf meldt. Sommige keys negeert de firmware. |
| Klok of nachtmodus klopt niet | Controleer de tijdzone van Home Assistant; de integratie neemt die over. |
| "Offline" na een herstart | Normaal tot het eerste bericht; verdwijnt vanzelf. |
| Temperatuur maakt rare sprongen | Het filter vangt ze op; zie stap 9. Vergelijk met "Temperatuur ongefilterd". |

**Debug-logging aanzetten:**

```yaml
logger:
  logs:
    custom_components.qingping_cgdn1: debug
```

Voeg bij een issue altijd de **diagnostiek** toe: Instellingen → Apparaten → je monitor → ⋮ →
*Diagnostiek downloaden*. Daar zijn wachtwoorden, HomeKit-salt, SSID en BSSID al uit verwijderd.
