"""Five Star Taxi controller bridge. Runs on the Raspberry Pi.

Reads the Qwiic Joystick, the Qwiic Buttons and the accelerometer about 60 times a second and
streams them to the game in the laptop's browser as server-sent events.

Control switch: while the taxi is out driving, the controller swaps at random between the joystick
and tilting the whole controller (roll it like a wheel to steer, tip it forward to drive, back to
brake; held flat it goes straight and stops). Only the mode that is on drives the taxi. Every game
starts on the joystick. The game posts back to light the buttons' LEDs and
to show its state on the Mini PiTFT, drawn as a taxi meter by meter.py. Needs the SparkFun Qwiic
packages, Pillow and adafruit-circuitpython-rgb-display (all in the Lab 4 venv).

    python bridge.py           serve on port 8765
    python bridge.py --test    print what the controls read, to check the joystick's directions

Endpoints (CORS open, so a page served from the laptop can use them):
    GET  /events   stream of JSON messages:
                   {"axis": {"steer": -1..1, "drive": -1..1}}   +steer = right, +drive = forward
                   {"button": name, "down": true|false}
                   {"notice": text}                             a message for the player
                   {"steering": "stick"|"tilt"}                 which control drives now, on connect and on every change
                   {"voice": {...}}                             the rider voice, see voice.py and /ask
    POST /led      body "pulse", "on" or "off"
    POST /meter    body JSON: what the controller's screen shows (see meter.py's SAMPLES)
    POST /say      body JSON {text, voice: "f"|"m", pace, cut}: the rider says a line in the earbuds
    POST /ask      body JSON {id, text, voice, pace, name, persona, examples: [[reply, score, reaction]]}:
                   say a question, listen for the
                   driver's answer, then send {"voice": {id, heard, score 1..5, reaction}}
    POST /hush     stop talking and listening
"""
import json
import math
import queue
import random
import socket
import struct
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8765
RATE = 60                      # hardware reads per second
DEADZONE = 0.08                # share of travel ignored around the centre
HOLD = 0.5                     # seconds the button is held before a tap becomes a hold
ACCEPT_ADDRESS = 0x6F          # green button, the factory address
DECLINE_ADDRESS = 0x5B         # red button, moved off the factory address (see the game README)

# How the joystick sits in the controller. Check with --test: pushing right should give steer > 0,
# pushing forward should give drive > 0. Flip or swap here if not.
SWAP_XY = False
FLIP_X = True
FLIP_Y = False

ACCEL_ADDRESS = 0x6A           # LSM6DS3-family accelerometer (reports chip ID 0x6A)
# Which of the accelerometer's axes point to the controller's right, away from the player, and up
# when it is held flat (the sensor must sit level in the case: flat is straight ahead and stopped).
# In the case it sits behind the buttons, chip side up (see case/controller_case.scad).
# Check with --test: tipping the right side down should give roll > 0, and
# tipping the far edge down pitch > 0.
TILT_RIGHT, TILT_FORWARD, TILT_UP = '+x', '-y', '+z'
STEER_DEGREES = 35             # roll for full steering
DRIVE_DEGREES = 25             # pitch for full throttle (or full brake, tipped back)
TILT_DEAD = 5                  # degrees either way that count as level
SMOOTH = 0.3                   # share of each new reading kept: lower is steadier but slower
SWITCH_SECONDS = (15, 40)      # the controls swap after a random time in this range of driving
DRIVING = ('idle', 'request', 'toPickup', 'inRide')   # game modes in which the swap clock runs


def tilt_angles(g):
    """Roll (right side down is +) and pitch (far edge down is +) in degrees, from the gravity the
    accelerometer reads as (x, y, z) in any unit."""
    right, forward, up = (g['xyz'.index(a[1])] * (-1 if a[0] == '-' else 1) for a in (TILT_RIGHT, TILT_FORWARD, TILT_UP))
    # at rest the sensor reads 'up', so the side that dips reads negative
    return (math.degrees(math.atan2(-right, math.hypot(forward, up))),
            math.degrees(math.atan2(-forward, math.hypot(right, up))))


class Switcher:
    """When to swap between the joystick and tilt: after a random stretch of driving time. The clock
    only runs while driving, and the start screen, the end of a shift or no game puts it back on the joystick."""

    def __init__(self, rng=random):
        self.rng = rng
        self.tilt = False
        self.left = self.rng.uniform(*SWITCH_SECONDS)

    def update(self, mode, dt, can_tilt):
        """@returns True when the controls have just swapped"""
        if mode not in DRIVING:
            if mode in (None, 'menu', 'over') and self.tilt:
                self.tilt, self.left = False, self.rng.uniform(*SWITCH_SECONDS)
            return False
        self.left -= dt
        if self.left > 0 or not can_tilt:
            return False
        self.tilt, self.left = not self.tilt, self.rng.uniform(*SWITCH_SECONDS)
        return True


