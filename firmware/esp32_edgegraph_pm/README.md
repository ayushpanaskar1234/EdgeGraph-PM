# ESP32 firmware source (TASK-010A)

This sketch is prepared for an ESP32-WROOM-32 family DevKit, ADXL345 and DS18B20. **It has not been compiled, flashed, wired or verified on physical sensors.** Review `config.h` against the exact board and breakout documentation before TASK-010B. No motor control exists.

Libraries: ESP32 Arduino Core; `Wire`; **Adafruit ADXL345 Unified** (`Adafruit_ADXL345_U.h`), **Adafruit Unified Sensor** (`Adafruit_Sensor.h`), **OneWire**, and **DallasTemperature**. The Adafruit library exposes `begin(address)`, `setRange`, `setDataRate` and `getEvent`; DallasTemperature supports nonblocking conversion with `setWaitForConversion(false)`.

Proposed configuration: baud **230400**; SDA GPIO21, SCL GPIO22; ADXL345 I2C address `0x53`, ±16 g, 200 Hz sensor output rate; DS18B20 data GPIO4, 12-bit conversion; transmission targets 100 Hz vibration and 1 Hz temperature. These pins, voltage choices, pull-up placement and breakout capabilities are **not verified wiring instructions**. Source timestamps use the actual ESP32 `millis()` value at the sensor read, including its 32-bit wrap; no ideal sample grid is invented. Adafruit Unified Sensor acceleration in m/s² is divided by `SENSORS_GRAVITY_STANDARD` for g. Invalid reads are omitted and an error line is emitted at a limited rate. Temperature conversion is requested asynchronously and read only after 750 ms.

A representative worst-length vibration line (10-digit `ts_ms`, six decimal places, signed two-digit axes) is 125 bytes including LF. At 100 lines/s, 8N1 framing requires about 125,000 bit/s before device-info and temperature lines, so 115200 baud is marginal. The proposed 230400 baud provides margin, but actual throughput, read cadence, and loss must be measured on the physical board. I2C `getEvent` is an on-demand read; a 200 Hz sensor output setting alone does not prove every 100 Hz transmitted line is a unique sample.

When a compatible Arduino CLI and dependencies are installed, a proposed compile command is:

```powershell
arduino-cli compile --fqbn esp32:esp32:esp32 .\firmware\esp32_edgegraph_pm
```

Check the actual board variant and available FQBN before compiling. Do **not** upload to an unidentified port. Hardware wiring and flashing are reserved for TASK-010B.

For the installed Arduino IDE, use **File → Preferences → Additional Boards Manager URLs** and add Espressif's stable index `https://espressif.github.io/arduino-esp32/package_esp32_index.json`. Install **esp32 by Espressif Systems** in Boards Manager. Use Library Manager to install **Adafruit ADXL345 Unified**, **Adafruit Unified Sensor**, **OneWire**, and **DallasTemperature**. Select the board matching the *actual* ESP32 (for a confirmed generic WROOM-32 DevKit, usually **ESP32 Dev Module**), open `esp32_edgegraph_pm.ino`, and choose **Sketch → Verify/Compile**. The IDE is visible in the app inventory, but its required board core and libraries were not found at common local locations, so this has not been executed.

If Arduino CLI is installed later, run `arduino-cli core update-index --additional-urls https://espressif.github.io/arduino-esp32/package_esp32_index.json`, verify the available board with `arduino-cli board listall esp32`, then install the core with `arduino-cli core install esp32:esp32 --additional-urls https://espressif.github.io/arduino-esp32/package_esp32_index.json`. Install the four named libraries with `arduino-cli lib install "Adafruit ADXL345" "Adafruit Unified Sensor" "OneWire" "DallasTemperature"` after confirming their Library Manager names, then run the proposed compile command above with the confirmed FQBN. These are instructions, not installation or compilation results.
