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
 *   {"format":"hackrf-spectra-scanner","version":1,"materiel":"M5StickC Plus"}   (au démarrage)
 *   {"type":"wifi","mac":"24:0A:C4:12:34:56","ssid":"cam-4821","rssi":-41,"ch":6}
 *   {"type":"ble","mac":"C4:12:34:56:78:9A","addr":"random","name":"Tile","rssi":-62,"mfg":76}
 *   {"type":"cycle","n":12}                                                        (fin de cycle)
 * L'heure est ajoutée par le PC à la réception.
 *
 * Compilation : Arduino IDE 2, carte « M5StickCPlus » du paquet « esp32 by Espressif Systems »
 * version 3.3.x (pas 4.x, dont l'API BLE est différente). Aucune bibliothèque à ajouter.
 * L'écran reste éteint ; la LED rouge clignote à chaque cycle de scan.
 *
 * Licence : GPL-3.0-or-later (comme hackrf-spectra).
 */

#include <Arduino.h>
#include <WiFi.h>
#include <BLEDevice.h>
#include <BLEScan.h>
#include <BLEAdvertisedDevice.h>

static const int LED_PIN = 10;              // LED rouge du M5StickC Plus (active à l'état bas)
static const uint32_t WIFI_MS_PER_CHANNEL = 250;
static const uint32_t BLE_SCAN_SECONDS = 4;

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
    Serial.println("}");
  }
};

static BLEScan *bleScan = nullptr;
static PassiveCallbacks callbacks;
static uint32_t cycle = 0;

void setup() {
  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, HIGH);
  Serial.begin(115200);
  delay(200);
  WiFi.mode(WIFI_STA);   // mode station, jamais connecté : aucune trame émise par le scan passif
  WiFi.disconnect();
  BLEDevice::init("");
  bleScan = BLEDevice::getScan();
  bleScan->setActiveScan(false);  // PASSIF
  bleScan->setAdvertisedDeviceCallbacks(&callbacks, false);
  bleScan->setInterval(100);
  bleScan->setWindow(99);
  Serial.println("{\"format\":\"hackrf-spectra-scanner\",\"version\":1,\"materiel\":\"M5StickC Plus\"}");
}

void loop() {
  digitalWrite(LED_PIN, LOW);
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
  digitalWrite(LED_PIN, HIGH);
  bleScan->start(BLE_SCAN_SECONDS, false);
  bleScan->clearResults();
  Serial.printf("{\"type\":\"cycle\",\"n\":%lu}\n", (unsigned long)++cycle);
}
