"""Reminders, timers and Focus mode (Pomodoro) for Saber.

Everything here is plain Python. `Planner.tick()` is called from the UI loop (main thread), so the alert
can safely touch Tk. Reminders are stored in settings['reminders'] and survive restarts.

Chat phrases understood (English / Arabic), with or without a leading 5:
  remind me in 20 min to stretch · remind me to stretch in 20 minutes · remind me at 9:30pm to call Ali
  remind me tomorrow at 8 to … · timer 5 min · set a timer for 90 seconds · 10 minute timer
  my reminders / list reminders · cancel my reminders
  ذكرني بعد 10 دقايق اشرب موية · ذكرني بعد ساعة · ذكرني الساعة 9 · مؤقت 5 دقايق · وش تذكيراتي · الغ التذكيرات
"""
from .user import USER_NAME, USER_AR, DISCORD_NAME
import random
import re
import time
import uuid

UNITS = {'s': 1, 'sec': 1, 'secs': 1, 'second': 1, 'seconds': 1, 'm': 60, 'min': 60, 'mins': 60, 'minute': 60,
         'minutes': 60, 'h': 3600, 'hr': 3600, 'hrs': 3600, 'hour': 3600, 'hours': 3600}
WORDS = {'a': 1, 'an': 1, 'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'ten': 10, 'fifteen': 15,
         'twenty': 20, 'thirty': 30, 'forty': 40, 'fifty': 50, 'sixty': 60, 'couple of': 2, 'few': 3}
AR_UNITS = {'ثانية': 1, 'ثانيه': 1, 'ثواني': 1, 'ثوان': 1, 'دقيقة': 60, 'دقيقه': 60, 'دقايق': 60, 'دقائق': 60,
            'دقيقتين': 120, 'ساعة': 3600, 'ساعه': 3600, 'ساعات': 3600, 'ساعتين': 7200}
UNIT = r'(?P<u>seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h)\b'
NUM = r'(?P<n>\d+(?:\.\d+)?|an?|one|two|three|four|five|ten|fifteen|twenty|thirty|forty|fifty|sixty|couple of|few)'
LEAD = r'^\s*(?:5\s*)?(?:hey\s+)?(?:saber[,\s]+)?(?:can you\s+|could you\s+|please\s+|pls\s+)?'


def _seconds(n, unit):
    n = WORDS.get(n.lower(), None) if not re.match(r'\d', n) else float(n)
    return int((n or 1) * UNITS[unit.lower()])


def _clock(hour, minute, ampm, day):
    """Next moment the clock shows hour:minute (today or tomorrow)."""
    now = time.localtime()
    hour, minute = int(hour), int(minute or 0)
    if hour > 23 or minute > 59:
        return None
    candidates = []
    if ampm:
        h = hour % 12 + (12 if ampm.lower().startswith('p') else 0)
        candidates = [h]
    elif hour <= 12:
        candidates = [hour % 24, (hour + 12) % 24]    # "at 9" means the next 9 o'clock, morning or evening
    else:
        candidates = [hour]
    if day and day.lower() in ('tonight',) and not ampm and hour < 12:
        candidates = [hour + 12]
    base = time.mktime((now.tm_year, now.tm_mon, now.tm_mday, 0, 0, 0, 0, 0, -1))
    options = []
    for h in candidates:
        t = base + h * 3600 + minute * 60
        if day and day.lower() == 'tomorrow':
            t += 86400
        elif t <= time.time() + 5:
            t += 86400
        options.append(t)
    return min(options)


def _clean(text):
    text = re.sub(r'^\s*(?:to|about|that|for|of)\s+', '', (text or '').strip(), flags=re.I)
    return text.strip(' .!?،')


