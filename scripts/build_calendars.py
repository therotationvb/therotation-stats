#!/usr/bin/env python3
"""One calendar file per LOVB and MLV team, plus one per league, for fans to subscribe to.

python3 -I build_calendars.py [data folder] [output folder]     (defaults: . and ./cal)

Reads lovb_home.json, mlv_schedule.json and mlv_tv.json: the files behind the Scores and Where to
Watch pages, so dates, times and channels stay the same as the site's. Writes cal/<team>.ics.
- File names carry no year, so an address given to a fan keeps working next season. Never rename one.
- A match keeps its UID, so a new time or channel moves the event a fan already has.
- A match only gets a new DTSTAMP and SEQUENCE when something in it changed, so a run with no
  news leaves every file as it was.
- Scores are left out on purpose: no spoilers for a fan who watches later.
- A match with no time yet is an all-day entry that says "time TBA".
"""
import json, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

SRC = Path(sys.argv[1] if len(sys.argv) > 1 else '.')
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else 'cal')
ET = ZoneInfo('America/New_York')
SITE = 'https://www.therotationvb.com'
LENGTH = timedelta(hours=2, minutes=30)

# Name in the calendar, note, link. Same channels, costs and links as the Where to Watch page.
CH = {
    'Fandango': ('Fandango Stream', 'free', 'https://athome.fandango.com/content/browse/uxpage/LOVB-Volleyball/410'),
    'Yahoo! Sports': ('Yahoo Sports Network', 'free', 'http://yahoosports.tv'),
    'ESPN+': ('ESPN+', 'subscription', 'https://plus.espn.com/'),
    'USA Network': ('USA Network', 'TV package', ''),
    'ESPNU': ('ESPNU', 'TV package', ''),
    'Y': ('YouTube', 'free', 'https://www.youtube.com/@majorleaguevolleyball'),
    'S': ('Scripps Sports Network', 'free', 'https://scrippssportsnetwork.com/'),
    'P': ('Peacock', 'subscription', 'https://www.peacocktv.com/'),
    '2': ('ESPN2', 'TV package', ''),
    'C': ('CBS Sports Network', 'TV package', 'https://www.cbssportsnetwork.com/faqs'),
    'I': ('ION', 'free over the air', 'https://iontelevision.com/find-us'),
    'N': ('NBC', 'free over the air, or on Peacock with a subscription', ''),
}
CH['E'] = CH['ESPN+']
# Short names for the title line; full names go in the notes.
LOVB_FULL = {'Los Angeles': 'Los Angeles Orbit', 'San Francisco': 'San Francisco Signal'}
MLV_SHORT = {'Columbus Fury': 'Columbus', 'Grand Rapids Rise': 'Grand Rapids', 'Los Angeles Thunder': 'Los Angeles',
             'Vegas Thrill': 'Vegas', 'Dallas Pulse': 'Dallas', 'Omaha Supernovas': 'Omaha', 'Orlando Valkyries': 'Orlando',
             'NorCal Rumble': 'NorCal', 'DC Flight': 'DC', 'Minnesota Forge': 'Minnesota', 'Indy Ignite': 'Indy', 'Atlanta Vibe': 'Atlanta'}


def load(name):
    return json.loads((SRC / name).read_text(encoding='utf-8'))


def when(iso):
    return datetime.fromisoformat(iso.replace('Z', '+00:00'))


def slug(name):
    return name.lower().replace(' ', '-')


def lovb():
    for m in load('lovb_home.json')['matches']:
        if not (m.get('home') and m.get('away')):
            continue
        label = (m.get('watch') or {}).get('label')
        side = [LOVB_FULL.get(t, t if t.endswith('Conference') else 'LOVB ' + t) for t in (m['away'], m['home'])]
        place = ', '.join(x for x in (m.get('venue'), m.get('city')) if x)
        yield dict(id=m['id'], lg='LOVB', t=when(m['start']), tba=bool(m.get('time_tba')), away=m['away'], home=m['home'],
                   full=side, event=m.get('event'), mid=bool(m.get('event')), place=place, status=m.get('status'),
                   ch=CH.get(label) or ((label, '', '') if label else None))


def mlv():
    tv = load('mlv_tv.json')
    where = {k: c for c, keys in tv['channels'].items() for k in keys.split('|')}
    for m in load('mlv_schedule.json')['matches']:
        if not (m.get('home') and m.get('away')):
            continue
        t = when(m['start'])
        d = t.astimezone(ET)
        key = next((k for k in where if d.year == tv['year'] and k[:4] == d.strftime('%m%d') and m['home'].startswith(k[4:])), None)
        yield dict(id=m['id'], lg='MLV', t=t, tba=bool(m.get('time_tba')), away=MLV_SHORT.get(m['away'], m['away']),
                   home=MLV_SHORT.get(m['home'], m['home']), full=[m['away'], m['home']], event=m.get('event'),
                   mid=bool(m.get('neutral')), place=m.get('venue') or '', status=m.get('status'), ch=CH.get(where.get(key)))


def esc(s):
    return s.replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\n', '\\n')


def fold(line):
    """Lines of at most 75 bytes, never cut inside a character."""
    out, cur = [], b''
    for c in line:
        b = c.encode()
        if len(cur) + len(b) > (75 if not out else 74):
            out.append(cur)
            cur = b''
        cur += b
    out.append(cur)
    return b'\r\n '.join(out).decode()


