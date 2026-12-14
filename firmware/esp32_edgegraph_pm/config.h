#pragma once

constexpr unsigned long SERIAL_BAUD = 115200;

// ADXL345 configuration
constexpr int I2C_SDA_PIN = 21;
constexpr int I2C_SCL_PIN = 22;
constexpr uint8_t ADXL345_I2C_ADDRESS = 0x53;

// Thermistor configuration
constexpr int THERMISTOR_PIN = 34;

constexpr float R_FIXED = 10000.0;
constexpr float R_NOMINAL = 10000.0;
constexpr float BETA = 3950.0;
constexpr float T_NOMINAL = 298.15;
constexpr float SUPPLY_VOLTAGE = 3.3;

// Sampling intervals
constexpr unsigned long VIBRATION_INTERVAL_MS = 20;
constexpr unsigned long TEMPERATURE_INTERVAL_MS = 1000;
constexpr unsigned long STATUS_INTERVAL_MS = 5000;

// Accelerometer configuration
constexpr range_t ADXL345_RANGE = ADXL345_RANGE_16_G;
constexpr dataRate_t ADXL345_DATA_RATE = ADXL345_DATARATE_200_HZ;