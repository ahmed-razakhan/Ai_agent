// ========================================
// DEVICE AND RADIO REQUESTS
// ========================================
// NEXA's local model invents steps for things it cannot do, such as pairing a
// Bluetooth device. Requests about devices and radios are answered here
// instead. Turning Wi-Fi or Bluetooth on or off is handled by the voice
// action router before a message ever reaches the AI.

const RADIO_WORDS =
  /\b(bluetooth|blue\s?tooth|wi-?fi|wifi|wy\s?fi|why\s?fi|hotspot|wireless)\b/;

const DEVICE_WORDS =
  /\b(connect|connecting|connected|pair|pairing|paired|reconnect|forget|device|devices)\b/;

const STATE_WORDS = /\b(on|off|of)\b/;

function deviceRequestReply(text: string): string | null {
  const lower = text.toLowerCase().trim();
  const words = lower.split(/\s+/).length;

  if (!RADIO_WORDS.test(lower)) {
    return null;
  }

  if (DEVICE_WORDS.test(lower) && words <= 12) {
    return "I can't connect or pair devices. I can only turn Wi-Fi or Bluetooth on or off. Say 'turn on Bluetooth' or 'turn off Wi-Fi'.";
  }

  // A short phrase with on or off that the action router did not catch,
  // usually a misheard command such as "on the Bluetooth".
  if (STATE_WORDS.test(lower) && words <= 5) {
    return "I didn't catch that. Say 'turn on Wi-Fi', 'turn off Wi-Fi', 'turn on Bluetooth' or 'turn off Bluetooth'.";
  }

  return null;
}

export = { deviceRequestReply };
