/*
 * CyberLamp — cyberpunk ambient lamp built from a salvaged Mercedes EQB
 * Hella DRL / turn-signal LED module.
 *
 * Board: Seeed Studio XIAO ESP32S3 (Arduino-ESP32 core 3.x)
 *
 * What it does:
 *   - Drives the module's two LED strings independently with PWM:
 *       amber string (module pin 2) and white string (module pin 4),
 *       both returning through module pin 1 (shared negative).
 *   - Each string is fed by its own LM317 constant-current source (~189 mA),
 *     switched on its high side by a PNP transistor. PWM on that switch
 *     sets brightness. GPIO HIGH = LEDs on.
 *   - A power cap keeps both strings together under ~1.25 strings' worth of
 *     current, so the USB-C supply is never asked for more than ~2 A.
 *   - Modes: off, steady amber, steady white, amber breathing,
 *     soft "flickering streetlight" glitch, and hard "failing streetlight"
 *     glitch + white arc flashes.
 *   - Control three ways:
 *       1. Web page on your home Wi-Fi at http://cyberlamp.local
 *       2. A push button (cycles modes)
 *       3. Serial monitor: send 0–5 to pick a mode
 *   - Runs fine without Wi-Fi: if the network is down or secrets.h still
 *     has placeholders, the lamp just works offline.
 *
 * Setup: copy secrets.example.h to secrets.h and fill in your Wi-Fi.
 */

#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>
#include <ESPmDNS.h>
#include <math.h>

#include "secrets.h"
#include "web_page.h"

// ============================================================
// Hardware pin assignments (XIAO ESP32S3 pin labels)
// ============================================================

// Each output drives a 2N3904 base (through 4.7 kΩ), which in turn pulls
// the base of the 2N5401 PNP high-side switch low to turn a string on.
const int amberChannelPin = D0;   // amber turn-signal string (module pin 2)
const int whiteChannelPin = D1;   // white DRL string (module pin 4)

// Momentary push button to GND. Uses the internal pull-up, so pressed = LOW.
// D3 is used (not D2) because D2 is GPIO3, an ESP32-S3 strapping pin.
const int modeButtonPin = D3;

// ============================================================
// PWM settings
// ============================================================

// 1 kHz is fast enough to be flicker-free to the eye and slow enough that the
// PNP switch and LM317 settle cleanly on every pulse.
const uint32_t pwmFrequencyHz = 1000;

// 12-bit resolution gives 4096 brightness steps, which keeps slow fades smooth.
const uint8_t pwmResolutionBits = 12;
const uint32_t maxDutyValue = (1u << pwmResolutionBits) - 1;

// Eyes perceive brightness non-linearly. Raising the requested brightness to
// this power before converting to duty makes slider and fade steps look even.
const float gammaExponent = 2.2f;

// ============================================================
// Network settings
// ============================================================

const char *deviceHostname = "cyberlamp";              // → http://cyberlamp.local
const unsigned long wifiReconnectCheckIntervalMs = 30000;  // how often to retry if Wi-Fi drops

WebServer controlWebServer(80);
bool isMdnsRunning = false;
unsigned long lastWifiCheckTimeMs = 0;

// ============================================================
// Lamp modes
// ============================================================

enum LampMode {
	MODE_OFF = 0,
	MODE_AMBER_STEADY,
	MODE_WHITE_STEADY,
	MODE_AMBER_BREATHE,
	MODE_FAILING_STREETLIGHT,
	MODE_STREETLIGHT_ARCING,
	MODE_COUNT  // not a real mode: the number of modes, used for loops and cycling
};

// Short machine-friendly IDs used by the web API (index matches LampMode).
const char *lampModeIds[MODE_COUNT] = {
	"off", "amber", "white", "breathe", "glitch", "arcing"
};