def tilt_axis(degrees, full):
    """An angle away from level to -1..1, with TILT_DEAD degrees of dead zone."""
    v = max(0.0, abs(degrees) - TILT_DEAD) / (full - TILT_DEAD)
    return round(math.copysign(min(1.0, v), degrees), 3)


def to_axis(raw, centre, flip):
    """A 10-bit joystick reading (0..1023) to -1..1, with a dead zone round the resting centre."""
    span = (1023 - centre) if raw >= centre else centre
    v = (raw - centre) / max(span, 1)
    if flip:
        v = -v
    if abs(v) < DEADZONE:
        return 0.0
    v = (abs(v) - DEADZONE) / (1 - DEADZONE) * (1 if v > 0 else -1)
    return round(max(-1.0, min(1.0, v)), 3)


class OneButton:
    """One physical button doing two jobs. A tap is 'accept'. Holding past HOLD seconds is a tap of
    'decline' (turns down a request) and holds 'cancel' down until release (the game cancels a ride
    once cancel has been held for another second)."""

    def __init__(self):
        self.since = None          # when the current press started
        self.holding = False

    def update(self, pressed, now):
        """@returns the (name, down) events to send for this reading."""
        events = []
        if pressed and self.since is None:
            self.since = now
        elif pressed and not self.holding and now - self.since >= HOLD:
            self.holding = True
            events += [('decline', True), ('decline', False), ('cancel', True)]
        elif not pressed and self.since is not None:
            events += [('cancel', False)] if self.holding else [('accept', True), ('accept', False)]
            self.since, self.holding = None, False
        return events


class DeclineButton:
    """Button 2. Pressing it declines a request, and holding it holds 'cancel' (the game cancels
    a ride once cancel has been held for a second)."""

    def __init__(self):
        self.down = False

    def update(self, pressed, now):
        if pressed == self.down:
            return []
        self.down = pressed
        return [('decline', True), ('decline', False), ('cancel', True)] if pressed else [('cancel', False)]


class AcceptButton:
    """Button 1 when there is a button 2: every press is 'accept'."""

    def __init__(self):
        self.down = False

    def update(self, pressed, now):
        if pressed == self.down:
            return []
        self.down = pressed
        return [('accept', pressed)]


class Hardware:
    def __init__(self):
        import qwiic_button
        import qwiic_joystick
        self.stick = qwiic_joystick.QwiicJoystick()
        self.button = qwiic_button.QwiicButton(ACCEPT_ADDRESS)
        if not self.stick.connected or not self.button.begin():
            raise RuntimeError('Joystick (0x20) or green button (0x6F) not found on the I2C bus.')
        self.second = qwiic_button.QwiicButton(DECLINE_ADDRESS)
        if not self.second.begin():
            self.second = None
            print('Only one button found: tap to accept, hold to decline or cancel.')
        self.stick.begin()
        # the resting position, read at start: do not touch the stick while the bridge starts
        xs, ys = zip(*[(self.stick.horizontal, self.stick.vertical) for _ in range(8)])
        self.centre = (sum(xs) / 8, sum(ys) / 8)
        for b in self.lights:
            b.LED_off()
        try:
            from smbus2 import SMBus
            self.bus = SMBus(1)
            self.bus.write_byte_data(ACCEL_ADDRESS, 0x10, 0x40)   # CTRL1_XL: accelerometer on, 104 Hz, ±2 g
        except OSError:
            self.bus = None
            print('No accelerometer at 0x6A: tilt steering is unavailable.')

    @property
    def lights(self):
        return [b for b in (self.button, self.second) if b]

    def read(self):
        """@returns steer, drive, joystick clicked, buttons pressed (one or two of them)"""
        x, y = self.stick.horizontal, self.stick.vertical
        cx, cy = self.centre
        if SWAP_XY:
            x, y, cx, cy = y, x, cy, cx
        return (to_axis(x, cx, FLIP_X), to_axis(y, cy, FLIP_Y),
                self.stick.button == 0,
                [b.is_button_pressed() for b in self.lights])

    def gravity(self):
        """The accelerometer's raw (x, y, z), or None without one."""
        if not self.bus:
            return None
        return struct.unpack('<hhh', bytes(self.bus.read_i2c_block_data(ACCEL_ADDRESS, 0x28, 6)))

    def led(self, state):
        """'pulse' (a request is waiting: both buttons), 'on' (the rating card: accept only) or 'off'"""
        for k, b in enumerate(self.lights):
            if state == 'pulse':
                b.LED_config(200, 1000, 300)             # brightness, cycle ms, off ms
            elif state == 'on' and k == 0:
                b.LED_on(200)
            else:
                b.LED_off()