def parse(text):
    """Reminder / timer request in plain words -> dict, or None if it isn't one."""
    t = (text or '').strip()
    if len(t) > 300:
        return None
    low = t.lower()
    if re.match(LEAD + r'(?:what are |show |list |what\'s on )?(?:my |the )?(?:reminders|timers)\s*\??$', low) or \
            re.match(r'^\s*(?:5\s*)?(?:وش|ايش|شو)\s+(?:تذكيراتي|التذكيرات)', t):
        return {'action': 'list'}
    if re.match(LEAD + r'(?:cancel|clear|delete|remove|stop)\s+(?:all\s+)?(?:my\s+|the\s+)?(?:reminders?|timers?)\s*$', low) or \
            re.match(r'^\s*(?:5\s*)?(?:الغ|إلغ|امسح|احذف)\S*\s+(?:كل\s+)?(?:التذكيرات|المؤقت|التذكير)', t):
        return {'action': 'clear'}
    patterns = [
        (LEAD + r'remind me\s+(?:in|after)\s+' + NUM + r'\s*' + UNIT + r'\s*(?P<what>.*)$', 'in'),
        (LEAD + r'remind me\s+(?P<what>.+?)\s+(?:in|after)\s+' + NUM + r'\s*' + UNIT + r'\s*$', 'in'),
        (LEAD + r'remind me\s+in\s+half\s+an?\s+hour\s*(?P<what>.*)$', 'half'),
        (LEAD + r'remind me\s+(?P<day>tomorrow|tonight|today)?\s*at\s+(?P<h>\d{1,2})(?::(?P<mm>\d{2}))?\s*(?P<ap>am|pm|a\.m\.|p\.m\.)?\s*(?P<day2>tomorrow|tonight|today)?\s*(?P<what>.*)$', 'at'),
        (LEAD + r'remind me\s+(?P<what>.+?)\s+(?P<day>tomorrow|tonight|today)?\s*at\s+(?P<h>\d{1,2})(?::(?P<mm>\d{2}))?\s*(?P<ap>am|pm|a\.m\.|p\.m\.)?\s*(?P<day2>tomorrow|tonight|today)?\s*$', 'at'),
        (LEAD + r'(?:set\s+|start\s+)?(?:an?\s+)?timer\s+(?:for\s+)?' + NUM + r'\s*' + UNIT + r'(?:\s+(?:for|to)\s+(?P<what>.+))?\s*$', 'timer'),
        (LEAD + NUM + r'[\s-]*' + UNIT + r'[\s-]*timer(?:\s+(?:for|to)\s+(?P<what>.+))?\s*$', 'timer'),
    ]
    for pattern, kind in patterns:
        m = re.match(pattern, t, re.I)
        if not m:
            continue
        g = m.groupdict()
        if kind == 'half':
            return {'action': 'add', 'due': time.time() + 1800, 'label': _clean(g.get('what')) or 'this', 'kind': 'reminder'}
        if kind in ('in', 'timer'):
            seconds = _seconds(g['n'], g['u'])
            if not 1 <= seconds <= 7 * 86400:
                return None
            label = _clean(g.get('what'))
            return {'action': 'add', 'due': time.time() + seconds, 'label': label or ('' if kind == 'timer' else 'this'),
                    'kind': 'timer' if kind == 'timer' else 'reminder', 'seconds': seconds}
        due = _clock(g['h'], g.get('mm'), (g.get('ap') or '').replace('.', ''), g.get('day') or g.get('day2'))
        if due is None:
            return None
        return {'action': 'add', 'due': due, 'label': _clean(g.get('what')) or 'this', 'kind': 'reminder'}
    # Arabic
    m = re.match(r'^\s*(?:5\s*)?(?:ذكرني|ذكّرني|نبهني|نبّهني)\s+(?:بعد|خلال)\s+(?P<n>\d+)?\s*(?P<u>' + '|'.join(AR_UNITS) + r')\s*(?P<what>.*)$', t)
    if m:
        unit = AR_UNITS[m.group('u')]
        n = int(m.group('n')) if m.group('n') else 1
        seconds = n * unit if unit not in (120, 7200) else unit
        what = re.sub(r'^(?:عشان|علشان|ان|أن|إن|ب|بـ)\s*', '', m.group('what').strip())
        return {'action': 'add', 'due': time.time() + seconds, 'label': what or 'هذا', 'kind': 'reminder', 'seconds': seconds}
    m = re.match(r'^\s*(?:5\s*)?(?:ذكرني|ذكّرني|نبهني)\s+(?:الساعة|الساعه|ع الساعة|على الساعة)\s+(?P<h>\d{1,2})(?::(?P<mm>\d{2}))?\s*(?P<ap>الصبح|صباحا|صباحاً|العصر|المغرب|الليل|مساء|مساءً|بالليل)?\s*(?P<what>.*)$', t)
    if m:
        ap = m.group('ap') or ''
        ampm = 'am' if ap in ('الصبح', 'صباحا', 'صباحاً') else ('pm' if ap else '')
        due = _clock(m.group('h'), m.group('mm'), ampm, None)
        if due:
            what = re.sub(r'^(?:عشان|علشان|ان|أن|إن)\s*', '', m.group('what').strip())
            return {'action': 'add', 'due': due, 'label': what or 'هذا', 'kind': 'reminder'}
    m = re.match(r'^\s*(?:5\s*)?(?:مؤقت|تايمر)\s+(?P<n>\d+)?\s*(?P<u>' + '|'.join(AR_UNITS) + r')\s*$', t)
    if m:
        unit = AR_UNITS[m.group('u')]
        n = int(m.group('n')) if m.group('n') else 1
        seconds = n * unit if unit not in (120, 7200) else unit
        return {'action': 'add', 'due': time.time() + seconds, 'label': '', 'kind': 'timer', 'seconds': seconds}
    return None


