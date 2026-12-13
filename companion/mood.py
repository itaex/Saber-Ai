"""Saber's status / mood: one small state machine shared by the main window and the desktop pet.

It only watches what the app already does (busy, listening, replies, failures, how long since you
talked to her) and picks a mood + animation. Nothing here talks to the model.

Moods (animation in brackets):
  FOCUSED (typing) · THINKING (thinking) · LISTENING (reading)
  PLEASED (celebrate) · SURPRISED (surprised) · CONFUSED (confused) · HELLO (wave)   <- short reactions
  CALM (idle) · HAPPY (idle, cheerful fidgets) · BORED (idle, fidgets) · GRUMPY (idle, cross fidgets)
  SLEEPY / TIRED (sleep) · WAKING (wake)

Stats (0-100, saved between runs) drift over time and go back up when you talk to her:
  HAPPY  falls slowly while she's ignored; talking, thanks and gentle pokes raise it.
  ENERGY drains while she's awake (faster at night), refills while she sleeps.
  BORED  climbs while she's ignored; talking drops it.
  ANGER  spikes when she's poked too much, thrown or woken; fades on its own and with kind words.
Timings and how fast stats move are set in T-SETTINGS (the clock on her panel).
"""
from .user import USER_NAME, USER_AR, DISCORD_NAME
import random
import re
import time

NIGHT = range(0, 6)        # 00:00-05:59: she gets tired faster (if night mode is on)
TIMING_DEFAULTS = {'bored_after': 120, 'sleep_after': 300, 'night_sleepy': True, 'stat_speed': 1.0,
                   'self_wake': True, 'feeling_rate': 'normal', 'sleep_for': 600}
STATS = ('happy', 'energy', 'bored', 'anger')
STAT_DEFAULTS = {'happy': 70.0, 'energy': 80.0, 'bored': 10.0, 'anger': 0.0}


def timing(settings):
    value = dict(TIMING_DEFAULTS)
    value.update({k: v for k, v in (settings.get('mood_timing') or {}).items() if k in TIMING_DEFAULTS})
    return value

LABELS = {
    'focused': ('FOCUSED', 'مركّزة'), 'thinking': ('THINKING', 'تفكّر'), 'listening': ('LISTENING', 'تسمع'),
    'pleased': ('PLEASED', 'مبسوطة'), 'surprised': ('SURPRISED', 'متفاجئة'), 'confused': ('CONFUSED', 'محتارة'),
    'hello': ('HELLO', 'أهلًا'), 'calm': ('CALM', 'هادئة'), 'bored': ('BORED', 'زهقانة'),
    'sleepy': ('ASLEEP', 'نايمة'), 'tired': ('TIRED', 'تعبانة'), 'waking': ('WAKING UP', 'تصحى'),
    'happy': ('HAPPY', 'مبسوطة'), 'grumpy': ('GRUMPY', 'معصّبة'), 'drowsy': ('DROWSY', 'نعسانة'),
    'annoyed': ('ANNOYED', 'متضايقة'), 'poked': ('POKED', 'منغوزة'), 'focus': ('FOCUS', 'تركيز'),
}
ANIM = {
    'focused': 'typing', 'thinking': 'thinking', 'listening': 'reading', 'pleased': 'celebrate',
    'surprised': 'surprised', 'confused': 'confused', 'hello': 'wave', 'calm': 'idle', 'bored': 'idle',
    'sleepy': 'sleep', 'tired': 'sleep', 'waking': 'wake', 'happy': 'idle', 'grumpy': 'idle', 'drowsy': 'idle', 'annoyed': 'confused', 'poked': 'surprised', 'focus': 'typing',
}
FIDGETS = {'bored': ('reading', 'thinking', 'confused'), 'happy': ('wave', 'celebrate', 'hop'),
           'grumpy': ('confused', 'thinking'), 'drowsy': ('thinking', 'sleep')}
