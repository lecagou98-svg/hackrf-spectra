/*
 * hackrf-spectra — BALISE DE TEST Wi-Fi / Bluetooth pour carte ESP32 D1 Mini
 * (module ESP32-WROOM-32, port USB-C, convertisseur USB-série CH340 ou CH9102).
 *
 * Même rôle et même protocole que firmware/m5stick-balise : une source 2,4 GHz CONNUE,
 * pilotée par hackrf-spectra (menu Stimulation > Balise de test M5StickC / ESP32), pour
 * vérifier l'inventaire des appareils (Pineapple, M5StickC, WiGLE), les alertes
 * « nouvel émetteur » et s'entraîner au mode localisation. Elle joue l'implant Wi-Fi
 * bon marché (module Espressif, comme beaucoup de caméras et micros espions).
 *
 * La carte n'émet RIEN au démarrage. Elle émet seulement sur commande du PC, pour une
 * durée limitée :
 *   BALISE WIFI <minutes>   point d'accès « OSE-TEST-xxxx », canal 6, mot de passe aléatoire
 *                           (personne ne peut s'y connecter), puissance réduite à 2 dBm
 *   BALISE BLE <minutes>    annonces Bluetooth basse consommation non connectables
 *                           « OSE-TEST-xxxx », puissance 0 dBm
 *   BALISE TOUT <minutes>   les deux
 *   STOP                    arrêt immédiat
 *   INFO                    se représenter
 * Durée : 1 à 30 minutes, arrêt automatique ensuite. La LED de la carte (GPIO 2) reste
 * allumée pendant toute l'émission. Bande 2400–2483,5 MHz (transmission de données à large
 * bande : 100 mW PIRE au plus, décision Arcep n° 2014-1263 modifiée) : très en dessous.
 *
 * Sortie : une ligne JSON par événement sur le port USB (115200 bauds), comme m5stick-balise :
 *   {"format":"hackrf-spectra-balise","version":1,"materiel":"ESP32 D1 Mini","nom":"OSE-TEST-1A2B",
 *    "wifi_mac":"…","ble_mac":"…"}                                    (au démarrage et sur « INFO »)
 *   {"type":"balise","etat":"on",…}, {"type":"etat","reste_s":540}, {"type":"balise","etat":"off",…}
 *
 * Compilation : Arduino IDE 2, paquet « esp32 by Espressif Systems » 3.3.x (comme le
 * M5StickC, fiche OSE section 9.4), carte « ESP32 Dev Module »,
 * Tools > Partition Scheme > « Huge APP (3MB No OTA/1MB SPIFFS) » : avec le réglage par défaut
 * (1,3 Mo), le programme (1,65 Mo) est refusé, « Sketch too big ». Aucune bibliothèque à ajouter.
 * Compilé avec 3.3.13, pas encore essayé sur une carte.
 * Procédure pas à pas : fiche OSE, section 14.5.
 *
 * LED : sur la plupart des D1 Mini ESP32 la LED bleue est sur GPIO 2, mais le sens
 * (allumée à l'état haut ou bas) varie selon les clones. Le test « LED » de la fiche
 * (section 14.5, partie B) dit lequel ; si la LED est éteinte pendant l'émission et
 * allumée au repos, passez LED_ACTIVE_HIGH à false et téléversez à nouveau.
 *
 * Licence : GPL-3.0-or-later (comme hackrf-spectra).
 */

#include <Arduino.h>
#include <WiFi.h>
#include <BLEDevice.h>
#include <BLEAdvertising.h>
#include <esp_mac.h>
#include <esp_random.h>

static const int LED_PIN = 2;             // LED de la carte D1 Mini ESP32
static const bool LED_ACTIVE_HIGH = true;  // false si la LED s'allume à l'état bas (voir en-tête)
static const uint8_t WIFI_CHANNEL = 6;
static const uint32_t MAX_MINUTES = 30;
static const uint32_t STATUS_EVERY_MS = 5000;

static char name[16];
static char wifiMac[18];
static char bleMac[18];
static bool wifiOn = false;
static bool bleOn = false;
static bool bleReady = false;
static uint32_t startMs = 0;
static uint32_t durationMs = 0;
static uint32_t lastStatusMs = 0;
static String line;

static void led(bool on) { digitalWrite(LED_PIN, (on == LED_ACTIVE_HIGH) ? HIGH : LOW); }

static void macToText(const uint8_t *m, char *out) {
  snprintf(out, 18, "%02X:%02X:%02X:%02X:%02X:%02X", m[0], m[1], m[2], m[3], m[4], m[5]);
}

static void hello() {
  Serial.printf("{\"format\":\"hackrf-spectra-balise\",\"version\":1,\"materiel\":\"ESP32 D1 Mini\","
                "\"nom\":\"%s\",\"wifi_mac\":\"%s\",\"ble_mac\":\"%s\"}\n", name, wifiMac, bleMac);
}

static void error(const char *msg) {
  Serial.printf("{\"type\":\"erreur\",\"message\":\"%s\"}\n", msg);
}

