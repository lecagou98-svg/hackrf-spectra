/*
 * hackrf-spectra — BALISE DE TEST Wi-Fi 2,4 / 5 GHz et Bluetooth pour ESP32-C5-DevKitC-1.
 *
 * Même rôle et même protocole que firmware/esp32-balise, avec en plus un point d'accès en
 * 5 GHz : une source CONNUE, pilotée par hackrf-spectra (menu Stimulation > Balise de test),
 * pour vérifier que la chaîne de détection voit aussi un implant Wi-Fi 5 GHz.
 *
 * La carte n'émet RIEN au démarrage. Elle émet seulement sur commande du PC, pour une
 * durée limitée :
 *   BALISE WIFI <minutes>   point d'accès « OSE-TEST-xxxx » en 2,4 GHz, canal 6
 *   BALISE WIFI5 <minutes>  le même en 5 GHz, canal 36 (5180 MHz)
 *   BALISE BLE <minutes>    annonces Bluetooth basse consommation non connectables, 0 dBm
 *   BALISE TOUT <minutes>   Wi-Fi 2,4 GHz et Bluetooth
 *   BALISE TOUT5 <minutes>  Wi-Fi 5 GHz et Bluetooth
 *   STOP                    arrêt immédiat
 *   INFO                    se représenter
 * La puce n'a qu'une radio Wi-Fi : une seule bande à la fois. Mot de passe aléatoire (personne
 * ne peut s'y connecter), Wi-Fi réglé à 2 dBm. Durée : 1 à 30 minutes, arrêt automatique.
 * LED de la carte ROUGE pendant toute l'émission.
 *
 * Bandes : 2400–2483,5 MHz (100 mW PIRE au plus, décision Arcep n° 2014-1263 modifiée) et
 * 5150–5250 MHz (200 mW PIRE au plus, intérieur et extérieur limité, décision Arcep
 * n° 2022-1960 modifiée par la n° 2026-0002). Le canal 36 est choisi parce que les canaux 52 à
 * 144 exigent la détection des radars (DFS), que l'ESP32-C5 ne fait pas en point d'accès.
 *
 * Sortie : une ligne JSON par événement (115200 bauds), comme esp32-balise. « wifi5_canal »
 * dans la ligne de présentation annonce au logiciel que la carte sait émettre en 5 GHz.
 *
 * Branchement : la carte a deux ports USB-C. Prenez celui marqué « UART », pas celui marqué « USB ».
 *
 * Compilation : Arduino IDE 2, paquet « esp32 by Espressif Systems » 3.3.13, carte
 * « ESP32C5 Dev Module », Tools > Partition Scheme > « Huge APP (3MB No OTA/1MB SPIFFS) »
 * (avec le réglage par défaut, le programme est trop gros). Aucune bibliothèque à ajouter.
 * Compilé avec 3.3.13, PAS ENCORE essayé sur une carte.
 *
 * Licence : GPL-3.0-or-later (comme hackrf-spectra).
 */

#include <Arduino.h>
#include <WiFi.h>
#include <esp_wifi.h>
#include <BLEDevice.h>
#include <BLEAdvertising.h>
#include <esp_mac.h>
#include <esp_random.h>

static const uint8_t WIFI_CHANNEL = 6;     // 2437 MHz
static const uint8_t WIFI5_CHANNEL = 36;   // 5180 MHz : bande 5150–5250 MHz, sans radar à éviter (DFS)
static const uint32_t MAX_MINUTES = 30;
static const uint32_t STATUS_EVERY_MS = 5000;

static char name[16];
static char wifiMac[18];
static char bleMac[18];
static bool wifiOn = false;
static uint8_t wifiChannel = 0;           // canal réellement relu après démarrage
static bool bleOn = false;
static bool bleReady = false;
static uint32_t startMs = 0;
static uint32_t durationMs = 0;
static uint32_t lastStatusMs = 0;
static String line;

static void led(bool on) { rgbLedWrite(RGB_BUILTIN, on ? 40 : 0, 0, 0); }   // rouge = émission

static void macToText(const uint8_t *m, char *out) {
  snprintf(out, 18, "%02X:%02X:%02X:%02X:%02X:%02X", m[0], m[1], m[2], m[3], m[4], m[5]);
}

