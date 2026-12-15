"""Rider voices for Five Star Taxi, run by the bridge on the Raspberry Pi.

The rider speaks in the earbuds (Piper), then the Pi listens for the driver's spoken answer
through the earbuds' mic and writes it down (faster-whisper). Qwen (Ollama) then scores it from
1 (rude) to 5 (kind), shown the game's three scripted replies to that line with their scores as
examples (a tiny model judges far better from examples than from a description), and writes the
rider's comeback in a second call. The game shows and speaks the comeback.

Sound goes through PipeWire's default source and sink (parecord / paplay), so whatever headset
is the default is used. Needs faster-whisper and piper-tts (in the Lab 4 venv), the voices in
./voices, and Ollama with QWEN pulled.

    python voice.py "Some words"     speak them, then listen, transcribe and judge once (a check)
"""
import json
import math
import queue
import random
import re
import subprocess
import sys
import threading
import time
import urllib.request
from array import array
from pathlib import Path

VOICES = {'f': 'en_US-lessac-medium', 'm': 'en_US-ryan-medium'}
VOICE_DIR = Path(__file__).with_name('voices')
QWEN = 'qwen3.5:0.8b'           # qwen3:0.6b scored nearly at random in tests; this got 7 of 8
OLLAMA = 'http://localhost:11434/api/chat'

RATE = 16000                   # what Whisper wants
CHUNK = RATE // 20             # 50 ms of samples per loudness reading
WAIT_FOR_SPEECH = 6.0          # seconds of quiet before the driver counts as saying nothing
LONGEST = 10.0                 # seconds of answer at most
END_PAUSE = 0.9                # seconds of quiet that end the answer
FLOOR_DB = -46                 # speech must be at least this loud (dBFS)...
ABOVE_NOISE_DB = 10            # ...and this far above the room's noise


def loudness(samples):
    """dBFS of a run of 16-bit samples."""
    if not samples:
        return -100.0
    rms = math.sqrt(sum(s * s for s in samples) / len(samples))
    return 20 * math.log10(max(rms, 1) / 32768)


class Endpointer:
    """Decides, one 50 ms loudness reading at a time, when the driver started and stopped talking."""

    def __init__(self, noise_db):
        self.threshold = max(FLOOR_DB, noise_db + ABOVE_NOISE_DB)
        self.loud_run = 0          # readings in a row above the threshold
        self.started = None        # time (s) speech started
        self.quiet = 0.0           # seconds of quiet since the last loud reading
        self.t = 0.0

    def feed(self, db, seconds=CHUNK / RATE):
        """Returns 'wait', 'talking', 'done' (an answer ended) or 'silent' (no answer came)."""
        self.t += seconds
        if db >= self.threshold:
            self.loud_run += 1
            self.quiet = 0.0
            if self.started is None and self.loud_run >= 2:     # two readings, so a click is not speech
                self.started = self.t
        else:
            self.loud_run = 0
            self.quiet += seconds
        if self.started is None:
            return 'silent' if self.t >= WAIT_FOR_SPEECH else 'wait'
        if self.quiet >= END_PAUSE or self.t - self.started >= LONGEST:
            return 'done'
        return 'talking'


SCORE_RULES = ('You rate how a taxi driver answered a passenger, from 1 to 5. 1 = rude, insulting or '
               'dismissive. 3 = short, flat or neutral. 5 = warm, friendly and helpful. Reply with the number only.')
MOODS = {5: 'pleased and warm', 4: 'fairly pleased', 3: 'unimpressed', 2: 'a bit offended', 1: 'offended and annoyed'}
COMEBACK = ('You are {name}, {persona}, in a taxi. You asked the driver: "{question}" The driver said: "{answer}" '
            'You feel {mood}. Say one short line back to the driver, at most 10 words, responding to what they '
            'actually said. Something like: "{example}". Reply with the line only.')


def score_of(text):
    """Qwen's reply -> the score 1..5 in it, or None."""
    m = re.search(r'[1-5]', text)
    return int(m.group()) if m else None


