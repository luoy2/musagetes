# Your own speech program

Musagetes can hand the sound to a program of yours instead of a speech service: a model on this computer, or a client of something in your own network. The program reads sound and writes lines. Nothing in Musagetes has to be changed for it. This page is the whole protocol, version 1.

    "speech": { "vendor": "command", "command": ["/opt/speech/filter", "--live"], "rate": 16000, "pace": 1, "env": ["SPEECH_TOKEN"] }

| Setting | |
|---|---|
| `command` | The program and its arguments, as a list. It is started as it stands, without a shell. Give the whole path. |
| `rate` | Samples in a second of the sound it wants, 8000 to 48000. Without it 16000. |
| `pace` | How many times faster than it was spoken the program gets through sound. Without it 1. How long it may take is reckoned from this. |
| `env` | Names of the environment variables it may see. |

`ssh`, `url`, `model`, `stream` and `resource` belong to the speech services and are refused beside `command`. A key command is not needed: how the program signs in somewhere is its own business.

In a container the program has to be there too: mount it, and what it needs, in `compose.override.yaml`. A variable that `env` names has to be handed over there as well, for example with `environment: { SPEECH_TOKEN: "${SPEECH_TOKEN}" }` under `services: musagetes:` and its value in `.env`. One that is missing is passed over without a word. The check is then `docker compose exec musagetes musagetes speech-check`.

Check it with

    musagetes speech-check
    musagetes speech-check recording.m4a

It runs the program with the settings of this computer and says line by line what does not keep to this page. It ends with 0 when all is right and with 1 otherwise. What the program writes to stderr is shown. The first one uses a made-up hum, so perhaps no sentence comes; the second one prints what was understood. Whether that is right only you can say.

## What it gets

On stdin first one line of JSON:

    {"protocol": 1, "rate": 16000, "words": ["Musagetes", "PostgreSQL"], "most": 1}

- `protocol`: the version. A program that does not know the number says so in an `error` and ends.
- `rate`: as in the settings.
- `words`: terms from the page that is talked about, as a help in recognizing them. It may be empty.
- `pace` or `most`, one of the two, with the number from the settings. `pace`: a finished recording, all of it at once. `most`: the sound comes while somebody speaks, with pauses of any length. If much has piled up, `most` says how many times faster than speech you should pass it on at most, in case something behind you minds.

There may be other fields later: pass over what you do not know.

After the line break comes the sound until stdin ends: one channel, signed 16 bit, little endian, no header. The end of stdin is the end of the recording. There may be no sound at all.

One program is started for each recording, and up to four at once for the passages of it that are listened to a second time. If loading a model takes long, keep the model in a server of your own and let the program only talk to that.

## What it says

On stdout one JSON object in each line, in UTF-8, written out at once and not kept in a buffer. Nothing else may come there; messages go to stderr.

    {"utterances": [{"start": 0.4, "end": 1.9, "text": "Make the title", "definite": false}]}
    {"utterances": [{"start": 0.4, "end": 2.6, "text": "Make the title shorter.", "definite": true}]}
    {"fed": true}
    {"utterances": [{"start": 0.4, "end": 2.6, "text": "Make the title shorter.", "definite": true}], "last": true}

**`utterances`** are all sentences so far, from the first one on, in the order in which they were spoken. Write the line whenever something changes. An empty list is right when nobody spoke.

| Field | |
|---|---|
| `start`, `end` | Seconds from the beginning of the sound this program got: `0 <= start <= end`, and not after the end of the sound. The place in the report depends on them. |
| `text` | What was said, with its punctuation. |
| `definite` | `true` when the sentence is finished. |
| `words` | May be left out: `[[start, end, text], …]`, when each word was spoken, in the same seconds. Together they are the text; punctuation may be missing. With them a sentence is put at the right passage more exactly. While the sound comes, a finished sentence needs them only once. With `pace` only the last line is used, so there give them in that one. |