class Screen:
    """The Mini PiTFT on the GPIO header, wired as in the course's setup (CS D5, DC D25, backlight D22)."""

    def __init__(self):
        import board
        import digitalio
        from adafruit_rgb_display import st7789
        self.disp = st7789.ST7789(board.SPI(), cs=digitalio.DigitalInOut(board.D5), dc=digitalio.DigitalInOut(board.D25),
                                  rst=None, baudrate=64000000, width=135, height=240, x_offset=53, y_offset=40)
        self.backlight = digitalio.DigitalInOut(board.D22)
        self.backlight.switch_to_output()
        self.backlight.value = True

    def show(self, image):
        self.disp.image(image, 270)                     # 90 or 270, whichever way up the screen sits in the case
        image.save('/dev/shm/meter.png')                # a copy in memory, for checking the screen over SSH


def address():
    """This Pi's address on the local network ('' if it has none). Sends nothing."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(('10.255.255.255', 1))
            return s.getsockname()[0]
    except OSError:
        return ''


class Bridge:
    def __init__(self, hw):
        self.hw = hw
        self.lock = threading.Lock()
        self.clients = []
        self.axes = {'steer': 0.0, 'drive': 0.0}
        self.i2c = threading.Lock()                     # the LED is set from the web thread
        self.meter, self.meter_at = None, 0             # the game's last state for the screen, and when it came
        self.switch, self.g = Switcher(), None          # joystick or tilt, smoothed gravity
        self.switched_at = -10                          # when the controls last swapped, to flash the screen
        self.voice = None                               # voice.Voice, when the speech packages are there

    def game_mode(self):
        """What the game is showing, or None when no game has sent its state lately."""
        return self.meter.get('mode') if self.clients and self.meter and time.monotonic() - self.meter_at < 3 else None

    def screen(self):
        """Redraw the screen whenever what it should show changes."""
        import meter
        try:
            screen = Screen()
        except Exception as e:                           # no screen, or its libraries are missing
            print('No screen:', e, file=sys.stderr)
            return
        shown, ip, ip_at = None, address(), time.monotonic()
        while True:
            now = time.monotonic()
            if now - ip_at > 10:
                ip, ip_at = address(), now
            # the game counts as here while it is connected and has sent its state recently
            state = self.meter if self.game_mode() else None
            flash = now - self.switched_at < 1.5
            key = json.dumps([state, ip, self.switch.tilt, flash])
            if key != shown:
                shown = key
                try:
                    screen.show(meter.draw(state, ip, self.switch.tilt, flash))
                except OSError as e:
                    print('screen failed:', e, file=sys.stderr)
            time.sleep(0.1)

    def send(self, message):
        data = json.dumps(message)
        with self.lock:
            for q in self.clients:
                q.put(data)

    def find_hardware(self):
        """Wait for the joystick and buttons: a loose cable should not stop the screen."""
        said = False
        while self.hw is None:
            try:
                self.hw = Hardware()
                print(f'Controls found. Joystick centre {self.hw.centre[0]:.0f}, {self.hw.centre[1]:.0f}.')
            except (RuntimeError, OSError) as e:
                if not said:
                    print(e, 'Looking again every 2 s.', file=sys.stderr)
                    said = True
                time.sleep(2)

    def run(self):
        self.find_hardware()
        roles = [AcceptButton(), DeclineButton()] if self.hw.second else [OneButton()]
        nitro, last = False, time.monotonic()
        steering = False                                 # tilt, as last told to the game
        while True:
            start = time.monotonic()
            try:
                with self.i2c:
                    steer, drive, clicked, pressed = self.hw.read()
                    g = self.hw.gravity()
            except OSError as e:                         # a glitch on the bus: skip this reading
                print('read failed:', e, file=sys.stderr)
                time.sleep(0.05)
                continue
            if g:
                self.g = g if self.g is None else tuple(a + SMOOTH * (b - a) for a, b in zip(self.g, g))
            if self.switch.update(self.game_mode(), start - last, self.g is not None):
                self.switched_at = start
                print('controls:', 'tilt' if self.switch.tilt else 'joystick')
            if self.switch.tilt != steering:              # every change, the quiet reset on the menu included
                steering = self.switch.tilt
                self.send({'steering': 'tilt' if steering else 'stick'})
            last = start
            if self.switch.tilt and self.g:               # only the mode that is on drives the taxi
                roll, pitch = tilt_angles(self.g)
                steer, drive = tilt_axis(roll, STEER_DEGREES), tilt_axis(pitch, DRIVE_DEGREES)
            if abs(steer - self.axes['steer']) > 0.01 or abs(drive - self.axes['drive']) > 0.01:
                self.axes = {'steer': steer, 'drive': drive}
                self.send({'axis': self.axes})
            if clicked != nitro:
                nitro = clicked
                self.send({'button': 'nitro', 'down': nitro})
            for role, down_now in zip(roles, pressed):
                for name, down in role.update(down_now, start):
                    self.send({'button': name, 'down': down})
            time.sleep(max(0, 1 / RATE - (time.monotonic() - start)))


def make_handler(bridge):
    class Handler(BaseHTTPRequestHandler):
        def cors(self):
            self.send_header('Access-Control-Allow-Origin', '*')
            self.send_header('Access-Control-Allow-Private-Network', 'true')

        def do_OPTIONS(self):
            self.send_response(204)
            self.cors()
            self.send_header('Access-Control-Allow-Methods', 'GET, POST')
            self.send_header('Access-Control-Allow-Headers', 'Content-Type')
            self.end_headers()

        def do_GET(self):
            if self.path != '/events':
                self.send_error(404)
                return
            self.send_response(200)
            self.cors()
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            q = queue.Queue()
            q.put(json.dumps({'axis': bridge.axes}))
            q.put(json.dumps({'steering': 'tilt' if bridge.switch.tilt else 'stick'}))
            if bridge.voice and bridge.voice.ready:
                q.put(json.dumps({'voice': {'ready': True}}))
            with bridge.lock:
                bridge.clients.append(q)
            print('game connected from', self.client_address[0])
            try:
                while True:
                    try:
                        self.wfile.write(f'data: {q.get(timeout=5)}\n\n'.encode())
                    except queue.Empty:
                        self.wfile.write(b': still here\n\n')   # keeps the connection from idling out
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                with bridge.lock:
                    bridge.clients.remove(q)
                print('game disconnected')

        def do_POST(self):
            if self.path in ('/say', '/ask', '/hush'):
                try:
                    body = json.loads(self.rfile.read(min(int(self.headers.get('Content-Length', 0)), 2048)) or b'{}')
                    if not bridge.voice:
                        raise LookupError
                    if self.path == '/hush':
                        bridge.voice.hush()
                    else:
                        keys = ('text', 'voice', 'pace', 'cut') if self.path == '/say' else ('id', 'text', 'voice', 'pace', 'name', 'persona', 'examples')
                        args = {k: body[k] for k in keys if k in body}
                        if not isinstance(args.get('text'), str):
                            raise ValueError
                        (bridge.voice.say if self.path == '/say' else bridge.voice.ask)(**args)
                    self.send_response(204)
                except LookupError:
                    self.send_response(503)                 # no voice on this controller
                except (ValueError, TypeError):
                    self.send_response(400)
                self.cors()
                self.end_headers()
                return
            if self.path == '/meter':
                try:
                    bridge.meter = json.loads(self.rfile.read(min(int(self.headers.get('Content-Length', 0)), 4096)))
                    bridge.meter_at = time.monotonic()
                    self.send_response(204)
                except ValueError:
                    self.send_response(400)
                self.cors()
                self.end_headers()
                return
            if self.path != '/led':
                self.send_error(404)
                return
            state = self.rfile.read(min(int(self.headers.get('Content-Length', 0)), 16)).decode().strip()
            if state in ('pulse', 'on', 'off') and bridge.hw:
                with bridge.i2c:
                    bridge.hw.led(state)
            self.send_response(204 if state in ('pulse', 'on', 'off') else 400)
            self.cors()
            self.end_headers()

        def log_message(self, *args):
            pass

    return Handler


def test(hw):
    print('Move the stick and press things. Ctrl+C to stop.')
    while True:
        steer, drive, clicked, pressed = hw.read()
        g = hw.gravity()
        tilt = 'roll {:+4.0f}  pitch {:+4.0f}'.format(*tilt_angles(g)) if g else 'no accelerometer'
        print(f'\rsteer {steer:+.2f}  drive {drive:+.2f}  click {clicked!s:5}  buttons {pressed}  {tilt}  ', end='', flush=True)
        time.sleep(0.05)


if __name__ == '__main__':
    if '--test' in sys.argv:
        hw = Hardware()
        try:
            test(hw)
        except KeyboardInterrupt:
            print()
        sys.exit()
    bridge = Bridge(None)
    threading.Thread(target=bridge.run, daemon=True).start()
    threading.Thread(target=bridge.screen, daemon=True).start()
    from voice import Voice
    bridge.voice = Voice(bridge.send)
    threading.Thread(target=bridge.voice.run, daemon=True).start()   # loads the speech models, then speaks
    server = ThreadingHTTPServer(('0.0.0.0', PORT), make_handler(bridge))
    server.daemon_threads = True
    print(f'Controller bridge on port {PORT}.')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        if bridge.hw:
            bridge.hw.led('off')
