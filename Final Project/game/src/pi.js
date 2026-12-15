// The link to the Raspberry Pi controller (Final Project/controller/bridge.py).
//
// Open the game with ?pi=<the Pi's address>, for example http://localhost:5173/?pi=10.56.129.250
// The address is remembered, so later reloads reconnect on their own; ?pi=off forgets it.
// The keyboard keeps working alongside the controller.
const PORT = 8765;

/**
 * @param input    the input module: every message from the Pi becomes input.axis / input.button
 * @param notify   (text) => void, for "controller connected" messages
 * @param onVoice  (message) => void, for the rider voice: {ready}, or {id, state} / {id, heard, score, reaction}
 * @param onSteering  (mode) => void: 'stick' or 'tilt', whichever drives the taxi now; null when disconnected
 * @returns {led(state), meter(state), say, ask, hush}: light the controller's buttons ('pulse', 'on'
 *   or 'off'), show the game's state on its screen (a plain object, see controller/meter.py), and
 *   speak for the rider in the earbuds (see controller/voice.py). No-ops with no Pi.
 */
export function connectPi(input, notify, onVoice = () => {}, onSteering = () => {}) {
  let host = new URLSearchParams(location.search).get('pi');
  try {
    if (host === 'off') { localStorage.removeItem('pi'); host = null; }
    else if (host) localStorage.setItem('pi', host);
    else host = localStorage.getItem('pi');
  } catch { /* storage blocked: use the URL only */ }
  if (!host) return { led() {}, meter() {}, say() {}, ask() {}, hush() {} };

  const base = `http://${host.includes(':') ? host : `${host}:${PORT}`}`;
  const held = new Set();
  let connected = false, lastLed = null, lastMeter = '', meterAt = 0;

  // EventSource reconnects by itself after an error, every few seconds.
  const events = new EventSource(`${base}/events`);
  events.onopen = () => {
    connected = true;
    notify('Controller connected');
    if (lastLed) send(lastLed);
  };
  events.onerror = () => {
    if (!connected) return;
    connected = false;
    // let go of everything, or the taxi would keep driving on the last stick position
    input.axis('steer', 0); input.axis('drive', 0);
    for (const name of held) input.button(name, false);
    held.clear();
    onVoice({ ready: false });
    onSteering(null);
    notify('Controller disconnected. Reconnecting...');
  };
  events.onmessage = e => {
    const m = JSON.parse(e.data);
    if (m.notice) notify(m.notice);
    if (m.voice) onVoice(m.voice);
    if (m.steering) onSteering(m.steering);
    if (m.axis) for (const [name, value] of Object.entries(m.axis)) input.axis(name, value);
    if (m.button) {
      if (m.down) held.add(m.button); else held.delete(m.button);
      input.button(m.button, m.down);
    }
  };

  // text/plain keeps this a simple request, so the browser sends it without a preflight
  const send = state => fetch(`${base}/led`, { method: 'POST', body: state }).catch(() => {});
  const post = (path, body) => connected && fetch(`${base}${path}`, { method: 'POST', body: JSON.stringify(body) }).catch(() => {});
  return {
    /** Speak a rider's line. voice: {voice: 'f'|'m', pace, cut}; cut stops what is under way first. */
    say: (text, voice) => post('/say', { text, ...voice }),
    /** Speak a question, then listen for the driver's answer; the result comes back through onVoice. */
    ask: (id, text, voice, rider) => post('/ask', { id, text, ...voice, ...rider }),
    /** Stop talking and listening right away. */
    hush: () => post('/hush', {}),
    led(state) {
      if (state === lastLed) return;
      lastLed = state;
      if (connected) send(state);
    },
    meter(state) {
      // at most four times a second, only when something changed, and every 2 s regardless so the
      // Pi knows the game is still there
      const text = JSON.stringify(state), now = performance.now();
      if (!connected || now - meterAt < 250 || (text === lastMeter && now - meterAt < 2000)) return;
      lastMeter = text; meterAt = now;
      fetch(`${base}/meter`, { method: 'POST', body: text }).catch(() => {});
    },
  };
}
