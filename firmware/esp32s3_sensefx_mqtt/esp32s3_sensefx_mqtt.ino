/*
 * AIPA Session 06 - SenseFX MQTT Telemetry & Log Node (ESP32-S3)
 * ==============================================================
 * Connects an ESP32-S3 to Wi-Fi and an MQTT broker (e.g. Mosquitto
 * running on the Raspberry Pi dashboard host), publishes structured
 * JSON sensor/log payloads, reports online/offline status via LWT,
 * and listens for remote commands from the Session 06 web dashboard.
 *
 * Libraries required (Arduino IDE Library Manager):
 *   - PubSubClient by Nick O'Leary (built-in WiFi.h and time.h come with ESP32 core)
 *
 * ESP32-S3 Board settings (Arduino IDE -> Tools):
 *   - Board: "ESP32S3 Dev Module"
 *   - USB CDC On Boot: "Enabled" (so Serial Monitor works over native USB)
 *
 * MQTT Topics:
 *   Publish logs   : aipa/session06/<DEVICE_ID>/logs
 *   Publish status : aipa/session06/<DEVICE_ID>/status   (retained LWT: online/offline)
 *   Subscribe cmd  : aipa/session06/<DEVICE_ID>/cmd
 *
 * Supported JSON commands sent to TOPIC_CMD:
 *   {"cmd":"ping"}
 *   {"cmd":"status"}
 *   {"cmd":"set_interval","interval_ms":2000}
 *   {"cmd":"fault_test"}      // sends a malformed payload to test the Session 06 cleaner
 *
 * Hardware button:
 *   Pressing BOOT (GPIO 0) on the ESP32-S3 DevKit sends a sample dirty/malformed
 *   log entry so you can test exception handling live from hardware.
 */

#include <WiFi.h>
#include <PubSubClient.h>
#include <time.h>

// ============================================================
// USER CONFIGURATION  (Update these for your lab network)
// ============================================================
const char* WIFI_SSID     = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

const char* MQTT_BROKER   = "192.168.1.50";   // Raspberry Pi / Mosquitto IP
const uint16_t MQTT_PORT  = 1883;
const char* MQTT_USERNAME = "";               // Leave empty if broker allows anonymous
const char* MQTT_PASSWORD = "";

const char* DEVICE_ID     = "esp32s3_01";
const char* FIRMWARE_VER  = "1.0.0";

// Optional LED indicator (set to -1 if your board has no simple status LED)
const int STATUS_LED_PIN  = -1;
const int FAULT_BTN_PIN   = 0;                // BOOT button on ESP32-S3 DevKit (active LOW)

// NTP servers for UTC ISO-8601 timestamps (falls back gracefully if offline)
const char* NTP_SERVER_1  = "pool.ntp.org";
const char* NTP_SERVER_2  = "time.nist.gov";

// ============================================================
// RUNTIME STATE
// ============================================================
WiFiClient wifiClient;
PubSubClient mqttClient(wifiClient);

char topicLogs[96];
char topicStatus[96];
char topicCmd[96];

uint32_t publishIntervalMs = 3000;
uint32_t lastPublishMs     = 0;
uint32_t lastReconnectMs   = 0;
uint32_t lastWifiCheckMs   = 0;
uint32_t lastButtonMs      = 0;
uint32_t seqCounter        = 0;

// ============================================================
// HELPERS
// ============================================================
void setLed(bool on) {
  if (STATUS_LED_PIN >= 0) {
    digitalWrite(STATUS_LED_PIN, on ? HIGH : LOW);
  }
}

bool getIsoTimestamp(char* out, size_t len) {
  struct tm timeinfo;
  if (getLocalTime(&timeinfo, 10) && timeinfo.tm_year > (2020 - 1900)) {
    strftime(out, len, "%Y-%m-%dT%H:%M:%SZ", &timeinfo);
    return true;
  }
  out[0] = '\0';
  return false;
}