**Finished stays finished.** A sentence counts as finished when it and all before it are `definite`. From then on its `start`, `end` and `text` stay as they are in every later line, and nothing comes in before it. It has been written down and is not looked at again. What is not finished may change or go away.

**`"last": true`** stands in the last line, together with all `utterances`. Write it only after stdin has ended. All sentences in it count as finished. Then the program ends with exit code 0.

**`{"fed": true}`** may be left out. It says that all the sound has been dealt with and only the last words are missing: from then on there are 12 seconds until the program has written its last line and ended. Without it there are 60 seconds and about the length of the recording divided by `pace`, from the end of the sound on. For a finished recording it is 60 seconds and twice its length divided by `pace`, `fed` or not.

**`{"error": "…"}`** in place of a last line says that it did not work. The text stands with the recording, its first 200 signs, and is not in the log, since it may repeat what somebody said. The log says only that the speech command gave an error.

A line may be 8 MB long. Other fields are passed over.

## When something is wrong

The program is stopped at the first line that is no such object, that has a field of the wrong kind, or that changes a finished sentence, and also when it ends without a last line or with another exit code than 0. With `pace` its lines are looked at only when it has ended. Whether the order, the end of the sound and the `words` are right, only `musagetes speech-check` looks. What the program said since it was started is dropped; a little later it is started again and gets the same sound once more, its seconds from 0. After three failures the recording waits until the person tries again. A passage that is listened to a second time, with `pace`, is not tried again: the person sees that it was not understood.

The log then has one of our reasons, `the speech command: a line is too long` for example, or the exit code. It never has anything that the program wrote, and its stderr is not kept.

## How it is started and stopped

It sees `PATH`, `HOME`, `LANG`, `LC_ALL`, `TMPDIR` and what `env` names, and none of the other variables of the service, among which are its passwords. A name in `env` that begins with `MUSAGETES_` is refused. This keeps secrets from getting out by accident. It is no wall: the program runs as the same user as the service and can read the same files.

It gets a process group of its own. To stop it, stdin is closed and the group gets SIGTERM; after two seconds SIGKILL. That happens when a recording is thrown away or the service ends, and it is no error. When a recording is thrown away, a passage that is listened to a second time is finished first. When the service ends, whatever still runs after three seconds gets SIGTERM, and SIGKILL one second later. When the program itself ends, whatever it started and left behind in its group is stopped as well: do not put anything into the background there that should stay. What leaves the group is not found; if it holds the output open, the service takes the program for still running. A program that stays after its last line is stopped after five seconds and its sentences count. With `pace` it is stopped only when its time is over, and they do not count.

## A small one

It finds the passages in which something is to be heard and leaves the recognizing to you. As it is, it keeps to the protocol.

```python
#!/usr/bin/env python3
import array, json, sys

def recognize(sound, rate, words):                      # yours: bytes of sound in, text out
    return f"{len(sound) / 2 / rate:.1f} seconds of speech."

def say(**line):
    print(json.dumps(line), flush=True)

source = sys.stdin.buffer
first = json.loads(source.readline())
if first["protocol"] != 1:
    say(error=f"protocol {first['protocol']} is not known here")
    sys.exit()
rate, done, sound, start, end, now = first["rate"], [], b"", 0, 0, 0

def finish():
    global sound
    done.append({"start": start, "end": end, "text": recognize(sound, rate, first["words"]), "definite": True})
    sound = b""
    say(utterances=done)

while piece := source.read(rate // 10 * 2):             # a tenth of a second
    loud = max(map(abs, array.array("h", piece))) > 1000
    if loud and not sound:
        start = now
    now += len(piece) / 2 / rate
    if loud:
        end = now
    if loud or sound:
        sound += piece
    if sound and now - end > 0.5:                       # a pause ends a sentence
        finish()
if sound:
    finish()
say(utterances=done, last=True)
```

## Later versions

The number goes up only when a program that keeps to this page would no longer work. New fields that can be passed over come without a new number.
