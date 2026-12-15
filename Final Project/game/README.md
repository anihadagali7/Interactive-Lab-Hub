# Five Star Taxi

A 3D taxi game that runs in the browser. You take ride requests, drive riders across a small
low-poly city, talk to them on the way, and get rated out of five.

This is the game half of the final project. It is keyboard-controlled for now. The Raspberry Pi
controller (joystick, buttons, encoder, microphone, speaker) plugs in later through two small
seams described under [Connecting the Pi](#connecting-the-pi).

## Run it

```bash
cd "Final Project/game"
python3 serve.py
```

Open http://localhost:5173. No install or build step: Three.js is vendored in `vendor/`.
`serve.py` is a plain static server with browser caching turned off, so a reload always picks
up your edits.

Run the tests (Node 20 or newer):

```bash
node --test
```

## Controls

The controller is the main way to play; the screen only shows its buttons.

New players get a tutorial: Start on the title screen opens eight short pages (the shift, taking a
ride, driving, the control swap, fines and traffic laws, talking to riders, the rating, go online).
Green steps forward, red back. At the end of a shift, green plays again and red goes back to the
title screen and tutorial for the next person. To end a shift early, hold green for 3 seconds (a bar fills
after the first half second); the summary then offers the same two choices.

| Controller | Action |
|---|---|
| Joystick (or tilting the controller, when the controls swap) | Drive and steer |
| Click the stick | Nitro |
| Green | Accept a ride, continue, go online, play again |
| Red | Decline a ride; hold it to cancel the ride you accepted |
| Green or red | Answer your rider (each question offers two of its three replies) |

The keyboard still works for testing and running a demo, but nothing on screen mentions it:

| Key | Action |
|---|---|
| W A S D or arrows | Drive and steer |
| Space | Handbrake |
| Shift | Nitro |
| E or Enter | Accept a ride request, continue |
| Q | Decline a ride request |
| Hold X | Cancel the ride you accepted |
| 1 2 | Reply to your rider |
| M | City map |
| V | Change camera |
| H | Horn |
| R | Put the car back on the road |
| P | Pause |
| 0 | Sound on or off |
| T | Skip three hours ahead |
| Y | Start or stop the rain |
| C | Show the controls |

## A shift

One game is a shift: it ends after **3 rides or 3 minutes of driving, whichever comes first**
(`SHIFT` in `src/main.js`). The clock stops while a rating card is up, and runs out mid-ride if it
must (that ride is lost). The HUD shows the time left and rides as `1 / 3`; the controller's screen
shows both in its header. The end card shows earnings, average rating, rides and time; Play again
(or Enter, or green) starts the next shift from the same corner with a repaired taxi.

## How a ride works

1. A request card appears with the rider, pickup, drop-off and fare. Accept or decline within 14 seconds.
2. Follow the green route on the minimap to the pickup and stop in the glowing ring.
3. The rider walks to the rear door on the kerb side, opens it, sits down and shuts it (about three
   seconds; getting out is the same in reverse). Then they start talking. Answer out loud through the
   earbuds' mic. If the Pi hears nothing, two written replies appear: pick one with green or red (1 or 2).
4. Follow the pink route to the drop-off and stop in the ring.
5. The rider rates the trip and you are paid.

## Scoring

Each trip gets four ratings from 1 to 5 stars. The overall rating is their weighted average.

| Rating | Weight | What moves it |
|---|---|---|
| Speed | 25% | Trip time against the time the rider expected (4 stars at par, 5 at 80% of it). Riders allow up to 30% longer in rain and at night. |
| Safety | 30% | Crashes by how hard they were, pedestrians hit (3 stars each) or scared (0.6), street furniture knocked over (up to 0.4), curbs hit at speed (0.12 each), seconds spent skidding |
| Road rules | 20% | Red lights run (1.2 stars each), seconds on the wrong side of the road (0.2 per second) or on the pavement (0.25 per second) |
| Conversation | 25% | Average of your reply scores: kind 5, neutral 3, rude 1, no answer 2 |

Money is separate from stars and is charged whether or not a rider is on board:

- Fines: $5 for a red light, $40 for hitting a pedestrian, up to $8 for street furniture (cones are free).
- Repairs: billed at the end of each ride, by how damaged the taxi is.
- A wrecked taxi (health 0) is towed for $25 plus repairs, and any rider on board leaves a 1-star rating.
- A rating of 4 or more earns a tip.

All the numbers are in `src/scoring.js` and `src/props.js`.

## Surfaces and damage

- **Road:** full grip. In rain the tyres hold 55% as well, so fast corners slide.
- **Grass:** about two-thirds of the top speed and half the grip. The wheels throw up dirt.
- **Curbs:** driving up or down one faster than about 7 mph jolts the car, costs 1 to 4 health
  (more the faster you go) and 6% of your speed. At a crawl it is free.
- **Damage:** nothing changes until a fifth of the health is gone. After that the top speed drops
  (to 60% for a near wreck), the tyres hold less, and the steering pulls to one side, so you have
  to steer against it. The taxi shows it: scratches, a dented bonnet, a cracked windscreen, soot,
  a crooked then missing bumper, dead headlights, a sagging corner, smoke, then flames.
- Repairs happen at the end of each ride. The handling numbers are in `damageHandling()` in `src/car.js`.

## What is in the city

- A 6 by 6 block grid with 13 named places to pick up and drop off.
- Traffic lights at every junction, cycling green, yellow, red. Traffic obeys them.
- 22 other cars driving both ways. They brake for you and honk if you come at them in their lane.
- 46 pedestrians who walk the pavements and cross on the walk signal.
- Lamp posts, hydrants, mailboxes, bins, planters and cones that break off when hit fast enough.
- A boulevard with a palm-lined median, brick streets around Pixel Pizza, lane arrows, roadworks cones.
- A day that lasts about 16 minutes, with lit windows, street lamps and headlights at night.
- Rain that comes and goes. It cuts tyre grip to 55%.
- Worn tarmac with cracks, patches and oil stains.
- Paint, glass and water that reflect the sky, which is re-captured every few seconds so the
  reflections follow the time of day and the weather. A sun (and moon) in the sky, ripples on the sea.

## Files

| File | What it does |
|---|---|
| `index.html`, `style.css` | Page, HUD markup and styling |
| `src/main.js` | Builds everything and runs the frame loop |
| `src/layout.js` | City grid maths, named places, GPS routing |
| `src/world.js` | Builds the city: ground, roads, buildings, landmarks, sky |
| `src/roads.js` | Road variety: medians, brick streets, arrows, cones, palms |
| `src/car.js` | The taxi's driving physics and collisions |
| `src/vehicle.js` | The taxi's health and how damage looks |
| `src/models.js` | Car and person models, shared materials and textures |
| `src/traffic.js` | Other cars |
| `src/signals.js` | Traffic light timing, red-light and wrong-side detection |
| `src/signalView.js` | Draws the traffic lights |
| `src/pedestrians.js`, `src/pedestrianView.js` | People on foot: behaviour, and drawing |
| `src/props.js` | Breakable street furniture |
| `src/effects.js` | Particles, skid marks, falling debris |
| `src/weather.js` | Time of day and rain |
| `src/rides.js` | The ride flow, incident tallies, fines |
| `src/chat.js` | Rider conversations: spoken through the Pi, or written replies on the buttons |
| `src/scoring.js` | Ratings, fares, fines, repair costs |
| `src/hud.js` | HUD panels, minimap, city map |
| `src/audio.js` | All sound, synthesised in the browser |
| `src/input.js` | Every control goes through here |
| `src/pi.js` | The link to the Pi controller |
| `test/` | Tests for layout, routing, scoring, driving, traffic, signals, pedestrians |

The files with no rendering code (`layout`, `scoring`, `car`, `traffic`, `signals`, `pedestrians`)
are the ones with tests. Everything visual was checked by eye in the browser.

## Connecting the Pi

The Pi reads the controller and streams it to the game over Wi-Fi. The keyboard keeps working
alongside it.

**On the Pi** (`Final Project/controller/bridge.py`, copied to `~/taxi-controller/` on the Pi):

```bash
cd ~/taxi-controller
~/Interactive-Lab-Hub/"Lab 4"/.venv/bin/python bridge.py
```

Leave the joystick untouched while it starts: it reads the resting position then. `--test` prints
what the controls read instead, for checking directions (`FLIP_X`, `FLIP_Y`, `SWAP_XY` at the top
of the file fix them). Standard library only, plus the SparkFun Qwiic packages in the Lab 4 venv.

**In the game:** open http://localhost:5173/?pi=10.56.129.250 (the Pi's address). It is remembered,
so later reloads reconnect by themselves; `?pi=off` forgets it. "Controller connected" shows on
screen, and if the Pi drops out the taxi lets go of the controls and the game keeps reconnecting.

| Part | Address | Does |
|---|---|---|
| Qwiic Joystick | 0x20 | Steer and drive. Click for nitro. |
| Green Qwiic Button | 0x6F | Accept a ride, continue past the rating card. Its LED pulses while a request waits and stays lit on the rating card. |
| Red Qwiic Button | 0x5B | Decline a request. Hold it for a second to cancel a ride. Its LED pulses while a request waits. |
| Accelerometer (LSM6DS3 family) | 0x6A | Tilt steering: roll the controller like a wheel to steer, tip it forward to drive and back to brake. |

**The control switch.** While the taxi is out driving, the controls swap at random, every 15 to 40
seconds of driving (`SWITCH_SECONDS` in `bridge.py`), between the joystick and tilting the whole
controller. Only the mode that is on drives the taxi. Each swap flashes TILT! or STICK! across the
controller's screen, and in the game a full-screen red warning flashes with an alarm. A red badge in
the game's top-right corner always says which is on (it pulses during tilt); the bridge sends
`{"steering": ...}` on connect and on every change, and the controller's screen top right says the same. The clock
stops while a rider gets in or out, on the rating card and when paused, and every game starts on the
joystick. In tilt, held flat the taxi goes straight and stops (the accelerometer has to sit level in
the case). If tilting goes the wrong way, run
`bridge.py --test` (roll should rise tipping the right side down, pitch tipping the far edge down) and
change `TILT_RIGHT` / `TILT_FORWARD` in `bridge.py`; `STEER_DEGREES` and `DRIVE_DEGREES` set how far
to tilt for full lock and full throttle.

With only one button connected, that button does both jobs: tap to accept, hold to decline or cancel.
Two Qwiic Buttons both ship at 0x6F, so the red one was moved to 0x5B (only it connected, then
`QwiicButton(0x6F).set_I2C_address(0x5B)`; the change is stored on the button).
Restart the bridge after changing the wiring: `bash ~/taxi-controller/restart.sh`.

**The controller's screen** (the Mini PiTFT on the Pi) works like a taxi meter: earnings, rating and
clock on top, then FOR HIRE, the ride request with its fare, who to pick up, the trip timer against
par with a comfort bar (HIRED), and the rating with the pay. With no game connected it shows the
address to put after `?pi=`. The game sends its state a few times a second (`meterState()` in
`src/main.js`); `controller/meter.py` draws it, and `python meter.py` writes a preview of every screen.
It replaces the course's `piscreen` start-up service, which has to be off:
`sudo systemctl disable --now piscreen`.

The bridge starts even if the joystick or a button is unplugged, and keeps looking for them every
two seconds, so a loose cable never takes the screen down.

Browsers only start sound after a click or key on the page, so if the Pi's button starts the
game, the sound comes on at the first click or key press.

**Adding controls.** Every control goes through two functions in `src/input.js`; the bridge's
messages call them via `src/pi.js`.

```js
input.axis('steer', v)        // -1 (full left) to 1 (full right): joystick X
input.axis('drive', v)        // -1 (brake, reverse) to 1 (accelerate): joystick Y
input.button('accept', true)  // then false on release. Names: accept, decline, cancel, nitro,
                              // handbrake, horn, reply1, reply2, reply3, map, camera, time, weather
```

**Voice.** With the controller connected and wired earbuds (USB-C EarPods on a USB-A adapter) as
the Pi's default mic and speaker, riders talk. `controller/voice.py`, run by the bridge:

1. The game posts the rider's question to `/ask`. Piper says it in the earbuds, in one of two voices
   (`en_US-lessac-medium` for women, `en_US-ryan-medium` for men) at the rider's own pace.
2. The Pi listens until the driver stops talking (0.9 s of quiet), or gives up after 6 s of silence.
3. faster-whisper (`tiny.en`) writes the answer down.
4. Qwen (`qwen3.5:0.8b` in Ollama) scores it 1 to 5. It is shown that line's three scripted replies
   with their scores as worked examples first: from a bare description the model scored badly.
5. A second Qwen call writes the rider's comeback in character, in the mood the score gives.

From the end of the driver's sentence to the comeback takes 3 to 4 s. It is voice first: the chat
card shows only "Answer out loud", then "Listening..." and what was heard. If the Pi hears nothing
(6 s of quiet, or speech Whisper cannot make out), or the controller drops, two written replies
appear on green and red with 8 s to pick one. Without the Pi, or before its models load (about
30 s after it starts), the written replies show straight away. Every other rider line (comments on
the driving, comebacks) is spoken through `/say` too.

`Chat` keeps four methods for the rest of the game:

| Method | When the game calls it |
|---|---|
| `start(rider)` | The rider gets in |
| `update(dt)` | Every frame during the trip |
| `react(kind)` | The driver did something: `crash`, `bump`, `redLight`, `wrongSide`, `sidewalk`, `skid`, `pedestrianHit`, `pedestrianScare`, `prop`, `nitro` |
| `stop()` | The trip ends. Returns the list of reply scores, each 1 to 5 |

Setting up the Pi for the voice: in the Lab 4 venv, `pip install "faster-whisper~=1.2" "piper-tts~=1.8"`,
then in `~/taxi-controller/voices` run `python -m piper.download_voices en_US-lessac-medium en_US-ryan-medium --data-dir .`,
and `ollama pull qwen3.5:0.8b`. Power the Pi from a proper 5 V supply: on a laptop's USB port it
lost power while loading the models, and the files it had just written came back empty.

Browsers only start audio after a click or key press, so the first "Go online" has to come from
one of those, not from a network message.

## Not done yet

- The rotary encoder and proximity sensor are not connected.
- The rotary encoder as a radio dial. There is no radio yet.
- The servo star gauge and the proximity sensor. Neither is connected.
- Roads are a square grid: no curves, hills or bridges.
- Pedestrians do not dodge. They rely on you to stop.
- Tested in one desktop browser on a Mac. Not tested on the Pi's browser or on a phone.