// Human-readable names and one-line descriptions shown on the web page.
const char *lampModeNames[MODE_COUNT] = {
	"Off", "Amber", "White", "Breathe", "Flickering streetlight", "Failing streetlight + arcing"
};
const char *lampModeDescriptions[MODE_COUNT] = {
	"Both strings dark",
	"Steady amber glow",
	"Steady white glow",
	"Slow amber pulse",
	"Amber with soft, fading dips",
	"Hard amber blackouts plus white arc flashes"
};

// Badge colors for the web page (all at least 3:1 contrast on white).
const char *lampModeBadgeColors[MODE_COUNT] = {
	"#6b7280",  // off: gray
	"#b45309",  // amber
	"#0f766e",  // white: teal, so the badge stays visible on a white card
	"#b45309",  // breathe: amber
	"#b91c1c",  // glitch: red
	"#7e22ce"   // arcing: purple
};

LampMode currentLampMode = MODE_AMBER_STEADY;

// User-adjustable maximum brightness for each string, 0.0–1.0.
// Effects scale within this ceiling. Full scale ≈ 189 mA, set by the LM317 resistor
// (1.25 V ÷ 6.6 Ω). 30 mA (~15%) was already plenty for ambient light on the bench.
float amberChannelLevel = 0.8f;
float whiteChannelLevel = 0.5f;

// ============================================================
// Power cap
// ============================================================

// Both strings draw from the same 30 V boost rail, and every milliamp on that rail
// costs about 7 at the 5 V USB input (30 V ÷ 5 V, plus boost losses).
//
// The limit here is heat, not USB current. Open-air readings in steady amber at the
// default 80% level (≈61% duty), after the boost fixes (README, bring-up steps 3–4)
// and with soldered 5 V / GND leads: boost ~38 °C (100 °F), amber LM317 ~45 °C
// (113 °F), R3 pair ~59 °C (138 °F). 0.8 leaves the default level untouched,
// stops sliders above ~90% perceived, and trims amber slightly during arc flashes.
// Still to confirm with a lid-on test in the PETG base.
// White keeps priority: during an arc flash, amber gives way.
const float maxCombinedDutyInStrings = 0.8f;

// White's 40 Ω dropping resistors (R6) set its own, lower ceiling. Open-air readings
// on R6 at 189 mA (2026-12-16): ~26% duty → 57 °C (135 °F), ~39% → 68 °C (155 °F),
// ~50% → 77 °C (171 °F). PETG softens near 80 °C and the closed tub runs hotter,
// so white is scaled (not clipped) to this duty: 100% on the slider and the top of
// every white effect map here, and the slider still uses its full travel.
// Spreading R6 over more resistors would allow raising this.
const float maxWhiteDutyFraction = 0.33f;

// ============================================================
// Breathing effect
// ============================================================

const unsigned long breathingPeriodMs = 6000;     // one full in-and-out breath
const float breathingFloorFraction = 0.08f;       // never fully dark, like a pilot light
unsigned long breathingStartTimeMs = 0;

// ============================================================
// Glitch effect
// ============================================================

// Describes how a glitching channel behaves. The same engine produces the soft
// amber flicker, the hard amber blackouts, and the white "arc flash" pops.
struct GlitchProfile {
	float restingBrightness;          // level held during quiet periods (0–1)
	float glitchBrightnessMin;        // range of the "wrong" level during a stutter
	float glitchBrightnessMax;
	int minStuttersPerBurst;          // how many wrong/right flickers per burst
	int maxStuttersPerBurst;
	unsigned long minStepDurationMs;  // how long each flicker step lasts
	unsigned long maxStepDurationMs;
	unsigned long minQuietPeriodMs;   // calm time between bursts
	unsigned long maxQuietPeriodMs;
	unsigned long fadeTimeMs;         // 0 = instant hard cuts; larger = softer, fading changes
};

