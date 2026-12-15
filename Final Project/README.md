# Five Star Taxi

A taxi-driving game played with a handheld controller that you also talk to. You pick up riders
in a small 3D city, drive them across town, and answer their questions out loud through the
earbuds plugged into the controller. At the end of each ride the rider rates you out of five
stars, based on how fast and safely you drove, whether you obeyed the road rules, and how the
conversation went. While you drive, the controller swaps at random between steering with the
joystick and steering by tilting the whole controller.

![A player holding the controller in front of the laptop](documentation/player_with_controller_at_laptop.png)

Final Controller:
<img width="4032" height="3024" alt="IMG_7157" src="https://github.com/user-attachments/assets/289ed5a7-d89a-4597-a21b-5fda5951e68e" />

> link (deliverable 5).

## How you play

1. **Tutorial.** A new player presses Start and steps through eight short pages with the green
   (next) and red (back) buttons.
2. **Take a ride.** A ride request appears. Green accepts it and red declines it.
3. **Drive.** Follow the route on the minimap to the pickup, then to the drop-off. Steer with the
   joystick. Every 15 to 40 seconds the controls swap without warning to tilt steering: roll the
   controller like a wheel to steer, tip it forward to drive and back to brake. A full-screen
   warning and an alarm mark each swap, and a red badge in the corner always shows which mode is on.
4. **Talk.** The rider asks you questions in the earbuds. You answer out loud, and the rider
   reacts to what you said. If the Pi hears nothing, two written replies appear and you choose
   one with green or red.
5. **Get rated.** Speed, safety, road rules and conversation each get 1 to 5 stars. Running red
   lights, hitting things and taxi repairs cost money. A shift ends after 3 rides or 3 minutes.
   Hold green for 3 seconds to end a shift early.

## Parts

| Part | Job |
|---|---|
| Raspberry Pi 5 | Runs the controller software and the voice models |
| Adafruit Mini PiTFT (240 × 135) | The controller's screen, drawn as a taxi meter |
| SparkFun Qwiic Joystick (I2C 0x20) | Steering and throttle. Click it for nitro |
| 2 × SparkFun Qwiic Button, green (0x6F) and red (0x5B) | Accept and decline. The LEDs pulse while a ride request waits |
| LSM6DS3TR-C accelerometer (0x6A) | Tilt steering |
| USB-C EarPods on a USB-C-to-A adapter | The rider's voice and the player's microphone |
| 5 V wall power supply | The Pi browns out on a laptop USB port |
| 3D-printed case (PLA, Bambu X1 Carbon) | Holds everything. See [case/](case/) |
| Laptop or iPad | Shows the game in a web browser |

## How it works

![Architecture: the Pi controller streams events to the browser game over Wi-Fi](documentation/five_star_taxi_architecture.png)

The work is split in two. The Pi handles everything physical: it reads the controls 60 times a
second, draws the meter, lights the buttons, and runs the voice. The browser runs the game. They
talk over Wi-Fi in two directions:

- **Pi to game:** a stream of events (server-sent events on port 8765): stick and tilt values,
  button presses, which steering mode is on, and what the rider heard and how they scored it.
