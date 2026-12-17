/*
 * hackrf-spectra — scanner Wi-Fi / BLE PASSIF pour M5StickC Plus (ESP32-PICO-D4).
 *
 * Réception seule :
 *   - Wi-Fi : scan PASSIF (WiFi.scanNetworks(..., passive = true)) : le boîtier écoute les
 *     balises des points d'accès sur chaque canal, sans envoyer de demande de sondage.
 *     Il ne se connecte à aucun réseau et ne crée aucun point d'accès.
 *   - BLE : scan PASSIF (setActiveScan(false)) : écoute des annonces, sans demande de
 *     réponse (« scan request »). Aucune connexion, aucune annonce émise.
 *
 * Sortie : une ligne JSON par appareil sur le port USB (115200 bauds), lue par hackrf-spectra :
 *   {"format":"hackrf-spectra-scanner","version":2,"materiel":"M5StickC Plus"}   (au démarrage)
 *   {"type":"wifi","mac":"24:0A:C4:12:34:56","ssid":"cam-4821","rssi":-41,"ch":6}
 *   {"type":"ble","mac":"C4:12:34:56:78:9A","addr":"random","name":"Tile","rssi":-62,"mfg":76,
 *    "adv":"02011A0BFF4C0012..."}       (annonce brute en hexadécimal, depuis la version 2)
 *   {"type":"cycle","n":12}                                                        (fin de cycle)
 * L'heure est ajoutée par le PC à la réception.
 *
 * Compilation : Arduino IDE 2, carte « M5StickCPlus » du paquet « esp32 by Espressif Systems »
 * version 3.3.x (pas 4.x, dont l'API BLE est différente). Aucune bibliothèque à ajouter.
 * L'écran reste éteint et la LED n'est pas utilisée.
 *
 * Diagnostic : au démarrage, des lignes lisibles commençant par « m5stick-scanner : » sont
 * écrites dans le moniteur série (cause du dernier redémarrage, Wi-Fi prêt, Bluetooth prêt,
 * « m5stick-scanner prêt »). hackrf-spectra les ignore (il ne lit que les lignes JSON).
 * Si le boîtier redémarre en boucle, ces lignes se répètent et la cause s'affiche.
 *
 * Licence : GPL-3.0-or-later (comme hackrf-spectra).
 */

#include <Arduino.h>
#include <esp_system.h>
#include <WiFi.h>
#include <BLEDevice.h>
#include <BLEScan.h>
#include <BLEAdvertisedDevice.h>

static const uint32_t WIFI_MS_PER_CHANNEL = 250;
static const uint32_t BLE_SCAN_SECONDS = 4;
static const uint32_t HELLO_EVERY_CYCLES = 10;   // ré-annonce périodique (logiciel lancé après le boîtier)
static const char HELLO[] =
    "{\"format\":\"hackrf-spectra-scanner\",\"version\":2,\"materiel\":\"M5StickC Plus\"}";

// Ligne lisible pour le moniteur série, vidée tout de suite (visible même si un plantage suit).
static void diag(const char *msg) {
  Serial.print("m5stick-scanner : ");
  Serial.println(msg);
  Serial.flush();
}

static const char *resetReasonText(esp_reset_reason_t r) {
  switch (r) {
    case ESP_RST_POWERON:   return "mise sous tension";
    case ESP_RST_EXT:       return "broche de reset";
    case ESP_RST_SW:        return "redemarrage logiciel";
    case ESP_RST_PANIC:     return "PLANTAGE (exception)";
    case ESP_RST_INT_WDT:   return "PLANTAGE (chien de garde interruption)";
    case ESP_RST_TASK_WDT:  return "PLANTAGE (chien de garde tache)";
    case ESP_RST_WDT:       return "PLANTAGE (chien de garde)";
    case ESP_RST_DEEPSLEEP: return "reveil de veille";
    case ESP_RST_BROWNOUT:  return "BAISSE DE TENSION (alimentation ou batterie)";
    case ESP_RST_SDIO:      return "SDIO";
    default:                return "inconnue";
  }
}