// Live state for one glitching channel.
struct GlitchState {
	bool isInBurst;
	int remainingBurstSteps;          // counts down; even steps glitch, odd steps restore
	unsigned long nextStepTimeMs;
	float currentBrightness;          // target level from the burst pattern
	float displayedBrightness;        // what's actually shown (eases toward target when fading)
	unsigned long lastUpdateTimeMs;
};

// Soft amber (flickering streetlight): occasional sags that never go dark,
// slower and eased, like a tired ballast rather than a broken wire.
const GlitchProfile softFlickerProfile = {
	1.0f,           // resting at full (scaled by amberChannelLevel)
	0.45f, 0.8f,    // dips only partway down
	1, 3,           // 1–3 dips per burst
	80, 250,        // each step 80–250 ms
	5000, 15000,    // 5–15 s of calm between bursts
	60              // ~60 ms fades round off every change
};

// Hard amber (failing streetlight): full blackouts in fast, irregular stutters.
const GlitchProfile hardFailingProfile = {
	1.0f,           // resting at full (scaled by amberChannelLevel)
	0.0f, 0.1f,     // dropouts go dark
	3, 8,           // 3–8 stutters per burst
	10, 70,         // each step 10–70 ms
	2000, 9000,     // 2–9 s of calm between bursts
	0               // instant cuts
};

// White: normally dark, with brief, bright pops like electrical arcing.
const GlitchProfile arcFlashProfile = {
	0.0f,           // resting dark
	0.35f, 1.0f,    // flashes are bright
	1, 4,           // 1–4 pops per burst
	10, 40,         // very short
	5000, 16000,    // 5–16 s between bursts
	0               // instant pops
};

GlitchState amberGlitchState;
GlitchState whiteGlitchState;

// ============================================================
// Button debounce state
// ============================================================

const unsigned long buttonDebounceMs = 40;
int lastStableButtonReading = HIGH;
int lastRawButtonReading = HIGH;
unsigned long lastButtonChangeTimeMs = 0;

// ============================================================
// Helpers
// ============================================================

// Returns a random float between minValue and maxValue (inclusive).
float randomFloatBetween(float minValue, float maxValue) {
	return minValue + (maxValue - minValue) * (random(0, 10001) / 10000.0f);
}

// Converts a perceived brightness (0–1) into a PWM duty value with gamma correction.
uint32_t brightnessToDuty(float perceivedBrightness) {
	perceivedBrightness = constrain(perceivedBrightness, 0.0f, 1.0f);
	float gammaCorrectedBrightness = powf(perceivedBrightness, gammaExponent);
	return (uint32_t)(gammaCorrectedBrightness * maxDutyValue + 0.5f);
}

// Puts a glitch channel into its quiet state and schedules its first burst.
void resetGlitchState(GlitchState &glitchState, const GlitchProfile &profile, unsigned long nowMs) {
	glitchState.isInBurst = false;
	glitchState.remainingBurstSteps = 0;
	glitchState.currentBrightness = profile.restingBrightness;
	glitchState.displayedBrightness = profile.restingBrightness;
	glitchState.lastUpdateTimeMs = nowMs;
	glitchState.nextStepTimeMs = nowMs + random(profile.minQuietPeriodMs, profile.maxQuietPeriodMs + 1);
}

