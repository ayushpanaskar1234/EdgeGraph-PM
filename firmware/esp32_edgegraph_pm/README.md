# ESP32 firmware source (TASK-010A)

The current source targets the user's ESP32 DevKit V1, ADXL345 and NTC thermistor. The user reported a successful earlier Arduino IDE build with ESP32 Dev Module selected in TASK-010B.1. In TASK-010B.7, the user reported the sensors sending JSON through Serial Monitor, and a read-only COM3 run identified firmware 0.2.0 and received both streams. The source-only ADC saturation guard added in TASK-010B.7 was not recompiled during that task; the latest source was successfully compiled in TASK-010B.8, but has not been uploaded. Reference-thermometer calibration and electrical review remain pending. No motor control exists.

### Manual compilation record (TASK-010B.1)

The user reported a successful Arduino IDE **Verify/Compile** of `esp32_edgegraph_pm.ino` with **ESP32 Dev Module** selected. Required firmware libraries compiled successfully. Reported compiler figures:

| Metric | Used | Maximum | Reported share |
|---|---:|---:|---:|
| Program storage | 329,277 bytes | 1,310,720 bytes | 25% |
| Global variables / dynamic memory | 24,808 bytes | 327,680 bytes | 7% |

Reported remaining dynamic memory: **302,872 bytes**. These are user-provided results from the earlier build, not a build independently rerun by this agent. The figures must not be presented as results for the modified TASK-010B.7 source.

Current source libraries: ESP32 Arduino Core, `Wire`, **Adafruit ADXL345 Unified** (`Adafruit_ADXL345_U.h`) and **Adafruit Unified Sensor** (`Adafruit_Sensor.h`). The old DS18B20 firmware used OneWire and DallasTemperature; those libraries are not used by the current NTC sketch.

User-reported/current configuration: **115200 baud**; ADXL345 SDA GPIO21, SCL GPIO22, I2C address `0x53`; NTC ADC GPIO34, `R_FIXED = 10000.0`, assumed `R_NOMINAL = 10000.0`, assumed `BETA = 3950.0`, `SUPPLY_VOLTAGE = 3.3`. Firmware intervals are 20 ms vibration, 1000 ms temperature and 5000 ms device status; `device_info` derives 50 Hz and 1 Hz target rates from those interval constants. The sketch uses actual `millis()` at each sensor read. Its thermistor conversion rejects near-zero and near-full-scale raw ADC values as well as near-rail converted voltages before emitting temperature. This new raw-ADC check is source-reviewed only and is not claimed to be running on the board. The thermistor's temperature accuracy is uncalibrated.

A representative 125-byte vibration line at the 50 Hz target needs about 62,500 bit/s with 8N1 framing before status and temperature lines, within 115200 baud nominal capacity. The TASK-010B.7 12-second COM3 run observed a 49.5 Hz effective source-time rate in one READY window. This does not establish sustained throughput or sensor calibration.

When a compatible Arduino CLI and dependencies are installed, a proposed compile command is:

```powershell
arduino-cli compile --fqbn esp32:esp32:esp32 .\firmware\esp32_edgegraph_pm
```

Check the actual board variant and available FQBN before compiling. Do **not** upload to an unidentified port. Hardware wiring and flashing are reserved for TASK-010B.

For a future IDE build of this changed source, select the confirmed **ESP32 Dev Module**, ensure **Adafruit ADXL345 Unified** and **Adafruit Unified Sensor** are installed, open `esp32_edgegraph_pm.ino`, and choose **Sketch → Verify/Compile**. Do not infer that the earlier compile result covers the added raw-ADC guard.

If Arduino CLI is installed later, run `arduino-cli core update-index --additional-urls https://espressif.github.io/arduino-esp32/package_esp32_index.json`, verify the board with `arduino-cli board listall esp32`, install the core with `arduino-cli core install esp32:esp32 --additional-urls https://espressif.github.io/arduino-esp32/package_esp32_index.json`, install the two current Adafruit libraries, then compile with the confirmed FQBN. These are instructions, not a new build result. Do not upload without separate authorization.

TASK-010B.8 source review added nonfinite/invalid divider and bounded temperature rejection and checks the result of the ADXL345 event read before transmission. The circuit equation assumes NTC from 3.3 V to GPIO34 and the **10 kΩ fixed resistor from GPIO34 to ground**; verify the actual wiring. The 10 kΩ nominal thermistor resistance and Beta 3950 remain assumptions, and no reference calibration exists. Arduino IDE 2.3.11 **Verify/Compile passed** for this latest source with **ESP32 Dev Module** selected: program storage **333,289 / 1,310,720 bytes** (25% reported), global memory **24,832 / 327,680 bytes** (7% reported), leaving **302,848 bytes** of dynamic memory. No upload was performed. The five-minute COM3 test used the already-running earlier 0.2.0 board firmware, so it cannot validate these new source guards.
