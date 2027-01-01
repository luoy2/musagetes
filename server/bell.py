"""Whoever listens for what the person says stays at the door, and is called when there is something: nobody has to ask again to hear it. In this process alone. A bell that is missed costs nothing but time, for everybody asks again all the same."""
import random, threading, time
MOST, ALL = 60, 400                                # so many may stay for one person, and for all together: each holds a thread. The others ask as before
PACE = 40                                          # one person's are let go over as many seconds as this goes into their number: all at once they would wait for each other at the database
DOOR, DUE, STAY, over = threading.Condition(), {}, {}, False
def ring(person, s=0):
    """There is something for this person's sessions, in s seconds."""
    with DOOR: now = time.monotonic(); DUE[person] = [t for t in DUE.get(person, ()) if t > now - 60] + [now + s]; DOOR.notify_all()
def stay(person, since, s):
    """True: it rang after `since`, which is before the caller looked. False: the time is over. None: there is no room, and nobody waited."""
    global DUE
    with DOOR:
        if over or STAY.get(person, 0) >= MOST or sum(STAY.values()) >= ALL: return None
        STAY[person] = STAY.get(person, 0) + 1; end = time.monotonic() + s
        try:
            while not over and (now := time.monotonic()) < end:
                if (t := min((t for t in DUE.get(person, ()) if t > since), default=end)) <= now: break
                DOOR.wait(min(t, end) - now)
            else: return False
            pause = random.random() * STAY[person] / PACE
        finally:
            STAY[person] -= 1; STAY[person] or STAY.pop(person)
            for p in [p for p, ts in DUE.items() if max(ts) < time.monotonic() - 60]: del DUE[p]
    time.sleep(pause); return True
def close():
    """This process ends: whoever stays is sent away with the answer that there is nothing yet, and asks the next one."""
    global over
    with DOOR: over = True; DOOR.notify_all()
