// Kassiter bench probe, serial protocol 1.
//
// SAFETY: ESP32 GPIO pins are 3.3 V only. Never connect a 5 V, 12 V or
// any higher-voltage node directly to an ESP32 pin. Use a resistor divider
// or buffer for every signal above 3.3 V and connect a common ground.
// Do not connect a live circuit directly without conditioning.
//
// The channel table below uses placeholder pins and divider scales. Check
// every pin and scale against your wiring before applying power. ADC inputs
// read 0 to about 3.3 V; ADC2 is avoided so the table only uses ADC1 pins
// and one pulled-up digital input.
//
// Protocol 1: one ASCII command line in, one ASCII JSON line out.
//   PING   -> {"type":"pong","protocol":1,"firmware":...,"board":...,"channels":[...]}
//   SAMPLE -> {"type":"sample","protocol":1,"channels":[{id,label,role,millivolts,digital?,unit}],"note"?}
// Unknown commands answer {"type":"error","protocol":1,"message":"unknown_command"}.

#include <math.h>
#include <string.h>

const char* const FIRMWARE = "bench-probe-1.0";
const char* const BOARD = "esp32-devkit";
const int PROTOCOL = 1;

struct ChannelConfig {
  const char* id;
  const char* label;
  const char* role;
  int pin;
  bool digitalInput;  // digitalRead with INPUT_PULLUP; switch only to ground
  float scale;        // external mV = calibrated ADC mV * scale; 1.0 = direct 0-3.3 V
};

// Placeholder table. 5V and D13 assume an external 2:1 divider (for example
// 10 kOhm top, 10 kOhm bottom) that turns 5 V into 2.5 V at the pin. Without
// that divider the pin sees 5 V and can be damaged. LED1 and 3V3 must stay
// at or below 3.3 V. BUTTON is the only pulled-up digital input.
const ChannelConfig CHANNELS[] = {
  {"gnd", "GND", "gnd", 34, false, 1.0f},
  {"5v", "5V", "5v", 35, false, 2.0f},
  {"3v3", "3V3", "3v3", 32, false, 1.0f},
  {"d13", "D13", "digital", 33, false, 2.0f},
  {"led1", "LED1 anode", "led", 36, false, 1.0f},
  {"btn", "BUTTON", "digital", 4, true, 1.0f},
};
const size_t CHANNEL_COUNT = sizeof(CHANNELS) / sizeof(CHANNELS[0]);

const size_t PROBE_LINE_MAX = 48;
char lineBuffer[PROBE_LINE_MAX + 1];
size_t lineLength = 0;
bool lineOverflow = false;

void printJsonString(const char* value) {
  Serial.print('"');
  if (value != NULL) {
    for (const char* p = value; *p; p++) {
      char c = *p;
      if (c == '"' || c == '\\') {
        Serial.print('\\');
        Serial.print(c);
      } else if ((unsigned char)c < 0x20 || (unsigned char)c > 0x7e) {
        Serial.print('?');
      } else {
        Serial.print(c);
      }
    }
  }
  Serial.print('"');
}

void sendPing() {
  Serial.print(F("{\"type\":\"pong\",\"protocol\":"));
  Serial.print(PROTOCOL);
  Serial.print(F(",\"firmware\":"));
  printJsonString(FIRMWARE);
  Serial.print(F(",\"board\":"));
  printJsonString(BOARD);
  Serial.print(F(",\"channels\":["));
  for (size_t i = 0; i < CHANNEL_COUNT; i++) {
    if (i > 0) Serial.print(',');
    Serial.print(F("{\"id\":"));
    printJsonString(CHANNELS[i].id);
    Serial.print(F(",\"label\":"));
    printJsonString(CHANNELS[i].label);
    Serial.print(F(",\"role\":"));
    printJsonString(CHANNELS[i].role);
    Serial.print(F(",\"unit\":\"mV\"}"));
  }
  Serial.println(F("]}"));
}

void sendSample() {
  Serial.print(F("{\"type\":\"sample\",\"protocol\":"));
  Serial.print(PROTOCOL);
  Serial.print(F(",\"channels\":["));
  for (size_t i = 0; i < CHANNEL_COUNT; i++) {
    const ChannelConfig& ch = CHANNELS[i];
    long millivolts = 0;
    bool digital = false;
    bool hasDigital = false;
    if (ch.digitalInput) {
      int level = digitalRead(ch.pin);
      digital = level == HIGH;
      millivolts = digital ? 3300 : 0;
      hasDigital = true;
    } else {
      float scaled = analogReadMilliVolts(ch.pin) * ch.scale;
      if (scaled < 0.0f) scaled = 0.0f;
      if (scaled > 100000.0f) scaled = 100000.0f;
      millivolts = (long)lroundf(scaled);
      if (strcmp(ch.role, "digital") == 0) {
        digital = millivolts >= 2500;
        hasDigital = true;
      }
    }
    if (i > 0) Serial.print(',');
    Serial.print(F("{\"id\":"));
    printJsonString(ch.id);
    Serial.print(F(",\"label\":"));
    printJsonString(ch.label);
    Serial.print(F(",\"role\":"));
    printJsonString(ch.role);
    Serial.print(F(",\"millivolts\":"));
    Serial.print(millivolts);
    if (hasDigital) {
      Serial.print(F(",\"digital\":"));
      if (digital) {
        Serial.print(F("true"));
      } else {
        Serial.print(F("false"));
      }
    }
    Serial.print(F(",\"unit\":\"mV\"}"));
  }
  Serial.println(F("],\"note\":\"placeholder channel table; condition inputs before use\"}"));
}

void handleLine(char* line) {
  while (*line == ' ' || *line == '\t' || *line == '\r' || *line == '\n') {
    line++;
  }
  size_t length = strlen(line);
  while (length > 0) {
    char tail = line[length - 1];
    if (tail != ' ' && tail != '\t' && tail != '\r' && tail != '\n') break;
    line[--length] = '\0';
  }
  if (length == 0) return;
  if (strcmp(line, "PING") == 0) {
    sendPing();
  } else if (strcmp(line, "SAMPLE") == 0) {
    sendSample();
  } else {
    Serial.print(F("{\"type\":\"error\",\"protocol\":"));
    Serial.print(PROTOCOL);
    Serial.println(F(",\"message\":\"unknown_command\"}"));
  }
}

void setup() {
  Serial.begin(115200);
  unsigned long start = millis();
  while (!Serial && (millis() - start) < 2000UL) {
    delay(10);
  }
  analogReadResolution(12);
  for (size_t i = 0; i < CHANNEL_COUNT; i++) {
    if (CHANNELS[i].digitalInput) {
      pinMode(CHANNELS[i].pin, INPUT_PULLUP);
    } else {
      pinMode(CHANNELS[i].pin, INPUT);
      analogSetPinAttenuation(CHANNELS[i].pin, ADC_11db);
    }
  }
}

void loop() {
  while (Serial.available() > 0) {
    int c = Serial.read();
    if (c < 0) break;
    if (c == '\n') {
      if (!lineOverflow) {
        lineBuffer[lineLength] = '\0';
        handleLine(lineBuffer);
      }
      lineLength = 0;
      lineOverflow = false;
    } else if (c != '\r') {
      if (lineLength < PROBE_LINE_MAX) {
        lineBuffer[lineLength++] = (char)c;
      } else {
        lineOverflow = true;
      }
    }
  }
}