- **Game to Pi:** small HTTP POST commands: `/led`, `/meter` (what the controller's screen shows),
  `/say` (speak a line), `/ask` (ask a question and listen for the answer), and `/hush`.

**The voice loop.** For each question, `controller/voice.py` does four things:

1. Piper speaks the question in one of two voices.
2. It listens until the player stops talking.
3. faster-whisper (`tiny.en`) writes the answer down.
4. A small local LLM, Qwen 3.5 0.8B running in Ollama, scores the answer 1 to 5. A second call
   writes the rider's comeback in character.

It all runs on the Pi with no cloud services. From the end of the player's sentence to the
rider's reply takes 3 to 4 seconds.

## What's in this folder

| Folder | What |
|---|---|
| [game/](game/) | The browser game (Three.js, no build step). Its [README](game/README.md) covers the controls, the scoring, and every setting |
| [controller/](controller/) | Runs on the Pi. `bridge.py` (hardware and HTTP server), `voice.py` (speech and scoring), `meter.py` (the screen), `restart.sh`, and the tests |
| [case/](case/) | The OpenSCAD case model, STLs, ready-to-print Bambu files, and the screw list. See its [README](case/README.md) |
| [concept.md](concept.md) | The original concept from November 9 |
| [documentation/](documentation/) | Diagrams and photos |

## Rebuild it

**1. Print and assemble the case.** Print `case/print/case3.gcode.3mf` on a Bambu X1 Carbon
(2 h 15 min, 98 g PLA). [case/README.md](case/README.md) has the screw list and the separate
lid and tub prints. Chain the joystick, both buttons and the accelerometer on the Qwiic cable to
the Pi. Two Qwiic Buttons both ship at address 0x6F, so move the red one to 0x5B first: connect it
alone and run `QwiicButton(0x6F).set_I2C_address(0x5B)`.

**2. Set up the Pi.** This uses the course's Lab 4 virtual environment, which already has the
SparkFun Qwiic packages, Pillow, smbus2 and `adafruit-circuitpython-rgb-display`.

```bash
mkdir -p ~/taxi-controller/voices
# copy controller/*.py and controller/restart.sh from this folder into ~/taxi-controller/
~/Interactive-Lab-Hub/"Lab 4"/.venv/bin/pip install "faster-whisper~=1.2" "piper-tts~=1.8"
cd ~/taxi-controller/voices
~/Interactive-Lab-Hub/"Lab 4"/.venv/bin/python -m piper.download_voices en_US-lessac-medium en_US-ryan-medium --data-dir .
ollama pull qwen3.5:0.8b
sudo systemctl disable --now piscreen   # the bridge draws the screen instead
```

Plug in the EarPods and make them the default microphone and speaker. Then start the bridge, and
add the same command to `crontab -e` so it starts at boot:

```bash
bash ~/taxi-controller/restart.sh
# crontab line:  @reboot sleep 15 && bash $HOME/taxi-controller/restart.sh
```

`python bridge.py --test` prints what the controls read, for checking the stick and tilt directions.

**3. Run the game** on the laptop. Python 3 is all you need:

```bash
cd "Final Project/game"
python3 serve.py 5173 0.0.0.0
```

Open `http://localhost:5173/?pi=<the Pi's address>`. The controller's screen shows the address
while no game is connected. For an iPad on the same network, use the laptop's address instead of
`localhost`, and tap once so the sound turns on.

**4. Tests.** `node --test` in `game/` (25 tests) and `python3 -m unittest discover -s controller` (22 tests).

## Design process and iteration

The [concept](concept.md) called for a multimodal controller: a proximity sensor to start the
game, voice commands, a joystick, a rotary encoder and buttons, a webcam reading the player's
expressions, and a servo for physical feedback. The final design keeps the joystick, the buttons
and voice, and adds tilt. Instead of giving voice commands to a character, the player talks with the
passenger.

Timeline, from the commit history:

| Date | Step |
|---|---|
| Nov 15–16 | The game: drivable city, rides, traffic, traffic lights, pedestrians, damage, day and night, rain |
| Nov 18 | The Pi controller drives the game. The second button arrives. The screen becomes a taxi meter. First case model |
| Nov 23–30 | Case printed and re-sliced: a brim stops the long tub's corners lifting. Tilt steering added, on a button at first |
| Dec 2–5 | Wider joystick hole so the cap can swivel. Accelerometer mounted in the lid. Tilt swaps become random, as a game mechanic. 3-ride shifts. Controller-only on-screen prompts |
| Dec 6 | Riders talk. Tutorial, steering badge, bigger swap warning, hold-to-quit. Voice first with button fallback. Sound fixed on the iPad |
| Dec 7 | Demo day fixes: the voice model's warm-up after a boot, and sound in the earbuds when the bridge starts at boot |

**Design Journey**:

A lot of failed 3D prints:
<img width="3024" height="4032" alt="IMG_7053" src="https://github.com/user-attachments/assets/f33924da-8ee7-4ed9-8260-765e87663381" />
<img width="4284" height="5712" alt="IMG_7016" src="https://github.com/user-attachments/assets/68b75beb-d472-41a9-8eae-5b3639ba69bb" />

Iteration of the case:
<img width="4284" height="5712" alt="IMG_7070" src="https://github.com/user-attachments/assets/2c2d8ec6-8a02-4e0a-8b3d-57bd19c6e63b" />
<img width="3024" height="4032" alt="IMG_7102" src="https://github.com/user-attachments/assets/569cc925-9b47-4853-847b-3deeb7222010" />
<img width="4284" height="5712" alt="IMG_7058" src="https://github.com/user-attachments/assets/2e1e1423-ec95-44f6-a981-b6727fa911e0" />


What changed after testing:

- **Microphone.** A mini USB mic caught no speech above the noise floor, even at full gain. Wired
  EarPods picked up speech about 22 dB above the noise, and they also put the rider's voice right in
  the player's ears.
- **Scoring answers.** `qwen3:0.6b` scored answers at random, and asking either model for a JSON
  reply made both call every answer "neutral". `qwen3.5:0.8b` got 7 of 8 test answers right once it
  was shown each line's three scripted replies with their scores as examples.
- **Voice or buttons.** At first the written replies showed alongside the voice. Now the voice
  comes first, and the buttons appear only if the Pi hears nothing, so players actually speak.
- **Tilt steering.** It began as a mode you switched with the red button. It became a random,
  sudden swap that the player has to react to. The warning was then made much bigger: a
  full-screen flash, an alarm, and a permanent red badge showing the current mode.
- **New players** now get a tutorial before the first shift, covering the controls, the swap,
  the road rules and fines, talking to riders, and how the rating works.
- **Power.** On a laptop USB port, the Pi lost power while loading the models, and files it had
  just written came back empty. It now runs from a wall supply.

**Design Iteration 1**:
<img width="705" height="566" alt="Screenshot 2026-12-10 at 6 19 06 PM" src="https://github.com/user-attachments/assets/197dc065-dde3-409c-a368-2c30c9925f3c" />

**Design Iteration 2**: 
<img width="723" height="558" alt="Screenshot 2026-12-10 at 6 19 20 PM" src="https://github.com/user-attachments/assets/fdfd6e4f-476c-446c-a5ec-05bec329c4ee" />

**Story Board**:
<img width="1536" height="1024" alt="image" src="https://github.com/user-attachments/assets/0dfe02c4-bef4-408f-9d7d-37da50d35ab1" />


**Verplank Diagram**:
<img width="1536" height="1024" alt="image" src="https://github.com/user-attachments/assets/0d4b3a5f-b0ec-48a8-91cc-61edf33fb9d0" />


## Testing with people
My initial test was with a friend in class. I had only the joystick and two buttons hooked up. The game was fully fleshed out, but the controller was still individual parts. 
- From this testing session, I saw how uncomfortable it was to use the joystick. This confirmed my belief that I needed a case for the controller to house all the parts. 

Then, my next test was with my neighbor. The case had been built and functional. This time I noticed how much I had to explain to him about the rules of the game. I had to tell him about the ride requests, the rules of the road, along with how to use the controls. 

Finally, I got more feedback from the functional checkoff. I was advised to add more interaction between the user and system. I decided to add an accelerometer to the controller, and add a twist of forcing players to switch their play style. This caused me to redesign the 3D printed case to include the new part. 

<img width="4284" height="5712" alt="IMG_6934" src="https://github.com/user-attachments/assets/4c5347b3-feaf-4701-ba19-a3905a5a4635" />

https://drive.google.com/file/d/13jRGErlRLk_RilyNpeNFMOkn5pjCjRwf/view?usp=sharing
https://drive.google.com/file/d/1_W4Il7MX03tzTAe6CHVfPGwR8CJv1pR8/view?usp=sharing
https://drive.google.com/file/d/1G9QDNNS_YMifors94XY3qko6lo1q7zdQ/view?usp=sharing
https://drive.google.com/file/d/17EbUWzzTx08laMDDT5A2C6smeHfa6-nH/view?usp=sharing
https://drive.google.com/file/d/1ao4GDSQxNh0VXya_ppOk5KDRgEIG8_T9/view?usp=sharing

## Reflections

I learned a great deal about electronics and interactive devices through this final project. I was able to pull all my learnings from the labs into one big project. I was very proud of myself for working on a lot of new things. I was happy to get all the components to fit inside a controller case, as it made it very clean.

Running AI on the device itself taught me a lot. Speech recognition, a text-to-speech voice and
a language model all run on the Pi with no internet, and I learned how much small models depend on
how you ask them. The first model I tried scored every answer at random. The one I kept only
scored well once I showed it example answers with their scores. I also learned to plan for the AI
failing: if the Pi doesn't hear an answer, the written replies appear, so the game never gets stuck.

The hardware taught me to test each part on its own before building it in. The first microphone
caught no speech at all, even at full gain, and wired earbuds fixed that and put the rider's voice
right in the player's ears. Power mattered too. On a laptop USB port the Pi lost power while
loading the models, and files it had just written came back empty. I hadn't expected a power
supply to break software.

Some of the best parts of the game came from changing my plan. Tilt steering started as a mode
you switched with a button, and it became a random swap the player has to react to, which made
the game more fun. Watching people play showed me what wasn't clear, which is why I added the
tutorial and made the swap warning much bigger.

What I wish I knew at the start:

- Test the microphone and the power supply first, before building anything that depends on them.
- Get a few test fittings of the 3D printed parts first, since the joystick hole didn't fit the joystick cap's movement
- The concept had more parts than I needed. Fewer parts that work well together made a better
  experience than adding every sensor.

## Team
Anirudha Hadagali (ah2495)

## Known limits

- **Not built from the concept:** the proximity sensor, rotary encoder, webcam and servo.
- **Voice:** a reply takes 3 to 4 seconds after the player stops talking. The small speech model
  can mishear short or quiet answers. If it can't make out any words, the written replies appear. After the Pi
  boots, the voice needs about 30 seconds to load. Until then riders use the written replies.
- **Sound:** only the rider's voice plays in the earbuds. Car and game sounds play from the
  laptop or iPad, and only after one click or tap on the page.
- **Heat:** the Pi has no heatsink. Running the voice model it reaches about 69 °C and slows down
  a little.
- **Wi-Fi:** the controller and the screen must be on the same network, and the Pi only joins
  networks it has been set up for. On a new network it needs a keyboard and monitor first, or a
  phone hotspot it already knows.
- **The city:** the roads are a square grid with no curves or hills, and pedestrians don't step
  out of the way.
