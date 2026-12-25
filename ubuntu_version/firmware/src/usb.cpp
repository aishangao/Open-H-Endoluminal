#include <Arduino.h>
#include <lwip/def.h>

// Simulation only. USB Serial/JTAG, no Wi-Fi or actuator output.
namespace {
constexpr uint32_t timeoutMs = 200;
uint8_t frame[16];
size_t used = 0;
uint32_t expected = 0, lastFrame = 0;

uint32_t checksum() {
  uint32_t crc = 0xffffffffu;
  for (size_t i = 0; i < 12; ++i) {
    crc ^= frame[i];
    for (int bit = 0; bit < 8; ++bit)
      crc = (crc >> 1) ^ ((crc & 1) ? 0xedb88320u : 0u);
  }
  return htonl(~crc);
}

bool acceptFrame() {
  uint32_t seq, crc;
  uint16_t left, right;
  memcpy(&crc, frame + 12, 4);
  memcpy(&seq, frame + 4, 4);
  memcpy(&left, frame + 8, 2);
  memcpy(&right, frame + 10, 2);
  seq = ntohl(seq);
  left = ntohs(left);
  right = ntohs(right);
  const bool off = !left && !right;
  if (crc != checksum() || seq != expected || (!seq && !off) ||
      (!off && (left < 500 || left > 2500 || right < 500 || right > 2500)))
    return false;
  frame[3] = '!';
  crc = checksum();
  memcpy(frame + 12, &crc, 4);
  return Serial.write(frame, sizeof(frame)) == sizeof(frame);
}
}  // namespace

void setup() {
  Serial.begin(115200);
}

void loop() {
  delay(1);
  if (millis() - lastFrame >= timeoutMs) {
    used = 0;
    expected = 0;
  }
  while (Serial.available()) {
    int byteIn = Serial.read();
    if (byteIn < 0) break;
    if (!used && !expected) lastFrame = millis();
    if (used < 4 && byteIn != "SIM?"[used]) {
      expected = 0;
      used = byteIn == 'S' ? 1 : 0;
      frame[0] = 'S';
      continue;
    }
    frame[used++] = byteIn;
    if (used == sizeof(frame)) {
      used = 0;
      if (millis() - lastFrame >= timeoutMs || !acceptFrame()) {
        expected = 0;
        return;
      }
      ++expected;
      lastFrame = millis();
    }
  }
}