def line_of(text):
    """Qwen's comeback, tidied: first line, no emoji or wrapping quotes, at most 140 characters. None if empty."""
    line = next((l for l in text.strip().splitlines() if l.strip()), '')
    line = re.sub(r"[^\w\s.,!?;:'’\"“”()-]", '', line)            # emoji and symbols: Piper would read them out
    line = ' '.join(line.split()).strip('"\'“” ')[:140]
    return line or None


def scoring_messages(question, answer, examples):
    """The chat for scoring: the rules, the scripted replies as solved examples (in random order), then the answer."""
    turn = lambda a: {'role': 'user', 'content': f'Passenger: "{question}"\nDriver: "{a}"'}
    messages = [{'role': 'system', 'content': SCORE_RULES}]
    for reply, score, _ in random.sample(examples, len(examples)):
        messages += [turn(reply), {'role': 'assistant', 'content': str(score)}]
    return messages + [turn(answer)]


class Voice:
    def __init__(self, send):
        self.send = send           # puts a message on the game's event stream
        self.jobs = queue.Queue()
        self.generation = 0        # hush() bumps it: older jobs and an answer under way are dropped
        self.process = None        # the paplay / parecord running now, so hush() can stop it
        self.ready = False

    # ---- called from the web server's threads
    def say(self, text, voice='f', pace=1.0, cut=False):
        if cut:
            self.hush()
        self.jobs.put((self.generation, 'say', dict(text=text, voice=voice, pace=pace)))

    def ask(self, id, text, voice='f', pace=1.0, name='the rider', persona='a passenger', examples=()):
        """examples: the scripted replies to this line, [[reply, score, rider's reaction], ...]"""
        examples = [(str(r), int(sc), str(re_)) for r, sc, re_ in examples][:3]
        self.jobs.put((self.generation, 'ask', dict(id=id, text=text, voice=voice, pace=pace, name=name,
                                                     persona=persona, examples=examples)))

    def hush(self):
        self.generation += 1
        process = self.process
        if process:
            process.kill()

    # ---- the worker thread
    def load(self):
        from faster_whisper import WhisperModel
        from piper_tts import PiperVoice, SynthesisConfig
        self.config = SynthesisConfig
        self.voices = {k: PiperVoice.load(VOICE_DIR / f'{name}.onnx') for k, name in VOICES.items()}
        self.whisper = WhisperModel('tiny.en', device='cpu', compute_type='int8')
        # loads Qwen now, not on the first answer: over 30 s from the SD card just after a boot. The first
        # try can fail just after a boot too (Ollama failed a load when the clock jumped as it synced).
        for attempt in range(3):
            try:
                self.qwen([{'role': 'user', 'content': 'Say OK.'}], 3, timeout=180)
                break
            except OSError as e:
                if attempt == 2:
                    raise
                print('Qwen warm-up failed, trying again:', e, file=sys.stderr)
                time.sleep(10)

    def run(self):
        try:
            self.load()
        except Exception as e:                           # missing packages, voices or Ollama: no voice
            print('No voice:', e, file=sys.stderr)
            return
        self.ready = True
        self.send({'voice': {'ready': True}})
        print('Voice ready.')
        while True:
            generation, kind, job = self.jobs.get()
            if generation != self.generation:
                continue
            try:
                if kind == 'say':
                    self.speak(job['text'], job['voice'], job['pace'])
                else:
                    self.answer(generation, job)
            except Exception as e:                       # one bad line must not end the voice
                print('voice:', e, file=sys.stderr)

    def speak(self, text, voice, pace):
        """Say text in the earbuds; returns when it is said (or hushed)."""
        piper = self.voices.get(voice, self.voices['f'])
        rate = piper.config.sample_rate
        self.process = subprocess.Popen(['paplay', '--raw', f'--rate={rate}', '--format=s16le', '--channels=1'],
                                        stdin=subprocess.PIPE)
        try:
            for chunk in piper.synthesize(text, self.config(length_scale=pace)):
                self.process.stdin.write(chunk.audio_int16_bytes)
            self.process.stdin.close()
            self.process.wait()
        except (BrokenPipeError, OSError):                # hushed mid-line
            pass
        finally:
            self.process = None

    def listen(self, generation):
        """Record the driver's answer. Returns 16 kHz 16-bit samples, or None for no answer (or hushed)."""
        self.process = record = subprocess.Popen(
            ['parecord', '--raw', f'--rate={RATE}', '--format=s16le', '--channels=1', '--latency-msec=50'],
            stdout=subprocess.PIPE)
        heard = array('h')
        try:
            noise = []
            for _ in range(6):                           # 0.3 s of the room before the driver starts
                block = record.stdout.read(CHUNK * 2)
                noise.append(loudness(array('h', block)))
                heard.frombytes(block)
            ends = Endpointer(sorted(noise)[len(noise) // 2])
            while generation == self.generation:
                block = record.stdout.read(CHUNK * 2)
                if len(block) < CHUNK * 2:
                    return None                          # the recorder stopped: hushed
                samples = array('h', block)
                heard.extend(samples)
                state = ends.feed(loudness(samples))
                if state == 'silent':
                    return None
                if state == 'done':
                    return heard
            return None
        finally:
            record.kill()
            self.process = None

    def transcribe(self, samples):
        import numpy as np
        audio = np.frombuffer(samples.tobytes(), np.int16).astype(np.float32) / 32768
        segments, _ = self.whisper.transcribe(audio, beam_size=1, language='en')
        return ' '.join(s.text.strip() for s in segments).strip()

    def qwen(self, messages, tokens, temperature=0.0, timeout=20):
        body = json.dumps({
            'model': QWEN, 'stream': False, 'think': False, 'messages': messages,
            'options': {'temperature': temperature, 'num_predict': tokens},
            'keep_alive': -1,                            # stay loaded: reloading takes ~30 s
        }).encode()
        with urllib.request.urlopen(urllib.request.Request(OLLAMA, body), timeout=timeout) as r:
            return json.load(r)['message']['content']

    def answer(self, generation, job):
        """Ask the question out loud, listen, and send the game what was heard and how it went."""
        id = job['id']
        self.speak(job['text'], job['voice'], job['pace'])
        if generation != self.generation:
            return
        time.sleep(0.15)                                 # let the last of the rider's voice die away
        self.send({'voice': {'id': id, 'state': 'listening'}})
        samples = self.listen(generation)
        text = self.transcribe(samples) if samples else ''
        if generation != self.generation:
            return
        if not text:
            self.send({'voice': {'id': id, 'heard': ''}})
            return
        self.send({'voice': {'id': id, 'state': 'thinking', 'heard': text}})
        examples = job['examples'] or [('Sure.', 3, 'Okay.')]
        score, reply = 3, None
        try:
            score = score_of(self.qwen(scoring_messages(job['text'], text, examples), 3)) or 3
            if generation != self.generation:
                return
            closest = min(examples, key=lambda e: abs(e[1] - score))
            reply = line_of(self.qwen([{'role': 'user', 'content': COMEBACK.format(
                name=job['name'], persona=job['persona'], question=job['text'], answer=text,
                mood=MOODS[score], example=closest[2])}], 30, 0.7)) or closest[2]
        except OSError as e:                             # Ollama down or too slow
            print('qwen:', e, file=sys.stderr)
        reply = reply or min(examples, key=lambda e: abs(e[1] - score))[2]
        if generation == self.generation:
            self.send({'voice': {'id': id, 'heard': text, 'score': score, 'reaction': reply}})
        print(f'heard {text!a} -> {score} {reply!a}')    # !a: ASCII only, so the log can never fail


if __name__ == '__main__':
    voice = Voice(lambda m: print(m))
    voice.load()
    voice.ready = True
    voice.answer(0, dict(id=1, text=' '.join(sys.argv[1:]) or 'Do you like driving in this city?',
                         voice='f', pace=1.0, name='Maya', persona='a stressed student late for an exam',
                         examples=[('Love it. I know every shortcut.', 5, "That's what I like to hear!"),
                                   ("It's a job.", 3, 'Fair enough.'),
                                   ('Not with passengers who talk this much.', 1, '...Noted.')]))
