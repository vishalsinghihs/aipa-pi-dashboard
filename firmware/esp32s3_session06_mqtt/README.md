# Session 06 ESP32-S3 MQTT transport

The Session 6 Flask page subscribes to MQTT. The ESP32-S3 publishes actual
SenseFX readings to `aipa/session06/<device-id>/logs`. The supplied sketch is a
transport starter. Until the approved SenseFX sensor code is added, it sends
actual ESP32 device-health values (Wi-Fi RSSI, uptime and free heap) to verify
the MQTT connection. Those values are not ambient sensor readings.

## Configure the connection

1. Run an MQTT broker reachable by both the Raspberry Pi and the ESP32-S3.
   On the Pi, Mosquitto can provide the broker. Require a username/password and
   restrict port 1883 to the lab network. The dashboard uses `127.0.0.1` when
   the broker runs on the same Pi, while the board uses the Pi's LAN IP.
2. In the sketch, set the lab Wi-Fi name and password, the Raspberry Pi's LAN
   address, broker port, device ID, and any broker credentials.
3. Add the actual SenseFX sensor reads inside `readAndPublishSenseFX()`. For
   each real measurement, call `publishReading("sensor_name", measured_value)`.
4. In the Session 6 page, enter the same broker host and port. Subscribe to
   `aipa/session06/+/logs` and select **JSON: timestamp and sensor fields**.
5. Compile and flash for the approved ESP32-S3 board. USB serial output is used
   only for connection diagnostics in this sketch.

The JSON message is shaped as

```json
{"device_id":"esp32s3_sensefx_01","readings":{"sensor_name":12.34}}
```

The value above illustrates the message structure only. Use real readings from
the installed sensor driver. The recorder also accepts flat numeric sensor
fields from an existing ESP32-S3 payload, such as `temperature_c` and
`humidity_pct`, while excluding packet metadata such as device ID and status.
Select ISO format when a device timestamp ends in `Z`. The Pi supplies its
receive time when the payload does not include a timestamp. Confirm the actual sensor model, wiring, broker
address and authentication with the hardware team. Keep broker credentials out
of Git and restrict broker access to the lab network.

The recorder subscribes to messages and does not send commands to the board.