// Advances a glitch channel's burst pattern; sets glitchState.currentBrightness (the target).
void advanceGlitchPattern(GlitchState &glitchState, const GlitchProfile &profile, unsigned long nowMs) {
	// Nothing to do until the next scheduled step.
	// (Signed difference keeps this correct when millis() wraps after ~49 days.)
	if ((long)(nowMs - glitchState.nextStepTimeMs) < 0) {
		return;
	}

	// Quiet period over: start a new burst. Each stutter is two steps
	// (one "wrong" level, one back to resting), so the burst always ends restored.
	if (!glitchState.isInBurst) {
		glitchState.isInBurst = true;
		int stutterCount = random(profile.minStuttersPerBurst, profile.maxStuttersPerBurst + 1);
		glitchState.remainingBurstSteps = stutterCount * 2;
	}

	if (glitchState.remainingBurstSteps > 0) {
		bool isGlitchStep = (glitchState.remainingBurstSteps % 2 == 0);
		glitchState.currentBrightness = isGlitchStep
			? randomFloatBetween(profile.glitchBrightnessMin, profile.glitchBrightnessMax)
			: profile.restingBrightness;
		glitchState.remainingBurstSteps--;
		glitchState.nextStepTimeMs = nowMs + random(profile.minStepDurationMs, profile.maxStepDurationMs + 1);
	} else {
		// Burst finished: settle back to resting and schedule the next burst.
		// (Keep the displayed level so a fade in progress isn't cut short.)
		float displayedBrightness = glitchState.displayedBrightness;
		unsigned long lastUpdateTimeMs = glitchState.lastUpdateTimeMs;
		resetGlitchState(glitchState, profile, nowMs);
		glitchState.displayedBrightness = displayedBrightness;
		glitchState.lastUpdateTimeMs = lastUpdateTimeMs;
	}
}

// Returns a glitch channel's brightness (0–1) for this moment.
// Non-blocking: call it every loop; the pattern only changes when a step is due,
// and with a fade time the shown level eases toward the target instead of jumping.
float updateGlitchBrightness(GlitchState &glitchState, const GlitchProfile &profile, unsigned long nowMs) {
	advanceGlitchPattern(glitchState, profile, nowMs);

	if (profile.fadeTimeMs == 0) {
		glitchState.displayedBrightness = glitchState.currentBrightness;
	} else {
		float elapsedMs = (float)(nowMs - glitchState.lastUpdateTimeMs);
		float easeFraction = 1.0f - expf(-elapsedMs / (float)profile.fadeTimeMs);
		glitchState.displayedBrightness += (glitchState.currentBrightness - glitchState.displayedBrightness) * easeFraction;
	}
	glitchState.lastUpdateTimeMs = nowMs;
	return glitchState.displayedBrightness;
}

// Smooth breathing curve from the floor up to 1.0 and back, using a cosine.
float calculateBreathingBrightness(unsigned long nowMs) {
	unsigned long positionInCycleMs = (nowMs - breathingStartTimeMs) % breathingPeriodMs;
	float cycleFraction = (float)positionInCycleMs / (float)breathingPeriodMs;
	float wave = 0.5f - 0.5f * cosf(2.0f * PI * cycleFraction);  // 0 → 1 → 0
	return breathingFloorFraction + (1.0f - breathingFloorFraction) * wave;
}

// Switches modes and resets any effect timers so each mode starts cleanly.
void setLampMode(LampMode newMode) {
	unsigned long nowMs = millis();
	currentLampMode = newMode;
	breathingStartTimeMs = nowMs;
	resetGlitchState(amberGlitchState,
		currentLampMode == MODE_STREETLIGHT_ARCING ? hardFailingProfile : softFlickerProfile, nowMs);
	resetGlitchState(whiteGlitchState, arcFlashProfile, nowMs);
	Serial.printf("Mode: %s\n", lampModeNames[currentLampMode]);
}

// Looks up a mode by its API ID. Returns true and sets foundMode if it exists.
bool findLampModeById(const String &modeId, LampMode &foundMode) {
	for (int modeIndex = 0; modeIndex < MODE_COUNT; modeIndex++) {
		if (modeId == lampModeIds[modeIndex]) {
			foundMode = (LampMode)modeIndex;
			return true;
		}
	}
	return false;
}

// ============================================================
// Output: compute each channel's brightness for the current mode
// ============================================================

