#include <Arduino.h>
#include <WiFi.h>
#include <Preferences.h>
#include <esp_system.h>

// Simulation only. No GPIO, PWM or actuator protocol.
constexpr uint32_t timeoutMs = 200;
WiFiServer server(8766);
WiFiClient peer;
uint8_t frame[12];
size_t used;
uint32_t expected, lastFrame;
String password;
bool listening = false;

bool reply() {
  uint32_t seq;
  uint16_t left, right;
  memcpy(&seq, frame + 4, 4);
  memcpy(&left, frame + 8, 2);
  memcpy(&right, frame + 10, 2);
  left = ntohs(left);
  right = ntohs(right);
  const bool off = left == 0 && right == 0;
  if (memcmp(frame, "SIM?", 4) || ntohl(seq) != expected ||
      (!expected && !off) ||
      (!off && (left < 500 || left > 2500 || right < 500 || right > 2500)))
    return false;
  frame[3] = '!';
  return peer.write(frame, sizeof(frame)) == sizeof(frame);
}

void setup() {
  Serial.begin(115200);
  Preferences prefs;
  if (!WiFi.mode(WIFI_AP) || !prefs.begin("openh", false)) return;
  password = prefs.getString("wifi", "");
  if (!password.length()) {
    for (int i = 0; i < 16; ++i)
      password += "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"[esp_random() & 31];
    if (!prefs.putString("wifi", password)) return;
  }
  prefs.end();
  IPAddress ip(192, 168, 4, 1);
  if (password.length() != 16 ||
      !WiFi.softAPConfig(ip, ip, IPAddress(255, 255, 255, 0)) ||
      !WiFi.softAP("OpenH", password.c_str(), 1, false, 1)) return;
  server.begin();
  listening = true;
  Serial.println("SIM ONLY OpenH 192.168.4.1:8766. Type p for AP password.");
}

void loop() {
  delay(1);
  if (!listening) return;
  if (Serial.available() && Serial.read() == 'p') Serial.println(password);
  WiFiClient incoming = server.available();
  if (incoming) {
    if (peer.connected()) {
      incoming.stop();
    } else {
      peer = incoming;
      peer.setNoDelay(true);
      used = expected = 0;
      lastFrame = millis();
    }
  }
  if (!peer.connected()) return;
  if (millis() - lastFrame >= timeoutMs) {
    peer.stop();
    return;
  }
  if (!peer.available()) return;
  int count = peer.read(frame + used, sizeof(frame) - used);
  if (count <= 0) return;
  used += count;
  if (used != sizeof(frame)) return;
  if (millis() - lastFrame >= timeoutMs || !reply() || ++expected == 0) {
    peer.stop();
    return;
  }
  lastFrame = millis();
  used = 0;
}