void ensureWifi() {
  if (WiFi.status() == WL_CONNECTED) {
    return;
  }
  uint32_t now = millis();
  if (now - lastWifiCheckMs < 5000) {
    return;
  }
  lastWifiCheckMs = now;
  Serial.printf("[WiFi] Connecting to %s...\n", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
}

void publishStatus(const char* state) {
  char payload[192];
  IPAddress ip = WiFi.localIP();
  snprintf(
    payload,
    sizeof(payload),
    "{\"device_id\":\"%s\",\"state\":\"%s\",\"firmware\":\"%s\",\"ip\":\"%s\"}",
    DEVICE_ID,
    state,
    FIRMWARE_VER,
    ip.toString().c_str()
  );
  mqttClient.publish(topicStatus, payload, true);  // retained
}

/*
 * Sensor reading hook.
 * Replace the simulated humidity/voltage lines below with your real SenseFX
 * sensor driver (for example DHT22, BME280, or an ADC voltage divider).
 */
void readSenseFxData(float& temperatureC, float& humidityPct, float& voltageV) {
  // ESP32-S3 built-in chip temperature (real reading, usually ~30-55 C on board)
  // For ambient room temperature, swap this line with your BME280 / DHT22 reading.
  float chipTemp = temperatureRead();
  if (isnan(chipTemp) || chipTemp < -20.0f || chipTemp > 100.0f) {
    chipTemp = 26.5f;
  }

  // Simulated SenseFX environment & rail voltage values until external sensors are wired
  float wave = sinf((float)seqCounter * 0.35f);
  temperatureC = chipTemp;
  humidityPct  = 54.0f + wave * 4.5f;
  voltageV     = 3.30f + (wave * 0.03f);
}

void publishLogReading(const char* statusLabel = "OK") {
  if (!mqttClient.connected()) {
    return;
  }

  float temperatureC = 0.0f;
  float humidityPct  = 0.0f;
  float voltageV     = 0.0f;
  readSenseFxData(temperatureC, humidityPct, voltageV);

  char isoTs[32];
  bool hasTime = getIsoTimestamp(isoTs, sizeof(isoTs));
  char tsField[48];
  if (hasTime) {
    snprintf(tsField, sizeof(tsField), "\"timestamp\":\"%s\",", isoTs);
  } else {
    // Omitting timestamp lets the Session 06 cleaner apply and flag server UTC time.
    tsField[0] = '\0';
  }

  seqCounter++;
  char payload[384];
  int len = snprintf(
    payload,
    sizeof(payload),
    "{\"device_id\":\"%s\",\"seq\":%lu,%s"
    "\"temperature_c\":%.2f,\"humidity_pct\":%.1f,"
    "\"voltage_v\":%.2f,\"rssi_dbm\":%d,"
    "\"uptime_s\":%lu,\"free_heap\":%lu,"
    "\"status\":\"%s\",\"firmware\":\"%s\",\"ip\":\"%s\"}",
    DEVICE_ID,
    (unsigned long)seqCounter,
    tsField,
    temperatureC,
    humidityPct,
    voltageV,
    WiFi.RSSI(),
    (unsigned long)(millis() / 1000UL),
    (unsigned long)ESP.getFreeHeap(),
    statusLabel,
    FIRMWARE_VER,
    WiFi.localIP().toString().c_str()
  );

  if (len <= 0 || len >= (int)sizeof(payload)) {
    Serial.println("[MQTT] Payload truncated, skipped.");
    return;
  }

  bool ok = mqttClient.publish(topicLogs, payload, false);
  Serial.printf("[MQTT] %s -> %s (%s)\n", topicLogs, payload, ok ? "sent" : "failed");
}

void publishFaultTest() {
  if (!mqttClient.connected()) {
    return;
  }
  // Intentionally alternate between a messy date format and malformed JSON
  if ((seqCounter % 2) == 0) {
    char dirtyPayload[192];
    snprintf(
      dirtyPayload,
      sizeof(dirtyPayload),
      "{\"device_id\":\"%s\",\"seq\":%lu,\"date\":\"31/02/2026 09:15:00\",\"temperature_c\":28.4,\"status\":\"WARN\"}",
      DEVICE_ID,
      (unsigned long)(++seqCounter)
    );
    mqttClient.publish(topicLogs, dirtyPayload, false);
    Serial.printf("[MQTT] Fault test (invalid date): %s\n", dirtyPayload);
  } else {
    const char* badJson = "{\"device_id\":\"esp32s3_01\",\"temperature_c\":29.1, BROKEN";
    mqttClient.publish(topicLogs, badJson, false);
    Serial.printf("[MQTT] Fault test (malformed JSON): %s\n", badJson);
  }
}

// Lightweight integer extraction for {"interval_ms": 2000} without extra libraries
long extractIntervalMs(const String& msg) {
  int keyIdx = msg.indexOf("\"interval_ms\"");
  if (keyIdx < 0) return -1;
  int colonIdx = msg.indexOf(':', keyIdx);
  if (colonIdx < 0) return -1;
  int start = colonIdx + 1;
  while (start < (int)msg.length() && (msg[start] == ' ' || msg[start] == '\t')) {
    start++;
  }
  int end = start;
  while (end < (int)msg.length() && isDigit(msg[end])) {
    end++;
  }
  if (end == start) return -1;
  return msg.substring(start, end).toInt();
}

void onMqttMessage(char* topic, byte* payload, unsigned int length) {
  String msg;
  msg.reserve(length + 1);
  for (unsigned int i = 0; i < length; i++) {
    msg += (char)payload[i];
  }
  Serial.printf("[MQTT] Command on %s: %s\n", topic, msg.c_str());

  if (msg.indexOf("\"ping\"") >= 0) {
    publishLogReading("INFO");
  } else if (msg.indexOf("\"status\"") >= 0) {
    publishStatus("online");
    publishLogReading("OK");
  } else if (msg.indexOf("\"fault_test\"") >= 0) {
    publishFaultTest();
  } else if (msg.indexOf("\"set_interval\"") >= 0) {
    long newInterval = extractIntervalMs(msg);
    if (newInterval >= 500 && newInterval <= 60000) {
      publishIntervalMs = (uint32_t)newInterval;
      Serial.printf("[MQTT] Updated publish interval to %lu ms\n", (unsigned long)publishIntervalMs);
      publishLogReading("INFO");
    } else {
      Serial.println("[MQTT] Rejected interval_ms (allowed: 500..60000)");
    }
  }
}

void ensureMqtt() {
  if (WiFi.status() != WL_CONNECTED || mqttClient.connected()) {
    return;
  }

  uint32_t now = millis();
  if (now - lastReconnectMs < 4000) {
    return;
  }
  lastReconnectMs = now;

  char willPayload[128];
  snprintf(
    willPayload,
    sizeof(willPayload),
    "{\"device_id\":\"%s\",\"state\":\"offline\",\"firmware\":\"%s\"}",
    DEVICE_ID,
    FIRMWARE_VER
  );

  char clientId[64];
  snprintf(clientId, sizeof(clientId), "%s-%04lX", DEVICE_ID, (unsigned long)(esp_random() & 0xFFFF));

  Serial.printf("[MQTT] Connecting to %s:%u as %s...\n", MQTT_BROKER, MQTT_PORT, clientId);

  bool connected = false;
  if (strlen(MQTT_USERNAME) > 0) {
    connected = mqttClient.connect(
      clientId,
      MQTT_USERNAME,
      MQTT_PASSWORD,
      topicStatus,
      0,
      true,
      willPayload
    );
  } else {
    connected = mqttClient.connect(
      clientId,
      topicStatus,
      0,
      true,
      willPayload
    );
  }

  if (connected) {
    setLed(true);
    Serial.println("[MQTT] Connected.");
    publishStatus("online");
    mqttClient.subscribe(topicCmd);
    Serial.printf("[MQTT] Subscribed to %s\n", topicCmd);
    publishLogReading("INFO");
  } else {
    setLed(false);
    Serial.printf("[MQTT] Failed, rc=%d. Retrying in 4s.\n", mqttClient.state());
  }
}

// ============================================================
// SETUP & LOOP
// ============================================================
void setup() {
  Serial.begin(115200);
  delay(500);

  if (STATUS_LED_PIN >= 0) {
    pinMode(STATUS_LED_PIN, OUTPUT);
    setLed(false);
  }
  pinMode(FAULT_BTN_PIN, INPUT_PULLUP);

  snprintf(topicLogs,   sizeof(topicLogs),   "aipa/session06/%s/logs",   DEVICE_ID);
  snprintf(topicStatus, sizeof(topicStatus), "aipa/session06/%s/status", DEVICE_ID);
  snprintf(topicCmd,    sizeof(topicCmd),    "aipa/session06/%s/cmd",    DEVICE_ID);

  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  configTime(0, 0, NTP_SERVER_1, NTP_SERVER_2);

  mqttClient.setServer(MQTT_BROKER, MQTT_PORT);
  mqttClient.setBufferSize(512);  // Ensure JSON payloads fit comfortably
  mqttClient.setCallback(onMqttMessage);

  Serial.println("\n=== AIPA Session 06 | ESP32-S3 SenseFX MQTT Node ===");
  Serial.printf("Device ID   : %s\n", DEVICE_ID);
  Serial.printf("Logs topic  : %s\n", topicLogs);
  Serial.printf("Status topic: %s\n", topicStatus);
  Serial.printf("Cmd topic   : %s\n", topicCmd);
}

void loop() {
  ensureWifi();

  if (WiFi.status() == WL_CONNECTED) {
    ensureMqtt();
    mqttClient.loop();
  }

  // BOOT button (GPIO 0) injects a test invalid/malformed log entry
  if (digitalRead(FAULT_BTN_PIN) == LOW && (millis() - lastButtonMs) > 1000) {
    lastButtonMs = millis();
    publishFaultTest();
  }

  // Periodic telemetry publishing
  uint32_t now = millis();
  if (mqttClient.connected() && (now - lastPublishMs) >= publishIntervalMs) {
    lastPublishMs = now;
    publishLogReading("OK");
  }
}