static void printJsonString(const char *s) {
  Serial.print('"');
  for (; *s; ++s) {
    unsigned char c = (unsigned char)*s;
    if (c == '"' || c == '\\') {
      Serial.print('\\');
      Serial.print((char)c);
    } else if (c < 0x20) {
      Serial.printf("\\u%04x", c);
    } else {
      Serial.print((char)c);
    }
  }
  Serial.print('"');
}

class PassiveCallbacks : public BLEAdvertisedDeviceCallbacks {
  void onResult(BLEAdvertisedDevice dev) override {
    String mac = dev.getAddress().toString();
    mac.toUpperCase();
    Serial.print("{\"type\":\"ble\",\"mac\":\"");
    Serial.print(mac);
    Serial.print("\",\"addr\":\"");
    Serial.print(dev.getAddressType() == 0 ? "public" : "random");
    Serial.print("\",\"rssi\":");
    Serial.print(dev.getRSSI());
    if (dev.haveName()) {
      Serial.print(",\"name\":");
      printJsonString(dev.getName().c_str());
    }
    if (dev.haveManufacturerData()) {
      String md = dev.getManufacturerData();
      if (md.length() >= 2) {
        int company = (uint8_t)md[0] | ((uint8_t)md[1] << 8);
        Serial.print(",\"mfg\":");
        Serial.print(company);
      }
    }
    // Annonce brute (31 octets au plus en scan passif) : le PC y reconnaît les traceurs
    // (AirTag, SmartTag, Tile, réseau Localiser de Google) sans que le boîtier n'émette rien.
    uint8_t *payload = dev.getPayload();
    size_t len = dev.getPayloadLength();
    if (payload != nullptr && len > 0) {
      if (len > 62) len = 62;
      Serial.print(",\"adv\":\"");
      for (size_t k = 0; k < len; ++k) {
        Serial.printf("%02X", payload[k]);
      }
      Serial.print('"');
    }
    Serial.println("}");
  }
};

static BLEScan *bleScan = nullptr;
static PassiveCallbacks callbacks;
static uint32_t cycle = 0;

void setup() {
  Serial.begin(115200);
  delay(1500);  // laisse le temps au moniteur série / au PC d'ouvrir le port
  Serial.println();
  diag("demarrage");
  char buf[96];
  snprintf(buf, sizeof buf, "cause du dernier redemarrage = %s", resetReasonText(esp_reset_reason()));
  diag(buf);
  snprintf(buf, sizeof buf, "memoire libre = %lu octets", (unsigned long)ESP.getFreeHeap());
  diag(buf);

  WiFi.mode(WIFI_STA);   // mode station, jamais connecté : aucune trame émise par le scan passif
  WiFi.disconnect();
  diag("Wi-Fi pret (scan passif)");

  BLEDevice::init("");
  bleScan = BLEDevice::getScan();
  bleScan->setActiveScan(false);  // PASSIF
  bleScan->setAdvertisedDeviceCallbacks(&callbacks, false);
  bleScan->setInterval(100);
  bleScan->setWindow(99);
  diag("Bluetooth pret (scan passif)");

  snprintf(buf, sizeof buf, "memoire libre = %lu octets", (unsigned long)ESP.getFreeHeap());
  diag(buf);
  diag("pret, premier cycle Wi-Fi puis BLE (environ 8 s)");
  Serial.println(HELLO);
}

void loop() {
  int n = WiFi.scanNetworks(false, true, true, WIFI_MS_PER_CHANNEL);  // asynchrone non, cachés oui, PASSIF oui
  for (int i = 0; i < n; ++i) {
    String mac = WiFi.BSSIDstr(i);
    mac.toUpperCase();
    Serial.print("{\"type\":\"wifi\",\"mac\":\"");
    Serial.print(mac);
    Serial.print("\",\"ssid\":");
    printJsonString(WiFi.SSID(i).c_str());
    Serial.printf(",\"rssi\":%d,\"ch\":%d}\n", (int)WiFi.RSSI(i), (int)WiFi.channel(i));
  }
  WiFi.scanDelete();
  bleScan->start(BLE_SCAN_SECONDS, false);
  bleScan->clearResults();
  Serial.printf("{\"type\":\"cycle\",\"n\":%lu}\n", (unsigned long)++cycle);
  if (cycle % HELLO_EVERY_CYCLES == 0) {
    Serial.println(HELLO);
  }
}