static void stopBeacon(const char *reason) {
  if (!wifiOn && !bleOn) return;
  if (wifiOn) {
    WiFi.softAPdisconnect(true);
    WiFi.mode(WIFI_OFF);
    wifiOn = false;
  }
  if (bleOn) {
    BLEDevice::getAdvertising()->stop();
    bleOn = false;
  }
  led(false);
  Serial.printf("{\"type\":\"balise\",\"etat\":\"off\",\"raison\":\"%s\"}\n", reason);
}

static bool startWifi() {
  char pass[17];
  for (int i = 0; i < 16; ++i) pass[i] = 'a' + (esp_random() % 26);   // aléatoire : aucune connexion possible
  pass[16] = 0;
  WiFi.mode(WIFI_AP);
  if (!WiFi.softAP(name, pass, WIFI_CHANNEL, 0, 1)) {
    WiFi.mode(WIFI_OFF);
    return false;
  }
  WiFi.setTxPower(WIFI_POWER_2dBm);
  wifiOn = true;
  return true;
}

static bool startBle() {
  if (!bleReady) {
    BLEDevice::init(name);
    bleReady = true;
  }
  BLEDevice::setPower(ESP_PWR_LVL_N0);
  BLEAdvertising *adv = BLEDevice::getAdvertising();
  BLEAdvertisementData data;
  data.setFlags(0x06);           // découverte générale, pas de Bluetooth classique
  data.setName(name);
  adv->setAdvertisementData(data);
  adv->setAdvertisementType(ADV_TYPE_NONCONN_IND);   // non connectable
  adv->setMinInterval(0x00A0);   // 100 ms
  adv->setMaxInterval(0x00A0);
  adv->start();
  bleOn = true;
  return true;
}

static void startBeacon(const String &mode, long minutes) {
  if (minutes < 1 || minutes > (long)MAX_MINUTES) {
    error("duree hors limites (1 a 30 minutes)");
    return;
  }
  if (mode != "WIFI" && mode != "BLE" && mode != "TOUT") {
    error("mode inconnu (WIFI, BLE ou TOUT)");
    return;
  }
  stopBeacon("commande");
  bool ok = true;
  if (mode == "WIFI" || mode == "TOUT") ok = startWifi() && ok;
  if (ok && (mode == "BLE" || mode == "TOUT")) ok = startBle() && ok;
  if (!ok) {
    stopBeacon("erreur");
    error("demarrage de la balise impossible");
    return;
  }
  startMs = millis();
  lastStatusMs = startMs;
  durationMs = (uint32_t)minutes * 60000UL;
  led(true);
  Serial.printf("{\"type\":\"balise\",\"etat\":\"on\",\"mode\":\"%s\",\"nom\":\"%s\",\"canal\":%d,"
                "\"duree_s\":%lu,\"wifi_mac\":\"%s\",\"ble_mac\":\"%s\",\"wifi_dbm\":%d,\"ble_dbm\":%d}\n",
                wifiOn && bleOn ? "tout" : (wifiOn ? "wifi" : "ble"), name, wifiOn ? WIFI_CHANNEL : 0,
                (unsigned long)(durationMs / 1000), wifiMac, bleMac, wifiOn ? 2 : -99, bleOn ? 0 : -99);
}

static void handle(String cmd) {
  cmd.trim();
  cmd.toUpperCase();
  if (cmd.length() == 0) return;
  if (cmd == "STOP") {
    if (wifiOn || bleOn) stopBeacon("stop");
    else Serial.println("{\"type\":\"balise\",\"etat\":\"off\",\"raison\":\"deja arretee\"}");
    return;
  }
  if (cmd == "INFO") {
    hello();
    return;
  }
  if (cmd.startsWith("BALISE ")) {
    int sp = cmd.indexOf(' ', 7);
    if (sp < 0) {
      error("syntaxe : BALISE WIFI|BLE|TOUT <minutes>");
      return;
    }
    startBeacon(cmd.substring(7, sp), cmd.substring(sp + 1).toInt());
    return;
  }
  error("commande inconnue");
}

void setup() {
  pinMode(LED_PIN, OUTPUT);
  led(false);
  Serial.begin(115200);
  delay(1500);
  uint8_t m[6];
  esp_read_mac(m, ESP_MAC_WIFI_SOFTAP);
  macToText(m, wifiMac);
  snprintf(name, sizeof name, "OSE-TEST-%02X%02X", m[4], m[5]);
  esp_read_mac(m, ESP_MAC_BT);
  macToText(m, bleMac);
  WiFi.mode(WIFI_OFF);
  hello();
}

void loop() {
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\n' || c == '\r') {
      handle(line);
      line = "";
    } else if (line.length() < 64) {
      line += c;
    }
  }
  if (wifiOn || bleOn) {
    uint32_t elapsed = millis() - startMs;
    if (elapsed >= durationMs) {
      stopBeacon("fin");
    } else if (millis() - lastStatusMs >= STATUS_EVERY_MS) {
      lastStatusMs = millis();
      Serial.printf("{\"type\":\"etat\",\"reste_s\":%lu}\n", (unsigned long)((durationMs - elapsed) / 1000));
    }
  }
  delay(10);
}