def when_text(due, arabic=False):
    left = max(0, int(-(-(due - time.time()) // 1)))      # round up, so 'in 1 s' never reads 'in 0 s'
    clock = time.strftime('%H:%M', time.localtime(due))
    tomorrow = time.localtime(due).tm_yday != time.localtime().tm_yday
    if left < 3600:
        mins, secs = divmod(left, 60)
        span = (f'{mins} min' if mins else f'{secs} s') if not arabic else (f'{mins} دقيقة' if mins else f'{secs} ثانية')
        return (f'in {span} ({clock})' if not arabic else f'بعد {span} ({clock})')
    return (f'at {clock}' + (' tomorrow' if tomorrow else '')) if not arabic else (f'الساعة {clock}' + (' بكرة' if tomorrow else ''))


CONFIRM = {
    'reminder': (["Fine. I'll remind you {when}: {label}.", "Noted. {when}, I'll tell you: {label}.", "Got it. {label}, {when}."],
                 ["تمام. بذكرك {when}: {label}.", "أبشر. {when} بقولك: {label}.", "مسجّل. {label}، {when}."]),
    'timer': (["Timer set, {span}. I'll ring.", "{span} on the clock. Go.", "Counting {span}."],
              ["حطيت مؤقت {span}. برن لك.", "{span} وبدينا.", "أعد {span}."]),
}
RING = {
    'reminder': ([f"{USER_NAME}. {{label}}. Now.", "You asked me to remind you: {label}.", "It's time. {label}.", "Reminder: {label}. Don't make me say it twice."],
                 [f"{USER_AR}. {{label}}. الحين.", "طلبت مني أذكرك: {label}.", "جا الوقت. {label}.", "تذكير: {label}. لا تخليني أعيدها."]),
    'timer': (["Time's up.", "Timer's done. {span} gone.", "Ding. That's your {span}."],
              ["خلص الوقت.", "انتهى المؤقت. راحت {span}.", "دنق. خلصت الـ {span}."]),
}


def span_text(seconds, arabic=False):
    seconds = int(seconds or 0)
    if seconds % 3600 == 0 and seconds >= 3600:
        n = seconds // 3600
        return f'{n} hour' + ('s' if n > 1 else '') if not arabic else f'{n} ساعة'
    if seconds % 60 == 0 and seconds >= 60:
        n = seconds // 60
        return f'{n} min' if not arabic else f'{n} دقيقة'
    return f'{seconds} s' if not arabic else f'{seconds} ثانية'


class Planner:
    FOCUS_PRESETS = [(25, 5), (50, 10), (90, 15)]

    def __init__(self, app):
        self.app = app
        self.last_check = 0.0
        self.focus = None          # {'mode': 'work'|'break', 'end': t, 'work': min, 'break': min, 'paused': secs_left or None}
        self.summon_down = False
        self.started = time.time()
        self.greeted = False

    # ---------- first launch of the day: a short greeting ----------
    def greet_once_a_day(self):
        app, today = self.app, time.strftime('%Y-%m-%d')
        if app.settings.get('last_greet') == today or getattr(app, 'busy', False):
            return
        app.settings['last_greet'] = today
        ar = self.arabic()
        hour = time.localtime().tm_hour
        part = 'morning' if 5 <= hour < 12 else 'afternoon' if hour < 17 else 'evening' if hour < 22 else 'night'
        lines = {
            'morning': ([f"Morning, {USER_NAME}.", "You're up. Good.", "Morning. Eat something first."], [f"صباح الخير يا {USER_AR}.", "صحيت؟ زين.", "صباح الخير. افطر أول."]),
            'afternoon': (["Afternoon. What are we doing today?", "There you are."], ["مساء الخير. وش عندنا اليوم؟", "وأخيرًا جيت."]),
            'evening': ([f"Evening, {USER_NAME}.", "Long day?"], [f"مساء الخير يا {USER_AR}.", "يومك كان طويل؟"]),
            'night': (["It's late. Just so you know.", "Night owl again, huh."], ["الوقت متأخر، بس أقولك.", "سهران مرة ثانية، صح؟"]),
        }[part][1 if ar else 0]
        text = random.choice(lines)
        today_items = [r for r in self.items if time.localtime(r['due']).tm_yday == time.localtime().tm_yday]
        if today_items:
            text += (f" You have {len(today_items)} reminder{'s' if len(today_items) > 1 else ''} today." if not ar
                     else f' عندك {len(today_items)} تذكير اليوم.')
        yesterday = time.strftime('%Y-%m-%d', time.localtime(time.time() - 86400))
        rounds = int(app.settings.get('focus_log', {}).get(yesterday, 0))
        if rounds:
            text += (f" {rounds} focus round{'s' if rounds > 1 else ''} yesterday. Not bad." if not ar else f' أمس سويت {rounds} جولات تركيز. مو بطال.')
        stamp = time.strftime('%H:%M')
        app.history.append({'role': 'assistant', 'content': text, 'time': stamp})
        mood = getattr(app, 'mood', None)
        if mood is not None:
            mood.history_len = len(app.history)
        try:
            app.render_history()
            app.voice.say(text)
        except Exception:
            pass

    # ---------- storage ----------
    @property
    def items(self):
        return self.app.settings.setdefault('reminders', [])

    def add(self, due, label, kind='reminder', seconds=None):
        item = {'id': uuid.uuid4().hex[:8], 'due': float(due), 'label': label, 'kind': kind, 'seconds': seconds}
        self.items.append(item)
        self.items.sort(key=lambda r: r['due'])
        self.save()
        return item

    def remove(self, item_id):
        self.app.settings['reminders'] = [r for r in self.items if r['id'] != item_id]
        self.save()

    def clear(self):
        self.app.settings['reminders'] = []
        self.save()

    def save(self):
        try:
            self.app.persist()
        except Exception:
            pass

    def arabic(self):
        return self.app.settings.get('app_language') == 'ar'

    # ---------- chat ----------
    def handle_chat(self, text):
        """If the message is a reminder/timer request, deal with it here and return Saber's reply; else None."""
        chest = getattr(self.app, 'chest', None)
        if chest is not None:
            reply = chest.handle_chat(text)
            if reply:
                return reply
        request = parse(text)
        if not request:
            return None
        ar = self.arabic()
        if request['action'] == 'list':
            if not self.items:
                return 'No reminders. Your schedule is suspiciously empty.' if not ar else 'ما عندك تذكيرات. فاضي بشكل مريب.'
            lines = [f"• {(r['label'] or ('timer' if not ar else 'مؤقت'))} {when_text(r['due'], ar)}" for r in self.items[:8]]
            return ('Coming up:\n' if not ar else 'الجاي:\n') + '\n'.join(lines)
        if request['action'] == 'clear':
            count = len(self.items)
            self.clear()
            return (f'Cleared {count} reminder' + ('s' if count != 1 else '') + '.') if not ar else f'مسحت {count} تذكير.'
        item = self.add(request['due'], request['label'], request['kind'], request.get('seconds'))
        options = CONFIRM[item['kind']][1 if ar else 0]
        return random.choice(options).format(when=when_text(item['due'], ar), label=item['label'],
                                             span=span_text(item.get('seconds') or (item['due'] - time.time()), ar))

    # ---------- the clock (main thread) ----------
    def tick(self):
        now = time.time()
        self.check_summon()
        if now - self.last_check < 0.5:
            return
        self.last_check = now
        if not self.greeted and now - self.started > 6 and getattr(self.app.engine, 'ready', False):
            self.greeted = True
            self.greet_once_a_day()
        due = [r for r in self.items if r['due'] <= now]
        if due:
            self.app.settings['reminders'] = [r for r in self.items if r['due'] > now]
            self.save()
            for item in due[:3]:
                self.ring(item)
        self.tick_focus(now)

    def ring(self, item):
        ar = self.arabic()
        kind = item.get('kind', 'reminder')
        late = time.time() - item['due'] > 120
        text = random.choice(RING[kind][1 if ar else 0]).format(label=item.get('label') or ('that' if not ar else 'هذا'),
                                                               span=span_text(item.get('seconds') or 0, ar))
        if late:
            text += (" (I was closed when it was due.)" if not ar else ' (كنت مقفلة وقتها.)')
        self.alert(text, 'reminder' if kind == 'reminder' else 'timer')

    def alert(self, text, emblem):
        app = self.app
        stamp = time.strftime('%H:%M')
        app.history.append({'role': 'assistant', 'content': text, 'time': stamp})
        mood = getattr(app, 'mood', None)
        if mood is not None:
            mood.history_len = len(app.history)
            mood.touch()
        try:
            app.chat.configure(state='normal')
            app.add_bubble('saber', text, stamp, flash=True)
            app.chat.configure(state='disabled')
            app.chat.see('end')
        except Exception:
            pass
        try:
            from .emblem import show
            show(app, emblem, text)
        except Exception as error:
            print('reminder pop-up failed:', error)
        try:
            app.voice.say(text)          # only if her voice is on (never starts the voice engine by itself)
        except Exception:
            pass
        try:
            app.mini.react('surprised', 2.0)
        except Exception:
            pass

    # ---------- summon hotkey: Ctrl+Alt+S ----------
    def check_summon(self):
        import ctypes
        try:
            down = all(ctypes.windll.user32.GetAsyncKeyState(k) & 0x8000 for k in (0x11, 0x12, 0x53))
        except Exception:
            return
        if down and not self.summon_down:
            app = self.app
            try:
                if app.root.state() in ('withdrawn', 'iconic'):
                    app.show()
                else:
                    app.enter_mini()
            except Exception as error:
                print('summon failed:', error)
        self.summon_down = down
        try:   # Ctrl+Alt+Space: Saber Spotlight (command bar, clipboard magic, RAM watch)
            spot = getattr(self.app, 'spotlight', None)
            if spot is None:
                from .spotlight import Spotlight
                spot = self.app.spotlight = Spotlight(self.app)
            spot.check()
        except Exception as error:
            if not getattr(self, 'spot_error', None):
                self.spot_error = str(error)
                print('spotlight unavailable:', error)
        try:   # chest mode (Fortnite chest counter)
            chest = getattr(self.app, 'chest', None)
            if chest is None:
                from .chest import Chest
                chest = self.app.chest = Chest(self.app)
            chest.check()
        except Exception as error:
            if not getattr(self, 'chest_error', None):
                self.chest_error = str(error)
                print('chest mode failed:', error)

    # ---------- Focus mode ----------
    def start_focus(self, work=25, rest=5):
        self.focus = {'mode': 'work', 'end': time.time() + work * 60, 'work': work, 'break': rest, 'paused': None}
        self.app.settings['focus_preset'] = [work, rest]
        try:
            self.app.screen_comments.interrupt()
        except Exception:
            pass

    def pause_focus(self):
        f = self.focus
        if not f:
            return
        if f['paused'] is None:
            f['paused'] = max(0, f['end'] - time.time())
        else:
            f['end'] = time.time() + f['paused']
            f['paused'] = None

    def stop_focus(self):
        self.focus = None

    def focus_left(self):
        f = self.focus
        if not f:
            return 0
        return f['paused'] if f['paused'] is not None else max(0, f['end'] - time.time())

    def sessions_today(self):
        return int(self.app.settings.get('focus_log', {}).get(time.strftime('%Y-%m-%d'), 0))

    def tick_focus(self, now):
        f = self.focus
        if not f:
            return
        app = self.app
        if f['mode'] == 'work' and f['paused'] is None:
            try:   # she stays quiet and awake while you work
                app.screen_comments.next_at = max(app.screen_comments.next_at, time.monotonic() + 60)
                app.mood.last_seen = time.monotonic()
            except Exception:
                pass
        if f['paused'] is not None or now < f['end']:
            return
        ar = self.arabic()
        if f['mode'] == 'work':
            log = app.settings.setdefault('focus_log', {})
            day = time.strftime('%Y-%m-%d')
            log[day] = int(log.get(day, 0)) + 1
            for old in sorted(log)[:-14]:
                log.pop(old, None)
            try:
                app.mood.change(happy=8, bored=-20)
            except Exception:
                pass
            count = log[day]
            text = (random.choice(["Good work. {b} min of rest, then back to it.", "That's one done. Take {b} min.",
                                   "Session {n} today. Breathe for {b} min."]) if not ar else
                    random.choice(["شغل زين. استرح {b} دقايق وبعدين نكمل.", "خلصنا وحدة. خذ {b} دقايق.", "الجلسة {n} اليوم. ارتاح {b} دقايق."]))
            self.focus = {'mode': 'break', 'end': now + f['break'] * 60, 'work': f['work'], 'break': f['break'], 'paused': None}
            self.alert(text.format(b=f['break'], n=count), 'focus_done')
        else:
            text = random.choice(["Break's over. Back to it.", "Up. Next round.", "Rest's done. Focus."]) if not ar else \
                random.choice(["خلصت الاستراحة. نرجع.", "يلا، الجولة الجاية.", "انتهت الراحة. ركّز."])
            self.focus = {'mode': 'work', 'end': now + f['work'] * 60, 'work': f['work'], 'break': f['break'], 'paused': None}
            self.alert(text, 'timer')