LINES = {   # short, dry, in character; (English, Arabic)
    'wake': (["mm… I'm up. I'm up.", "You woke me. This better be good.", "Hm? Oh. You're back.",
              "I wasn't asleep. I was resting my eyes.", "…fine. What is it?", "Right. I'm here."],
             ["ممم… صحيت، صحيت.", "صحّيتني. إن شاء الله شي مهم.", "هاه؟ رجعت؟", "ما كنت نايمة… كنت أريّح عيوني.", "طيب… وش فيه؟"]),
    'wake_night': ([f"It's late, {USER_NAME}. Shouldn't you be asleep too?", "You're still up? …Fine, I'm here.", "Mm. Night shift, then."],
                   [f"الوقت متأخر يا {USER_AR}، ما ودك تنام؟", "للحين صاحي؟ طيب، أنا هنا.", "ممم. سهرانين يعني."]),
    'poke': (["Yes?", "That's my head.", "I'm right here.", "Need something, or just bored?", "Hm.", "You rang?"],
             ["نعم؟", "هذا راسي.", "أنا هنا.", "تبي شي ولا طفشان؟", "همم.", "سمّ؟"]),
    'spam': (["Okay. That's enough poking.", "Do that again and I'm ignoring you.", f"{USER_NAME}.", "I will bite."],
             ["خلاص، يكفي نغز.", "مرة ثانية وبطنّشك.", f"{USER_AR}.", "ترى أعض."]),
    'grab': (["Hey— put me down.", "Where are we going?", "I can walk, you know."],
             ["هيه، نزّلني.", "وين رايحين؟", "أقدر أمشي على فكرة."]),
    'throw': (["…Was that necessary?", "Rude.", "I landed that. Barely.", "Do that again and see what happens."],
              ["…كان لازم؟", "قليل أدب.", "نزلت سليمة. بالكاد.", "سوّها مرة ثانية وشوف."]),
}
LINES['vibe'] = (["Okay, this song is good.", "Don't mind me. I'm vibing.", "Turn it up a little.", "...I'm not dancing. Shut up.",
                   "Good taste. Occasionally."],
                  ["طيب، الأغنية حلوة.", "لا تشوفني، أنا مندمجة.", "علّي الصوت شوي.", "…ما أرقص. اسكت.", "ذوقك حلو. أحيانًا."])
LINES['ram'] = (["Your PC's memory is almost full. Ctrl+Alt+Space, then RAM HOGS, shows who's eating it.",
                 "Memory's nearly maxed out. Something's hogging it - Ctrl+Alt+Space, RAM HOGS."],
                ["ذاكرة جهازك قربت تتعبّى. اضغط Ctrl+Alt+Space وبعدين RAM HOGS تشوف مين ماكلها.",
                 "الرام قرّبت تخلص. فيه شي ماكلها - Ctrl+Alt+Space ثم RAM HOGS."])
LINE_MOOD = {'vibe': 'pleased', 'ram': 'surprised', 'wake': 'waking', 'wake_night': 'waking', 'poke': 'poked', 'spam': 'annoyed', 'grab': 'surprised', 'throw': 'annoyed'}
GAP = 6          # seconds between her little lines

THANKS = re.compile(r'\b(thanks?|thank you|thx|ty|good (job|girl)|nice|great|love (you|u)|well done|perfect)\b|شكر|حلو|كفو|احبك', re.I)