void updateLampOutputs() {
	unsigned long nowMs = millis();

	// Effect brightness for each string, 0–1, before applying the user's level.
	float amberEffectBrightness = 0.0f;
	float whiteEffectBrightness = 0.0f;

	switch (currentLampMode) {
		case MODE_OFF:
			break;
		case MODE_AMBER_STEADY:
			amberEffectBrightness = 1.0f;
			break;
		case MODE_WHITE_STEADY:
			whiteEffectBrightness = 1.0f;
			break;
		case MODE_AMBER_BREATHE:
			amberEffectBrightness = calculateBreathingBrightness(nowMs);
			break;
		case MODE_FAILING_STREETLIGHT:
			amberEffectBrightness = updateGlitchBrightness(amberGlitchState, softFlickerProfile, nowMs);
			break;
		case MODE_STREETLIGHT_ARCING:
			amberEffectBrightness = updateGlitchBrightness(amberGlitchState, hardFailingProfile, nowMs);
			whiteEffectBrightness = updateGlitchBrightness(whiteGlitchState, arcFlashProfile, nowMs);
			break;
		default:
			break;
	}

	// Scale by each string's user-set ceiling, then convert to gamma-corrected PWM.
	uint32_t amberDuty = brightnessToDuty(amberEffectBrightness * amberChannelLevel);
	uint32_t whiteDuty = (uint32_t)(brightnessToDuty(whiteEffectBrightness * whiteChannelLevel) * maxWhiteDutyFraction + 0.5f);

	// Apply the power cap. PWM duty is proportional to rail current, so the cap works on
	// duty, not perceived brightness. White gets priority (up to the cap); amber gives way.
	// The cap can be below one full string, so clamp white first to keep the subtraction safe.
	const uint32_t maxCombinedDuty = (uint32_t)(maxCombinedDutyInStrings * maxDutyValue);
	if (whiteDuty > maxCombinedDuty) {
		whiteDuty = maxCombinedDuty;
	}
	if (amberDuty + whiteDuty > maxCombinedDuty) {
		amberDuty = maxCombinedDuty - whiteDuty;  // whiteDuty ≤ maxCombinedDuty, so no underflow
	}

	ledcWrite(amberChannelPin, amberDuty);
	ledcWrite(whiteChannelPin, whiteDuty);
}

// ============================================================
// Inputs: button and serial
// ============================================================

// Debounced button: each press cycles to the next mode.
void handleModeButton() {
	int rawButtonReading = digitalRead(modeButtonPin);
	unsigned long nowMs = millis();

	if (rawButtonReading != lastRawButtonReading) {
		lastButtonChangeTimeMs = nowMs;
		lastRawButtonReading = rawButtonReading;
	}

	bool readingHasSettled = (nowMs - lastButtonChangeTimeMs) > buttonDebounceMs;
	if (readingHasSettled && rawButtonReading != lastStableButtonReading) {
		lastStableButtonReading = rawButtonReading;
		bool buttonWasJustPressed = (rawButtonReading == LOW);
		if (buttonWasJustPressed) {
			setLampMode((LampMode)((currentLampMode + 1) % MODE_COUNT));
		}
	}
}

// Serial monitor control: send a digit 0–5 to jump to that mode.
void handleSerialCommands() {
	while (Serial.available() > 0) {
		char receivedCharacter = (char)Serial.read();
		if (receivedCharacter >= '0' && receivedCharacter < '0' + MODE_COUNT) {
			setLampMode((LampMode)(receivedCharacter - '0'));
		}
	}
}

// ============================================================
// Wi-Fi and web server
// ============================================================

// True when secrets.h still has the template placeholders.
bool wifiCredentialsAreMissing() {
	return strcmp(homeWifiNetworkName, "YOUR_WIFI_NAME") == 0 || strlen(homeWifiNetworkName) == 0;
}

