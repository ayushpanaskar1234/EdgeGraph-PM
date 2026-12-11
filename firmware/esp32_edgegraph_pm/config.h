#pragma once

// PROPOSED values only. Verify the exact board, breakout, probe and wiring in TASK-010B.
constexpr unsigned long SERIAL_BAUD = 230400;
constexpr int I2C_SDA_PIN = 21;
constexpr int I2C_SCL_PIN = 22;
constexpr uint8_t ADXL345_I2C_ADDRESS = 0x53;
constexpr int DS18B20_DATA_PIN = 4;
constexpr unsigned long VIBRATION_INTERVAL_MS = 10;  // target 100 Hz, not a guarantee
constexpr unsigned long TEMPERATURE_INTERVAL_MS = 1000; // target 1 Hz
constexpr unsigned long DS18B20_CONVERSION_MS = 750; // 12-bit maximum conversion time
constexpr unsigned long STATUS_INTERVAL_MS = 5000;
constexpr range_t ADXL345_RANGE = ADXL345_RANGE_16_G;
constexpr dataRate_t ADXL345_DATA_RATE = ADXL345_DATARATE_200_HZ;
