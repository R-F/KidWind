# Wireless Scope

Arduino firmware that serves a live voltage graph and captures 30 seconds of electrical energy on an existing Wi-Fi network.

## Hardware and setup

Use an Arduino UNO R4 WiFi, the Arduino UNO R4 Boards package, and WiFiS3. Connect the load voltage measurement to A0 with common ground and keep the input within the board's supported range. The sketch assumes a 14-bit ADC with a 5.0 V reference and uses the measured A0 voltage directly. Account for an external divider in the firmware calibration before interpreting load voltage or energy.

Copy [arduino_secrets.example.h](Wireless-Scope/arduino_secrets.example.h) to `arduino_secrets.h` next to the sketch. Fill in these definitions locally.

```cpp
#define SECRET_SSID "your-network"
#define SECRET_PASS "your-password"
```

The sketch defaults to static addressing at `192.168.1.161`. Edit the static network settings to fit the LAN, or set `USE_STATIC_IP` to `0` to use DHCP.

## Upload and capture

1. Open [Wireless-Scope.ino](Wireless-Scope/Wireless-Scope.ino) in Arduino IDE, select the board and USB port, and upload.
2. Open Serial Monitor at 115200 baud and visit the printed HTTP address from a browser on the same network.
3. Set the resistance to match the attached load. The default is 30 Ω. The accepted range is 0.1–100,000 Ω. Positive values outside that range are clamped. Start **Capture 30s** to integrate voltage² ÷ resistance. The sketch locks resistance for the capture, samples at a nominal 200 Hz, and supplies graph values at 20 Hz for the browser to poll.
4. Read the result in joules and select **Reset** before starting another capture.

Network delivery and browser polling affect the displayed trace. Energy depends on ADC calibration and the entered resistance. Record results before resetting or powering off the board.

Compile from the repository root with `arduino-cli compile --fqbn arduino:renesas_uno:unor4wifi apps/wireless-scope/Wireless-Scope` after installing the Arduino UNO R4 board core and creating the local header.

To upload with Arduino CLI, run `arduino-cli board list` to find the USB port, then run `arduino-cli upload --port YOUR_USB_PORT --fqbn arduino:renesas_uno:unor4wifi apps/wireless-scope/Wireless-Scope`.