// Builds the JSON the web page uses to render itself.
String buildStateJson() {
	String stateJson = "{";
	stateJson += "\"mode\":\"" + String(lampModeIds[currentLampMode]) + "\",";
	stateJson += "\"amberLevel\":" + String((int)roundf(amberChannelLevel * 100)) + ",";
	stateJson += "\"whiteLevel\":" + String((int)roundf(whiteChannelLevel * 100)) + ",";
	stateJson += "\"modes\":[";
	for (int modeIndex = 0; modeIndex < MODE_COUNT; modeIndex++) {
		if (modeIndex > 0) {
			stateJson += ",";
		}
		stateJson += "{\"id\":\"" + String(lampModeIds[modeIndex]) + "\",";
		stateJson += "\"name\":\"" + String(lampModeNames[modeIndex]) + "\",";
		stateJson += "\"description\":\"" + String(lampModeDescriptions[modeIndex]) + "\",";
		stateJson += "\"color\":\"" + String(lampModeBadgeColors[modeIndex]) + "\"}";
	}
	stateJson += "]}";
	return stateJson;
}

// GET / → the control page.
void handleControlPageRequest() {
	controlWebServer.send_P(200, "text/html", controlPageHtml);
}

// GET /api/state → current mode and levels as JSON.
void handleGetStateRequest() {
	controlWebServer.send(200, "application/json", buildStateJson());
}

// POST /api/state with any of: mode=<id>, amberLevel=0–100, whiteLevel=0–100.
// Unknown modes are rejected; levels are clamped to 0–100.
void handleSetStateRequest() {
	if (controlWebServer.hasArg("mode")) {
		LampMode requestedMode;
		if (!findLampModeById(controlWebServer.arg("mode"), requestedMode)) {
			controlWebServer.send(400, "application/json", "{\"error\":\"unknown mode\"}");
			return;
		}
		if (requestedMode != currentLampMode) {
			setLampMode(requestedMode);
		}
	}
	if (controlWebServer.hasArg("amberLevel")) {
		int requestedAmberPercent = constrain(controlWebServer.arg("amberLevel").toInt(), 0, 100);
		amberChannelLevel = requestedAmberPercent / 100.0f;
	}
	if (controlWebServer.hasArg("whiteLevel")) {
		int requestedWhitePercent = constrain(controlWebServer.arg("whiteLevel").toInt(), 0, 100);
		whiteChannelLevel = requestedWhitePercent / 100.0f;
	}
	controlWebServer.send(200, "application/json", buildStateJson());
}

// Human-readable Wi-Fi security type for the boot-time scan.
const char *wifiAuthModeName(wifi_auth_mode_t authMode) {
	switch (authMode) {
		case WIFI_AUTH_OPEN: return "open";
		case WIFI_AUTH_WEP: return "WEP";
		case WIFI_AUTH_WPA_PSK: return "WPA";
		case WIFI_AUTH_WPA2_PSK: return "WPA2";
		case WIFI_AUTH_WPA_WPA2_PSK: return "WPA/WPA2";
		case WIFI_AUTH_WPA2_ENTERPRISE: return "WPA2-Enterprise";
		case WIFI_AUTH_WPA3_PSK: return "WPA3";
		case WIFI_AUTH_WPA2_WPA3_PSK: return "WPA2/WPA3";
		default: return "other";
	}
}

// Boot-time diagnostics: list the networks the lamp can actually hear, so a
// name typo, a weak signal (antenna not seated) or an unsupported security
// mode is obvious in the serial monitor. Takes ~2–3 s once, at startup.
void printVisibleWifiNetworks() {
	Serial.println("Wi-Fi: scanning...");
	int networkCount = WiFi.scanNetworks();
	bool isTargetVisible = false;
	for (int i = 0; i < networkCount; i++) {
		bool isTarget = (WiFi.SSID(i) == homeWifiNetworkName);
		isTargetVisible = isTargetVisible || isTarget;
		Serial.printf("  %s \"%s\"  %d dBm  ch %d  %s\n",
			isTarget ? "->" : "  ",
			WiFi.SSID(i).c_str(), WiFi.RSSI(i), WiFi.channel(i),
			wifiAuthModeName(WiFi.encryptionType(i)));
	}
	if (networkCount <= 0) {
		Serial.println("  (no networks found: check the antenna is clicked onto the U.FL connector)");
	} else if (!isTargetVisible) {
		Serial.printf("  \"%s\" from secrets.h is NOT in this list. Names are case-sensitive; must be 2.4 GHz.\n",
			homeWifiNetworkName);
	}
	WiFi.scanDelete();
}

