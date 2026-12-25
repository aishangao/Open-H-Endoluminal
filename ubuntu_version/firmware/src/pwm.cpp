#include <Arduino.h>
#include <driver/mcpwm.h>
extern "C" {
bool configureComparators();
void forceLow();
bool stagePair(const uint16_t *values, bool arm);
}
#include <esp_timer.h>
#include <esp_system.h>
#include <lwip/def.h>

// Dedicated scope/bench image. Never accept SIM frames.
namespace {
constexpr int leftPin = 4, rightPin = 5;
constexpr uint32_t period = 20000;
struct Frame {
  char tag[4];
  uint32_t token, seq;
  uint16_t data[6];
  uint32_t crc;
};
static_assert(sizeof(Frame) == 28, "wire format");
Frame frame;
size_t used;
uint32_t firstByte;
enum State { Idle, Ready, Active };
State state = Idle;
uint32_t token, seq;
uint16_t limits[6], previous[2];
int64_t expires, lastChange;
portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
bool initialized;

uint32_t checksum() {
  uint32_t crc = 0xffffffffu;
  auto bytes = reinterpret_cast<const uint8_t*>(&frame);
  for (size_t i = 0; i < offsetof(Frame, crc); ++i) {
    crc ^= bytes[i];
    for (int bit = 0; bit < 8; ++bit)
      crc = (crc >> 1) ^ ((crc & 1) ? 0xedb88320u : 0u);
  }
  return htonl(~crc);
}

// Called with mux held, or before the timeout monitor starts.
void disable() {
  forceLow();
  state = Idle;
  token = seq = 0;
}

void stopPair() {
  portENTER_CRITICAL(&mux);
  disable();
  portEXIT_CRITICAL(&mux);
}

void monitor(void*) {
  portENTER_CRITICAL(&mux);
  if (state != Idle && esp_timer_get_time() >= expires) disable();
  portEXIT_CRITICAL(&mux);
}

constexpr bool rangeOK(int low, int start, int high) {
  return low >= 500 && low <= start && start <= high && low < high && high <= 2500;
}
constexpr bool pulseOK(int value, int low, int start, int high, int old) {
  return value >= low && value <= high &&
         (old ? value >= old-1 && value <= old+1 : value == start);
}
static_assert(rangeOK(1450,1500,1550) && !rangeOK(499,1500,1550), "range");
static_assert(!pulseOK(1501,1400,1500,1600,0) &&
              pulseOK(1501,1400,1500,1600,1500) &&
              !pulseOK(1498,1400,1500,1600,1500), "start and step");

enum Result { Reject, Wait, Accept };
Result process(uint32_t nextToken) {
  const int64_t now = esp_timer_get_time();
  uint16_t v[6];
  for (int i = 0; i < 6; ++i) v[i] = ntohs(frame.data[i]);
  const bool zero = !(v[0] | v[1] | v[2] | v[3] | v[4] | v[5]);
  if (!memcmp(frame.tag, "STP?", 4) && zero) {
    disable();
    return Accept;
  }
  if (state != Idle && now >= expires) return Reject;
  if (ntohl(frame.token) != token || ntohl(frame.seq) != seq || seq == UINT32_MAX)
    return Reject;
  if (state == Idle) {
    if (memcmp(frame.tag, "CFG?", 4) ||
        !rangeOK(v[0],v[1],v[2]) || !rangeOK(v[3],v[4],v[5])) return Reject;
    memcpy(limits, v, sizeof(v));
    state = Ready;
  } else if (state == Ready && !memcmp(frame.tag, "IDL?", 4) && zero) {
    // Standby heartbeat, no output.
  } else {
    if (memcmp(frame.tag, state == Ready ? "ARM?" : "PWM?", 4) ||
        v[2] || v[3] || v[4] || v[5]) return Reject;
    for (int i = 0; i < 2; ++i) {
      auto l = limits + 3*i;
      if (!pulseOK(v[i], l[0], l[1], l[2], state == Ready ? 0 : previous[i]))
        return Reject;
    }
    bool change = state == Ready || v[0] != previous[0] || v[1] != previous[1];
    if (change) {
      if (state == Active && now-lastChange < period) return Reject;
      // Stage both comparators in the low interval, well before timer zero.
      if (!stagePair(v, state == Ready)) return Wait;
      memcpy(previous, v, sizeof(previous));
      lastChange = now;
      state = Active;
    }
  }
  expires = now + (state == Active ? 200000 : 2000000);
  ++seq;
  token = nextToken;
  frame.token = htonl(token);
  return Accept;
}

bool initPwm() {
  mcpwm_config_t cfg = {};
  cfg.frequency = 50;
  // Internal compare events remain defined while GPIO outputs are forced low.
  cfg.cmpr_a = cfg.cmpr_b = 5.0f;
  cfg.counter_mode = MCPWM_UP_COUNTER;
  cfg.duty_mode = MCPWM_DUTY_MODE_0;
  if (mcpwm_init(MCPWM_UNIT_0, MCPWM_TIMER_0, &cfg) != ESP_OK) return false;
  disable();
  if (!configureComparators()) return false;
  esp_timer_create_args_t args = {};
  args.callback = monitor;
  args.name = "pwm_timeout";
  esp_timer_handle_t timer;
  return esp_timer_create(&args, &timer) == ESP_OK &&
         esp_timer_start_periodic(timer, 2000) == ESP_OK &&
         mcpwm_gpio_init(MCPWM_UNIT_0, MCPWM0A, leftPin) == ESP_OK &&
         mcpwm_gpio_init(MCPWM_UNIT_0, MCPWM0B, rightPin) == ESP_OK;
}
}  // namespace

void setup() {
  pinMode(leftPin, OUTPUT);
  pinMode(rightPin, OUTPUT);
  digitalWrite(leftPin, LOW);
  digitalWrite(rightPin, LOW);
  Serial.begin(115200);
  initialized = initPwm();
}

void loop() {
  delay(1);
  if (!initialized) return;
  if (used && millis()-firstByte >= 100) {
    stopPair();
    used = 0;
  }
  while (used < sizeof(frame) && Serial.available()) {
    int b = Serial.read();
    if (b < 0) return;
    if (!used) firstByte = millis();
    reinterpret_cast<uint8_t*>(&frame)[used++] = b;
  }
  if (used != sizeof(frame)) return;
  if (checksum() != frame.crc) {
    stopPair();
    used = 0;
    return;
  }
  uint32_t nextToken = esp_random();
  if (!nextToken) nextToken = 1;
  portENTER_CRITICAL(&mux);
  Result result = process(nextToken);
  if (result == Reject) disable();
  portEXIT_CRITICAL(&mux);
  if (result == Wait) return;
  used = 0;
  if (result == Reject) return;
  frame.tag[3] = '!';
  frame.crc = checksum();
  if (Serial.write(reinterpret_cast<uint8_t*>(&frame), sizeof(frame)) != sizeof(frame))
    stopPair();
}
