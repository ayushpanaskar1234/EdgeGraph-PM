#include <Arduino.h>
#include <Wire.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_ADXL345_U.h>
#include <math.h>

#include "config.h"

Adafruit_ADXL345_Unified accelerometer(12345);

bool accelerometerReady = false;

unsigned long lastVibration = 0;
unsigned long lastTemperature = 0;
unsigned long lastStatus = 0;

char bootId[9];

// Read thermistor temperature
float readTemperature() {

    float voltage = 0;

    for (int i = 0; i < 8; i++) {
        // Reject each near-rail raw conversion before averaging can hide it.
        int rawAdc = analogRead(THERMISTOR_PIN);
        if (rawAdc <= 8 || rawAdc >= 4087) {
            return NAN;
        }
        voltage += analogReadMilliVolts(THERMISTOR_PIN);
    }

    voltage = voltage / 8000.0;

    // Reject invalid or saturated readings
    if (!isfinite(voltage) || voltage <= 0.02 ||
        voltage >= 3.05 || voltage >= SUPPLY_VOLTAGE) {
        return NAN;
    }

    float resistance =
        R_FIXED * voltage / (SUPPLY_VOLTAGE - voltage);
    if (!isfinite(resistance) || resistance <= 0) {
        return NAN;
    }

    float temperature =
        1.0 / (
            (1.0 / T_NOMINAL) +
            log(resistance / R_NOMINAL) / BETA
        );

    temperature = temperature - 273.15;

    // The backend accepts this bounded physical range; calibration is separate.
    return isfinite(temperature) && temperature >= -55.0 && temperature <= 125.0
        ? temperature : NAN;
}

// Send vibration data
void sendVibration() {

    if (!accelerometerReady) {
        return;
    }

    sensors_event_t event;

    if (!accelerometer.getEvent(&event)) {
        return;
    }

    float x = event.acceleration.x / 9.80665;
    float y = event.acceleration.y / 9.80665;
    float z = event.acceleration.z / 9.80665;

    if (!isfinite(x) || !isfinite(y) || !isfinite(z)) {
        return;
    }

    Serial.printf(
        "{\"version\":1,"
        "\"type\":\"vibration\","
        "\"machine_id\":\"M01\","
        "\"ts_ms\":%lu,"
        "\"ax_g\":%.6f,"
        "\"ay_g\":%.6f,"
        "\"az_g\":%.6f}\n",
        millis(), x, y, z
    );
}

// Send temperature data
void sendTemperature() {

    float temperature = readTemperature();

    if (!isfinite(temperature)) {

        Serial.println(
            "{\"version\":1,"
            "\"type\":\"error\","
            "\"code\":\"THERMISTOR_READ\","
            "\"message\":\"Invalid thermistor reading\"}"
        );

        return;
    }

    Serial.printf(
        "{\"version\":1,"
        "\"type\":\"temperature\","
        "\"machine_id\":\"M01\","
        "\"ts_ms\":%lu,"
        "\"temp_c\":%.2f}\n",
        millis(), temperature
    );
}

// Send device information
void sendDeviceInfo() {

    float temperature = readTemperature();

    Serial.printf(
        "{\"version\":1,"
        "\"type\":\"device_info\","
        "\"machine_id\":\"M01\","
        "\"boot_id\":\"%s\","
        "\"firmware_version\":\"0.2.0\","
        "\"vibration_target_hz\":%lu,"
        "\"temperature_target_hz\":%lu,"
        "\"adxl345_ok\":%s,"
        "\"thermistor_ok\":%s,"
        "\"temperature_sensor\":\"NTC_THERMISTOR\","
        "\"acceleration_unit\":\"g\","
        "\"temperature_unit\":\"C\"}\n",

        bootId,
        1000UL / VIBRATION_INTERVAL_MS,
        1000UL / TEMPERATURE_INTERVAL_MS,
        accelerometerReady ? "true" : "false",
        isfinite(temperature) ? "true" : "false"
    );
}

void setup() {

    Serial.begin(SERIAL_BAUD);

    snprintf(
        bootId,
        sizeof(bootId),
        "%08lX",
        (unsigned long)esp_random()
    );

    Wire.begin(I2C_SDA_PIN, I2C_SCL_PIN);

    // Initialize ADXL345
    accelerometerReady =
        accelerometer.begin(ADXL345_I2C_ADDRESS);

    if (accelerometerReady) {

        accelerometer.setRange(ADXL345_RANGE);

        accelerometer.setDataRate(ADXL345_DATA_RATE);
    }

    // Initialize thermistor ADC
    pinMode(THERMISTOR_PIN, INPUT);

    analogReadResolution(12);

    analogSetPinAttenuation(
        THERMISTOR_PIN,
        ADC_11db
    );

    delay(500);

    sendDeviceInfo();
}

void loop() {

    unsigned long currentTime = millis();

    // Vibration sampling
    if (currentTime - lastVibration >=
        VIBRATION_INTERVAL_MS) {

        lastVibration = currentTime;

        sendVibration();
    }

    // Temperature sampling
    if (currentTime - lastTemperature >=
        TEMPERATURE_INTERVAL_MS) {

        lastTemperature = currentTime;

        sendTemperature();
    }

    // Periodic device information
    if (currentTime - lastStatus >=
        STATUS_INTERVAL_MS) {

        lastStatus = currentTime;

        sendDeviceInfo();
    }
}
