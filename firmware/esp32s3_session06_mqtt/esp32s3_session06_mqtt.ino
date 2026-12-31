/*
 * AIPA Session 06 MQTT transport for ESP32-S3.
 *
 * This sketch contains the Wi-Fi and MQTT transport only. Add the real
 * SenseFX sensor reads in readAndPublishSenseFX(). It intentionally sends no
 * example or simulated sensor values.
 */

#include <WiFi.h>
#include <PubSubClient.h>
#include <math.h>

const char* WIFI_SSID = "SET_LAB_WIFI_NAME";
const char* WIFI_PASSWORD = "SET_LAB_WIFI_PASSWORD";

// Use the Raspberry Pi's LAN address here, not 127.0.0.1.
const char* MQTT_HOST = "192.168.0.132"; // Raspberry Pi address shared for the current lab connection.
const uint16_t MQTT_PORT = 1883;
const char* MQTT_USERNAME = "";
const char* MQTT_PASSWORD = "";
const char* DEVICE_ID = "esp32s3_sensefx_01";

const uint32_t SENSOR_INTERVAL_MS = 2000;
const uint32_t RECONNECT_INTERVAL_MS = 5000;

WiFiClient networkClient;
PubSubClient mqtt(networkClient);
char logTopic[96];
uint32_t lastSensorRead = 0;
uint32_t lastWifiAttempt = 0;
uint32_t lastMqttAttempt = 0;

bool publishReading(const char* sensorName, float value) {
  if (!mqtt.connected() || sensorName == nullptr || !isfinite(value)) {
    return false;
  }
  for (const char* p = sensorName; *p != '\0'; ++p) {
    const bool safe = (*p >= 'a' && *p <= 'z') || (*p >= 'A' && *p <= 'Z') ||
                      (*p >= '0' && *p <= '9') || *p == '_';
    if (!safe) {
      return false;
    }
  }

  // Keep sensorName to letters, numbers and underscores so it is safe as a
  // JSON object key. The Pi applies its receive time when timestamp is absent.
  char payload[256];
  const int length = snprintf(
    payload,
    sizeof(payload),
    "{\"device_id\":\"%s\",\"readings\":{\"%s\":%.6f}}",
    DEVICE_ID,
    sensorName,
    static_cast<double>(value)
  );
  if (length <= 0 || length >= static_cast<int>(sizeof(payload))) {
    return false;
  }

  return mqtt.publish(logTopic, payload, false);
}

void readAndPublishSenseFX() {
  /*
   * These are real ESP32-S3 connection-health readings so MQTT can be tested
   * before adding the external SenseFX sensor driver. They are not ambient
   * sensor measurements. Add each actual sensor result with publishReading().
   */
  publishReading("wifi_rssi_dbm", static_cast<float>(WiFi.RSSI()));
  publishReading("uptime_s", static_cast<float>(millis()) / 1000.0f);
  publishReading("free_heap_bytes", static_cast<float>(ESP.getFreeHeap()));
}

void maintainWiFi() {
  if (WiFi.status() == WL_CONNECTED) {
    return;
  }
  const uint32_t now = millis();
  if (now - lastWifiAttempt < RECONNECT_INTERVAL_MS) {
    return;
  }
  lastWifiAttempt = now;
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.println("Connecting to lab Wi-Fi...");
}

void maintainMqtt() {
  if (WiFi.status() != WL_CONNECTED || mqtt.connected()) {
    return;
  }
  const uint32_t now = millis();
  if (now - lastMqttAttempt < RECONNECT_INTERVAL_MS) {
    return;
  }
  lastMqttAttempt = now;

  String mac = WiFi.macAddress();
  mac.replace(":", "");
  const String clientId = String(DEVICE_ID) + "-" + mac;
  bool connected = false;
  if (MQTT_USERNAME[0] != '\0') {
    connected = mqtt.connect(clientId.c_str(), MQTT_USERNAME, MQTT_PASSWORD);
  } else {
    connected = mqtt.connect(clientId.c_str());
  }
  Serial.println(connected ? "Connected to MQTT broker." : "MQTT connection failed.");
}

void setup() {
  Serial.begin(115200); // USB serial is for diagnostics only.
  WiFi.mode(WIFI_STA);
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setBufferSize(512);
  snprintf(logTopic, sizeof(logTopic), "aipa/session06/%s/logs", DEVICE_ID);
  Serial.printf("Session 06 publishes actual readings to %s\n", logTopic);
}

void loop() {
  maintainWiFi();
  maintainMqtt();
  if (mqtt.connected()) {
    mqtt.loop();
    const uint32_t now = millis();
    if (now - lastSensorRead >= SENSOR_INTERVAL_MS) {
      lastSensorRead = now;
      readAndPublishSenseFX();
    }
  }
  delay(5);
}
