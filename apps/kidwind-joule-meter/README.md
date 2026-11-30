# KidWind Joule Meter

Arduino firmware that serves a voltage display and measures the electrical energy delivered to a resistive load over 30 seconds.

## Hardware and setup

Use an Arduino UNO R4 WiFi, the Arduino UNO R4 Boards package in Arduino IDE, and its WiFiS3 library. Connect the load voltage measurement to A0 with common ground. Keep A0 within the board's input range and use an appropriate divider when needed. The sketch defaults to a 30 Ω load, 14-bit ADC, 5.0 V reference, and a voltage scale factor of 1.0. Set `LOAD_RESISTANCE_OHMS`, `ADC_REF_VOLTAGE`, and `VOLTAGE_SCALE` in the sketch to match the hardware.

## Upload and measure

1. Open [KidWind-Joule-Meter.ino](KidWind-Joule-Meter/KidWind-Joule-Meter.ino), select **Arduino UNO R4 WiFi** and the USB port, and upload.
2. Open Serial Monitor at 115200 baud. Join the board's open `KidWind_JouleMeter` Wi-Fi network and open the HTTP address printed by the board (configured as `http://192.168.1.10/` in the sketch).
3. Start a run in the browser. The sketch updates live voltage, samples during the run at a nominal 20 Hz, and accumulates voltage² ÷ resistance over elapsed time. Read the joules at the end of the run and use **Reset** to clear the reading.

Use the open network with nearby participants you trust. Measurement accuracy depends on the voltage reference, divider calibration, and actual resistance. The sketch keeps the run in memory, so record the final reading before reset or power-off.

Compile from the repository root with `arduino-cli compile --fqbn arduino:renesas_uno:unor4wifi apps/kidwind-joule-meter/KidWind-Joule-Meter` after installing the Arduino UNO R4 board core.

To upload with Arduino CLI, run `arduino-cli board list` to find the USB port, then run `arduino-cli upload --port YOUR_USB_PORT --fqbn arduino:renesas_uno:unor4wifi apps/kidwind-joule-meter/KidWind-Joule-Meter`.
