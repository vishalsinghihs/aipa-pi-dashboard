# ESP32-S3 SenseFX MQTT Node (Session 06)

## 1. Install Mosquitto on the Raspberry Pi (MQTT Broker)

```bash
sudo apt update
sudo apt install -y mosquitto mosquitto-clients
```

To allow the ESP32-S3 on your lab Wi-Fi to connect to the Pi broker on port `1883`, create `/etc/mosquitto/conf.d/aipa.conf`:

```conf
listener 1883 0.0.0.0
allow_anonymous true
```

*(For shared/production networks, set `allow_anonymous false` and configure a password file with `mosquitto_passwd`.)*

Then restart Mosquitto:

```bash
sudo systemctl enable --now mosquitto
sudo systemctl restart mosquitto
```

## 2. Arduino IDE Setup for ESP32-S3

1. Install **ESP32 by Espressif Systems** via Boards Manager.
2. Install **PubSubClient by Nick O'Leary** via Library Manager.
3. Select **Tools → Board → ESP32S3 Dev Module**.
4. Set **Tools → USB CDC On Boot → Enabled** (for Serial Monitor output over native USB).
5. Open `esp32s3_sensefx_mqtt.ino` and update:
   - `WIFI_SSID` and `WIFI_PASSWORD`
   - `MQTT_BROKER` (your Raspberry Pi's IP address, e.g. from `hostname -I`)
   - `DEVICE_ID` (unique per board, e.g. `esp32s3_01`, `esp32s3_02`)
6. Flash to the ESP32-S3 and open Serial Monitor at `115200` baud.

## 3. MQTT Topics

| Purpose | Topic | Payload Example |
| :--- | :--- | :--- |
| Sensor Logs (ESP → Pi) | `aipa/session06/<DEVICE_ID>/logs` | `{"device_id":"esp32s3_01","seq":1,"timestamp":"2026-12-31T06:50:00Z","temperature_c":31.4,"humidity_pct":55.2,"voltage_v":3.30,"rssi_dbm":-58,"status":"OK"}` |
| Online/Offline LWT (ESP → Pi, retained) | `aipa/session06/<DEVICE_ID>/status` | `{"device_id":"esp32s3_01","state":"online","firmware":"1.0.0","ip":"192.168.1.42"}` |
| Remote Commands (Pi → ESP) | `aipa/session06/<DEVICE_ID>/cmd` | `{"cmd":"set_interval","interval_ms":2000}` |

Pressing the **BOOT** button (`GPIO 0`) on the ESP32-S3 sends a sample invalid-date or malformed-JSON message so you can verify Session 06's exception handling live.