def body(m):
    """The lines of one match that a fan can see. A change here is a change to the match."""
    vs = 'vs.' if m['mid'] else 'at'
    ch = m['ch']
    off = str(m['status'] or '').capitalize()
    title = f"{m['lg']}: {m['away']} {vs} {m['home']}"
    if m['event'] and 'All-Star' in m['event']:
        title = 'LOVB All-Star Match'
    extra = off or ', '.join(x for x in ('time TBA' if m['tba'] else '', ch[0] if ch else '') if x)
    if extra:
        title += f' ({extra})'
    notes = [f"{m['full'][0]} {vs} {m['full'][1]}"]
    if m['event']:
        notes.append(m['event'])
    if off:
        notes.append(f'{off}.')
    if m['tba']:
        notes.append('The start time is not set yet. This entry gets the time once the league gives one.')
    if ch:
        notes.append('Watch: ' + ch[0] + (f' ({ch[1]})' if ch[1] else '') + (f'\n{ch[2]}' if ch[2] else ''))
    else:
        notes.append('Channel to come.')
    page = 'pro-scores' if m['lg'] == 'LOVB' else 'mlv-scores'
    notes.append(f'Score after the match: {SITE}/{page}')
    notes.append('From the Rotation, therotationvb.com. Channels are for viewers in the United States. Times and channels can change.')
    d = m['t'].astimezone(ET).date()
    if m['tba']:
        time = [f'DTSTART;VALUE=DATE:{d:%Y%m%d}', f'DTEND;VALUE=DATE:{d + timedelta(days=1):%Y%m%d}', 'TRANSP:TRANSPARENT']
    else:
        time = [f"DTSTART:{m['t']:%Y%m%dT%H%M%SZ}", f"DTEND:{m['t'] + LENGTH:%Y%m%dT%H%M%SZ}"]
    if off.lower().startswith('cancel'):
        time.append('STATUS:CANCELLED')
    return time + ['SUMMARY:' + esc(title)] + (['LOCATION:' + esc(m['place'])] if m['place'] else []) + \
        ['DESCRIPTION:' + esc('\n\n'.join(notes)), f'URL:{SITE}/where-to-watch']


def before(path):
    """UID -> (stamp, sequence, body lines) in the file already there."""
    old = {}
    if path.exists():
        text = path.read_bytes().decode().replace('\r\n ', '')
        for ev in text.split('BEGIN:VEVENT\r\n')[1:]:
            ls = ev.split('\r\nEND:VEVENT')[0].split('\r\n')
            head = dict(x.split(':', 1) for x in ls[:3])
            old[head['UID']] = (head['DTSTAMP'], int(head['SEQUENCE']), ls[3:])
    return old


def write(name, title, about, matches):
    path = OUT / f'{name}.ics'
    old = before(path)
    now = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    ls = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//the Rotation//Team calendars//EN', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH',
          'NAME:' + esc(title), 'X-WR-CALNAME:' + esc(title), 'X-WR-CALDESC:' + esc(about),
          'REFRESH-INTERVAL;VALUE=DURATION:PT6H', 'X-PUBLISHED-TTL:PT6H', 'COLOR:chocolate', 'X-APPLE-CALENDAR-COLOR:#B04B17']
    for m in sorted(matches, key=lambda m: (m['t'], m['id'])):
        uid, b = f"{m['id']}@therotationvb.com", body(m)
        o = old.get(uid)
        stamp, seq = (o[0], o[1]) if o and o[2] == b else (now, o[1] + 1 if o else 0)
        ls += ['BEGIN:VEVENT', 'UID:' + uid, 'DTSTAMP:' + stamp, f'SEQUENCE:{seq}'] + b + ['END:VEVENT']
    ls.append('END:VCALENDAR')
    data = ('\r\n'.join(map(fold, ls)) + '\r\n').encode()
    if not path.exists() or path.read_bytes() != data:
        path.write_bytes(data)
        return 1
    return 0


def main():
    L, M = list(lovb()), list(mlv())
    if len(L) < 50 or len(M) < 50:     # a broken or empty data file must never empty a fan's calendar
        sys.exit(f'Too few matches (LOVB {len(L)}, MLV {len(M)}); calendars left as they were.')
    OUT.mkdir(parents=True, exist_ok=True)
    n = 0
    about = 'Every match with its start time and US channel, from the Rotation. It updates when a match moves.'
    for t in sorted({m['home'] for m in L if not m['home'].endswith('Conference')}):
        n += write('lovb-' + slug(t), LOVB_FULL.get(t, 'LOVB ' + t), about, [m for m in L if t in (m['home'], m['away'])])
    full = {s: f for f, s in MLV_SHORT.items()}
    for t in sorted({m['home'] for m in M}):
        n += write('mlv-' + slug(t), full.get(t, t), about, [m for m in M if t in (m['home'], m['away'])])
    n += write('lovb-all', 'LOVB, all matches', about, L)
    n += write('mlv-all', 'MLV, all matches', about, M)
    print(f'{n} calendar files changed; LOVB {len(L)} matches, MLV {len(M)}; no channel yet: '
          f"{[m['id'] for m in L + M if not m['ch']]}")


main()