static void hello() {
  Serial.printf("{\"format\":\"hackrf-spectra-balise\",\"version\":1,\"materiel\":\"ESP32-C5\","
                "\"nom\":\"%s\",\"wifi_mac\":\"%s\",\"ble_mac\":\"%s\",\"wifi5_canal\":%d}\n",
                name, wifiMac, bleMac, WIFI5_CHANNEL);
}

static void error(const char *msg) {
  Serial.printf("{\"type\":\"erreur\",\"message\":\"%s\"}\n", msg);
}

static void stopBeacon(const char *reason) {
  if (!wifiOn && !bleOn) return;
  if (wifiOn) {
    WiFi.mode(WIFI_OFF);   // pas softAPdisconnect(), qui rallume le point d'accès pour le vider
    wifiOn = false;
  }
  if (bleOn) {
    BLEDevice::getAdvertising()->stop();
    bleOn = false;
  }
  led(false);
  Serial.printf("{\"type\":\"balise\",\"etat\":\"off\",\"raison\":\"%s\"}\n", reason);
}

// Démarre le point d'accès sur une seule bande. La bande et la puissance réduite sont réglées
// en mode station (qui n'émet rien), avant d'allumer le point d'accès ; puis le canal et la
// puissance sont relus : au moindre écart, l'émission est coupée.
static bool startWifi(bool band5) {
  const uint8_t wanted = band5 ? WIFI5_CHANNEL : WIFI_CHANNEL;
  char pass[17];
  for (int i = 0; i < 16; ++i) pass[i] = 'a' + (esp_random() % 26);   // aléatoire : aucune connexion possible
  pass[16] = 0;
  WiFi.persistent(false);
  bool ok = WiFi.STA.begin(false) && esp_wifi_set_country_code("FR", false) == ESP_OK
            && WiFi.setBandMode(band5 ? WIFI_BAND_MODE_5G_ONLY : WIFI_BAND_MODE_2G_ONLY)
            && WiFi.setTxPower(WIFI_POWER_2dBm) && WiFi.softAP(name, pass, wanted, 0, 1)
            && WiFi.enableSTA(false) && WiFi.softAPbandwidth(WIFI_BW_HT20)
            && WiFi.setTxPower(WIFI_POWER_2dBm);
  uint8_t primary = 0;
  wifi_second_chan_t second = WIFI_SECOND_CHAN_NONE;
  ok = ok && esp_wifi_get_channel(&primary, &second) == ESP_OK && primary == wanted
       && WiFi.getTxPower() <= WIFI_POWER_2dBm;
  if (!ok) {
    WiFi.mode(WIFI_OFF);
    return false;
  }
  wifiChannel = primary;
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
  adv->setScanResponse(false);
  adv->setAdvertisementType(BLE_GAP_CONN_MODE_NON);   // non connectable (pile NimBLE de l'ESP32-C5)
  adv->setMinInterval(0x00A0);   // 100 ms
  adv->setMaxInterval(0x00A0);
  bleOn = adv->start();
  return bleOn;
}

static void startBeacon(const String &mode, long minutes) {
  if (minutes < 1 || minutes > (long)MAX_MINUTES) {
    error("duree hors limites (1 a 30 minutes)");
    return;
  }
  const bool band5 = mode == "WIFI5" || mode == "TOUT5";
  const bool withWifi = band5 || mode == "WIFI" || mode == "TOUT";
  const bool withBle = mode == "BLE" || mode == "TOUT" || mode == "TOUT5";
  if (!withWifi && !withBle) {
    error("mode inconnu (WIFI, WIFI5, BLE, TOUT ou TOUT5)");
    return;
  }
  stopBeacon("commande");
  bool ok = true;
  if (withWifi) ok = startWifi(band5);
  if (ok && withBle) ok = startBle();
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
                wifiOn && bleOn ? (band5 ? "tout5" : "tout") : (wifiOn ? (band5 ? "wifi5" : "wifi") : "ble"),
                name, wifiOn ? wifiChannel : 0,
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
      error("syntaxe : BALISE WIFI|WIFI5|BLE|TOUT|TOUT5 <minutes>");
      return;
    }
    startBeacon(cmd.substring(7, sp), cmd.substring(sp + 1).toInt());
    return;
  }
  error("commande inconnue");
}

void setup() {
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