class Mood:
    def __init__(self, app):
        self.app = app
        self.last_seen = time.monotonic()      # last time you interacted with her
        self.flash = None                      # (mood, until) for short reactions
        self.was_busy = False
        self.history_len = len(app.history)
        self.asleep = False
        self.state = 'calm'
        self.fidget = None                     # (anim, until) little bored fidgets in the main window
        self.next_fidget = time.monotonic() + 20
        self.last_line = 0.0
        self.recent_lines = []
        self.pokes = []
        self.asleep_since = None
        saved = app.settings.get('mood_stats') or {}
        self.stats = {k: float(saved.get(k, STAT_DEFAULTS[k])) for k in STATS}
        away = max(0.0, time.time() - float(saved.get('saved', time.time())))
        if away > 60:   # while the app was closed she rested: energy back, anger gone, a bit lonelier
            self.change(energy=min(100, away / 30), anger=-away / 10, bored=min(40, away / 120), happy=-min(8, away / 900))
        self.last_stat_tick = time.monotonic()
        self.last_save = time.monotonic()

    # ---------- stats ----------
    def change(self, **delta):
        for key, amount in delta.items():
            self.stats[key] = max(0.0, min(100.0, self.stats[key] + amount))

    def tick_stats(self, now):
        dt = min(5.0, now - self.last_stat_tick)
        self.last_stat_tick = now
        t = timing(self.app.settings)
        speed = float(t['stat_speed'])
        night = t['night_sleepy'] and time.localtime().tm_hour in NIGHT
        idle = now - self.last_seen
        if self.asleep:
            nap = self.nap_length(t)
            if nap:   # refill so she's full right when the nap ends
                left = max(5.0, nap - (now - (self.asleep_since or now)))
                gain = max(0.0, (100 - self.stats['energy']) / left) * dt
            else:
                gain = 0.12 * dt * speed
            self.change(energy=gain, anger=-0.06 * dt * speed, bored=-0.02 * dt * speed)
        else:
            self.change(energy=-(0.012 * (2 if night else 1)) * dt * speed, anger=-0.03 * dt * speed)
            if idle > 30:
                self.change(happy=-0.02 * dt * speed, bored=0.06 * dt * speed)
        if now - self.last_save > 30:
            self.save()

    def nap_length(self, t=None):
        """Seconds she sleeps before waking on her own (0 = until you wake her). Twice as long at night."""
        t = t or timing(self.app.settings)
        length = int(t.get('sleep_for', 600)) if t.get('self_wake', True) else 0
        if length and t['night_sleepy'] and time.localtime().tm_hour in NIGHT:
            length *= 2
        return length

    def save(self):
        self.last_save = time.monotonic()
        self.app.settings['mood_stats'] = dict({k: round(v, 1) for k, v in self.stats.items()}, saved=time.time())

    def talked(self, text):
        """You sent her a message."""
        kind = bool(THANKS.search(text or ''))
        self.change(happy=12 if kind else 6, bored=-30, anger=-12 if kind else -3, energy=-0.5)

    # ---------- inputs ----------
    def touch(self, reason=None):
        """You did something with her (typed, clicked her, talked). reason='poke' = you woke her by hand: she says something."""
        now = time.monotonic()
        if self.asleep:
            self.asleep = False
            self.flash = ('waking', now + 1.6)
            if reason == 'poke':
                self.change(anger=6)
                self.say('wake_night' if time.localtime().tm_hour in NIGHT else 'wake', force=True)
        self.last_seen = now

    def poke(self, kind='poke'):
        """You clicked / grabbed / threw her while she was awake."""
        now = time.monotonic()
        if self.asleep:
            self.touch('poke')
            return 'wake', 0
        self.last_seen = now
        count = 0
        if kind == 'poke':
            self.pokes = [t for t in self.pokes if now - t < 20] + [now]
            count = len(self.pokes)
            if count >= 3:      # (was: or anger > 70, which made every single click add anger once she was angry)
                kind = 'spam'
        effect = {'poke': dict(happy=2, bored=-8), 'spam': dict(anger=4 + 2 * max(0, count - 3), happy=-3),
                  'grab': dict(anger=3, bored=-5), 'throw': dict(anger=15, happy=-8)}.get(kind, {})
        self.change(**effect)
        # her status reacts on every click, even when she doesn't say anything
        self.flash = (LINE_MOOD.get(kind, 'poked'), now + 1.8)
        self.say(kind)
        # keep it up and she draws her sword (once a minute at most)
        if count >= 8 and now - getattr(self, 'last_sword', 0) > 60:
            self.last_sword = now
            self.change(anger=10)
            if (self.app.settings.get('mood_timing') or {}).get('feeling_rate') != 'off':
                arabic = self.app.settings.get('app_language') == 'ar'
                line = random.choice(["One more poke and we duel.", "Draw. Now.", f"I warned you, {USER_NAME}."] if not arabic
                                      else ["نغزة وحدة بعد وبنتبارز.", "استلّ سيفك. الحين.", f"حذّرتك يا {USER_AR}."])
                try:
                    from .emblem import show
                    self.app.root.after(30, lambda: show(self.app, 'threatening', line))
                except Exception:
                    pass
        return kind, count

    def say(self, kind, force=False):
        """Drop one short canned line into her chat (no model call), with her matching reaction."""
        app, now = self.app, time.monotonic()
        if getattr(app, 'busy', False) or getattr(app, 'listening', False):
            return
        if not force and now - self.last_line < GAP:
            return
        arabic = app.settings.get('app_language') == 'ar'
        options = LINES[kind][1 if arabic else 0]
        fresh = [line for line in options if line not in self.recent_lines] or options
        text = random.choice(fresh)
        self.recent_lines = (self.recent_lines + [text])[-8:]
        self.last_line = now
        stamp = time.strftime('%H:%M')
        app.history.append({'role': 'assistant', 'content': text, 'time': stamp})
        self.history_len = len(app.history)          # her own line: don't count it as a spontaneous comment
        app.failed = False

        def show():
            # Add ONE bubble (rebuilding the whole chat froze the pet mid-fall), after the current frame.
            try:
                app.chat.configure(state='normal')
                app.add_bubble('saber', text, stamp, flash=True)
                app.chat.configure(state='disabled')
                app.chat.see('end')
                voice = getattr(app, 'voice', None)
                if voice is not None:
                    voice.say(text)                   # only speaks if her voice is on
            except Exception as error:
                print('mood line failed:', error)
        try:
            app.root.after(15, show)
        except Exception:
            show()
        mood = LINE_MOOD.get(kind)
        if mood and mood != 'waking':
            self.flash = (mood, now + 1.8)

    def reset_stats(self):
        self.stats = dict(STAT_DEFAULTS)
        self.save()

    def react(self, mood, seconds=2.2):
        self.flash = (mood, time.monotonic() + seconds)
        self.last_seen = time.monotonic()
        self.asleep = False

    # ---------- the state machine (called every tick, cheap) ----------
    def update(self):
        app, now = self.app, time.monotonic()
        self.tick_stats(now)
        busy, listening = bool(getattr(app, 'busy', False)), bool(getattr(app, 'listening', False))
        try:
            if app.root.focus_get() is app.input and app.input.get('1.0', 'end-1c').strip():
                self.touch()
        except Exception:
            pass
        if busy or listening:
            if self.asleep:
                self.touch()
            self.last_seen = now
        # a reply just finished: react to how it went
        if self.was_busy and not busy:
            last_user = next((m.get('content', '') for m in reversed(app.history) if m.get('role') == 'user'), '')
            if getattr(app, 'failed', False):
                self.change(anger=4)
                self.react('confused', 2.6)
            elif THANKS.search(last_user or ''):
                self.react('pleased', 2.6)
            elif last_user.lstrip().startswith('5'):
                self.react('pleased', 1.8)
        self.was_busy = busy
        # she spoke on her own (screen comment etc.) while idle: a little perk-up
        if len(app.history) != self.history_len:
            grew = len(app.history) > self.history_len
            if grew:
                for message in app.history[self.history_len:]:
                    if message.get('role') == 'user':
                        self.talked(message.get('content', ''))
            self.history_len = len(app.history)
            if grew and not busy and app.history and app.history[-1].get('role') == 'assistant':
                self.react('surprised' if self.asleep else 'hello', 1.8)
        # pick the mood
        if busy:
            last = next((m.get('content', '') for m in reversed(app.history) if m.get('role') == 'user'), '')
            state = 'focused' if last.lstrip().startswith('5') else 'thinking'
        elif listening:
            state = 'listening'
        elif self.focus_running():
            state = 'focus'
        elif self.flash and self.flash[1] > now:
            state = self.flash[0]
        else:
            self.flash = None
            idle = now - self.last_seen
            t = timing(app.settings)
            night = t['night_sleepy'] and time.localtime().tm_hour in NIGHT
            factor = 0.5 if night else 1.0
            s = self.stats
            nap = self.nap_length(t)
            if self.asleep and nap and self.asleep_since and now - self.asleep_since >= nap:
                self.asleep = False
                self.asleep_since = None                       # fully rested: she gets up on her own
                self.last_seen = now - t['bored_after']   # ...but nobody's around, so she's a bit bored
                self.flash = ('waking', now + 1.6)
                state = 'waking'
            elif self.asleep or idle > t['sleep_after'] * factor or s['energy'] < 8:
                if not self.asleep or not self.asleep_since:
                    self.asleep_since = now
                self.asleep = True
                state = 'tired' if night else 'sleepy'
            elif s['anger'] > 60:
                state = 'grumpy'
            elif idle > t['bored_after'] * factor or s['bored'] > 75:
                state = 'bored'
            elif s['energy'] < 25:
                state = 'drowsy'
            elif s['happy'] > 80 and idle < t['bored_after']:
                state = 'happy'
            else:
                state = 'calm'
        if state != getattr(self, '_crumb_state', None):
            self._crumb_state = state
            try:
                from .ui import crumb
                crumb('mood', state, {k: int(v) for k, v in self.stats.items()})
            except Exception:
                pass
        self.state = state
        return state

    # ---------- outputs ----------
    def focus_running(self):
        planner = getattr(self.app, 'planner', None)
        f = getattr(planner, 'focus', None)
        return bool(f and f['mode'] == 'work' and f['paused'] is None and not (self.flash and self.flash[1] > time.monotonic()))

    def label(self):
        arabic = self.app.settings.get('app_language') == 'ar'
        text = LABELS[self.state][1 if arabic else 0]
        if self.state == 'focus':
            left = int(self.app.planner.focus_left())
            text += f' {left // 60}:{left % 60:02d}'
        return text

    def energy(self):
        return self.stats['energy'] / 100

    def anim(self):
        """Animation for the main-window chibi (bored = idle with an occasional fidget)."""
        now = time.monotonic()
        if self.state in FIDGETS:
            if self.fidget and self.fidget[1] > now:
                return self.fidget[0]
            if now >= self.next_fidget:
                self.next_fidget = now + random.uniform(10, 18)
                self.fidget = (random.choice(FIDGETS[self.state]), now + random.uniform(2.5, 4))
                return self.fidget[0]
        return ANIM[self.state]

    def is_reaction(self):
        return self.state in ('pleased', 'surprised', 'confused', 'hello', 'waking', 'annoyed', 'poked')