void setupWifiAndWebServer() {
	if (wifiCredentialsAreMissing()) {
		Serial.println("Wi-Fi: no credentials in secrets.h — running offline.");
		return;
	}

	// Station mode only (no access point), auto-reconnect on drops.
	WiFi.mode(WIFI_STA);
	WiFi.setHostname(deviceHostname);
	WiFi.setAutoReconnect(true);

	printVisibleWifiNetworks();

	// Print why each connection attempt fails (wrong password, AP not found, ...).
	WiFi.onEvent([](WiFiEvent_t event, WiFiEventInfo_t info) {
		uint8_t reason = info.wifi_sta_disconnected.reason;
		Serial.printf("Wi-Fi: disconnected, reason %u (%s)\n",
			reason, WiFi.disconnectReasonName((wifi_err_reason_t)reason));
	}, ARDUINO_EVENT_WIFI_STA_DISCONNECTED);

	WiFi.begin(homeWifiNetworkName, homeWifiPassword);
	Serial.printf("Wi-Fi: connecting to \"%s\" ...\n", homeWifiNetworkName);

	controlWebServer.on("/", HTTP_GET, handleControlPageRequest);
	controlWebServer.on("/api/state", HTTP_GET, handleGetStateRequest);
	controlWebServer.on("/api/state", HTTP_POST, handleSetStateRequest);
	controlWebServer.onNotFound([]() {
		controlWebServer.send(404, "text/plain", "Not found");
	});
	controlWebServer.begin();
}

// Non-blocking Wi-Fi housekeeping: start mDNS once connected and nudge
// a reconnect if the network has been down for a while.
void maintainWifiConnection() {
	if (wifiCredentialsAreMissing()) {
		return;
	}

	bool isWifiConnected = (WiFi.status() == WL_CONNECTED);

	if (isWifiConnected && !isMdnsRunning) {
		if (MDNS.begin(deviceHostname)) {
			MDNS.addService("http", "tcp", 80);
			isMdnsRunning = true;
		}
		Serial.printf("Wi-Fi: connected. Open http://%s.local or http://%s\n",
			deviceHostname, WiFi.localIP().toString().c_str());
	}

	if (!isWifiConnected) {
		if (isMdnsRunning) {
			MDNS.end();
			isMdnsRunning = false;
		}
		unsigned long nowMs = millis();
		if (nowMs - lastWifiCheckTimeMs > wifiReconnectCheckIntervalMs) {
			lastWifiCheckTimeMs = nowMs;
			WiFi.reconnect();
		}
	}
}

// ============================================================
// Arduino entry points
// ============================================================

void setup() {
	Serial.begin(115200);

	// Seed randomness from the ESP32's hardware random number generator,
	// so glitch timing differs on every boot.
	randomSeed(esp_random());

	// Attach PWM to both channel pins (core 3.x API) and start dark.
	ledcAttach(amberChannelPin, pwmFrequencyHz, pwmResolutionBits);
	ledcAttach(whiteChannelPin, pwmFrequencyHz, pwmResolutionBits);
	ledcWrite(amberChannelPin, 0);
	ledcWrite(whiteChannelPin, 0);

	pinMode(modeButtonPin, INPUT_PULLUP);

	setLampMode(MODE_AMBER_STEADY);
	setupWifiAndWebServer();
}

void loop() {
	handleModeButton();
	handleSerialCommands();
	maintainWifiConnection();
	if (!wifiCredentialsAreMissing()) {
		controlWebServer.handleClient();
	}
	updateLampOutputs();
}
