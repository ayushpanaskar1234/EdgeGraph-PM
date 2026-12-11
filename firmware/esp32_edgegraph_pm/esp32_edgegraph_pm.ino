#include <Arduino.h>
#include <Wire.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_ADXL345_U.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <math.h>

#include "config.h"

Adafruit_ADXL345_Unified accelerometer(12345);
OneWire oneWire(DS18B20_DATA_PIN);
DallasTemperature temperatureSensor(&oneWire);

bool accelerometerReady = false;
bool temperatureReady = false;
bool temperaturePending = false;
uint32_t nextVibrationMs = 0;
uint32_t nextTemperatureMs = 0;
uint32_t temperatureRequestMs = 0;
uint32_t nextStatusMs = 0;
uint32_t lastVibrationErrorMs = 0;
uint32_t lastTemperatureErrorMs = 0;
char bootId[9];

void emitError(const char *code, const char *message) {
  Serial.print("{\"version\":1,\"type\":\"error\",\"code\":\"");
  Serial.print(code);
  Serial.print("\",\"message\":\"");
  Serial.print(message);
  Serial.println("\"}");
}

void emitDeviceInfo() {
  Serial.print("{\"version\":1,\"type\":\"device_info\",\"machine_id\":\"M01\",\"boot_id\":\"");
  Serial.print(bootId);
  Serial.print("\",\"firmware_version\":\"0.1.0\",\"vibration_target_hz\":100,\"temperature_target_hz\":1,\"adxl345_ok\":");
  Serial.print(accelerometerReady ? "true" : "false");
  Serial.print(",\"ds18b20_ok\":");
  Serial.print(temperatureReady ? "true" : "false");
  Serial.println(",\"acceleration_unit\":\"g\",\"temperature_unit\":\"C\"}");
}

void emitVibration(uint32_t ts, float ax, float ay, float az) {
  Serial.print("{\"version\":1,\"type\":\"vibration\",\"machine_id\":\"M01\",\"ts_ms\":");
  Serial.print(ts);
  Serial.print(",\"ax_g\":"); Serial.print(ax, 6);
  Serial.print(",\"ay_g\":"); Serial.print(ay, 6);
  Serial.print(",\"az_g\":"); Serial.print(az, 6);
  Serial.println("}");
}

void emitTemperature(uint32_t ts, float celsius) {
  Serial.print("{\"version\":1,\"type\":\"temperature\",\"machine_id\":\"M01\",\"ts_ms\":");
  Serial.print(ts);
  Serial.print(",\"temp_c\":"); Serial.print(celsius, 3);
  Serial.println("}");
}

void setup() {
  Serial.begin(SERIAL_BAUD);
  Wire.begin(I2C_SDA_PIN, I2C_SCL_PIN);
  snprintf(bootId, sizeof(bootId), "%08lX", static_cast<unsigned long>(esp_random()));

  accelerometerReady = accelerometer.begin(ADXL345_I2C_ADDRESS);
  if (accelerometerReady) {
    accelerometer.setRange(ADXL345_RANGE);
    // 200 Hz sensor ODR is proposed to reduce repeated reads at a 100 Hz host loop.
    accelerometer.setDataRate(ADXL345_DATA_RATE);
  }

  temperatureSensor.begin();
  temperatureReady = temperatureSensor.getDeviceCount() > 0;
  if (temperatureReady) {
    temperatureSensor.setResolution(12);
    temperatureSensor.setWaitForConversion(false);
  }
  emitDeviceInfo();
  if (!accelerometerReady) emitError("ADXL345_INIT", "Accelerometer initialization failed");
  if (!temperatureReady) emitError("DS18B20_INIT", "Temperature probe initialization failed");
  const uint32_t now = millis();
  nextVibrationMs = now;
  nextTemperatureMs = now;
  nextStatusMs = now + STATUS_INTERVAL_MS;
}

void loop() {
  const uint32_t now = millis();
  if (static_cast<int32_t>(now - nextVibrationMs) >= 0) {
    nextVibrationMs += VIBRATION_INTERVAL_MS;
    if (static_cast<int32_t>(now - nextVibrationMs) >= 0) {
      nextVibrationMs = now + VIBRATION_INTERVAL_MS; // Skip missed samples; never invent timestamps.
    }
    if (accelerometerReady) {
      sensors_event_t event;
      const uint32_t sampleTimestamp = millis(); // Device time at the actual read request.
      if (accelerometer.getEvent(&event) &&
          isfinite(event.acceleration.x) && isfinite(event.acceleration.y) && isfinite(event.acceleration.z)) {
        emitVibration(sampleTimestamp,
          event.acceleration.x / SENSORS_GRAVITY_STANDARD,
          event.acceleration.y / SENSORS_GRAVITY_STANDARD,
          event.acceleration.z / SENSORS_GRAVITY_STANDARD);
      } else if (now - lastVibrationErrorMs >= STATUS_INTERVAL_MS) {
        emitError("ADXL345_READ", "Accelerometer read invalid");
        lastVibrationErrorMs = now;
      }
    }
  }

  if (temperatureReady) {
    if (temperaturePending && now - temperatureRequestMs >= DS18B20_CONVERSION_MS) {
      const uint32_t sampleTimestamp = millis();
      const float value = temperatureSensor.getTempCByIndex(0);
      if (isfinite(value) && value != DEVICE_DISCONNECTED_C && value != 85.0f) {
        emitTemperature(sampleTimestamp, value);
      } else if (now - lastTemperatureErrorMs >= STATUS_INTERVAL_MS) {
        emitError("DS18B20_READ", "Temperature conversion invalid");
        lastTemperatureErrorMs = now;
      }
      temperaturePending = false;
    }
    if (!temperaturePending && static_cast<int32_t>(now - nextTemperatureMs) >= 0) {
      temperatureSensor.requestTemperatures(); // Asynchronous: setWaitForConversion(false).
      temperatureRequestMs = millis();
      temperaturePending = true;
      nextTemperatureMs = now + TEMPERATURE_INTERVAL_MS;
    }
  }

  if (static_cast<int32_t>(now - nextStatusMs) >= 0) {
    emitDeviceInfo(); // Refresh boot and sensor identification after host reconnect.
    nextStatusMs = now + STATUS_INTERVAL_MS;
  }
  delay(1); // Yield; no 750 ms temperature block.
}
