"""agents.py — what every Claude Code session on this machine is doing, read from the tails of their transcripts.

Read-only: it looks at ~/.claude/projects/*/*.jsonl (and each session's subagents/) and never writes there.
  scan() -> [Agent]   one per recently active session or running subagent (and Antigravity's conversations, below)
Agent.state is one of
  'think'   between steps (thinking, or a tool result just came back)
  'tool'    running a tool (Agent.tool says which). A tool call only reaches the transcript once it finishes, so
            while one runs this shows the last tool used (after 12 s of quiet); a tool waiting for your permission
            looks the same
  'ask'     asked you a question (AskUserQuestion / ExitPlanMode is pending), or is waiting at a permission prompt or
            dialog (the live session record says so; Agent.tool is then what it waits for, e.g. 'permission prompt')
  'limit'   hit a usage limit (Agent.tool: e.g. 'resets 5:30pm'); until the reset, or until you write again
  'error'   the API failed (529 overloaded, 500...) and the turn stopped; for ten minutes, or until you write again
  'done'    turn finished in the last DONE_S seconds
  'free'    turn finished, waiting for you
  'asleep'  nothing for SLEEP_S seconds
Agent.flag is the session's own 🚩 line, if its newest turn-end has one (a line that starts and ends with 🚩: it's
waiting on you for that) and you haven't written to it since; else None. A peer's message doesn't clear it.
"""
import calendar, glob, hashlib, json, os, re, time

ROOT = os.path.expanduser('~/.claude/projects')
LIVE = os.path.expanduser('~/.claude/sessions')       # <pid>.json for each running Claude Code process
DONE_S, SLEEP_S = 25, 20 * 60
SKIP = {'last-prompt', 'custom-title', 'agent-name', 'mode', 'permission-mode', 'atis-latch', 'bridge-session',
        'attachment', 'file-history-snapshot', 'queue-operation', 'summary', 'progress'}
ASK_TOOLS = {'AskUserQuestion', 'ExitPlanMode'}
FRAME = (re.compile(r'coordinate frame: (\d+)x(\d+)'), re.compile(r'captured screenshot \((\d+)x(\d+)'))   # what a browser screenshot's coordinates are in (a scaled one says so)


class Agent:
    def __init__(self, **kw): self.__dict__.update(kw)

    def __repr__(self):
        return '<%s %s %s%s age=%ds>' % (self.kind, self.name, self.state, ':' + self.tool if self.tool else '', self.age)


_cache = {}      # path -> (mtime, size, parsed)


def _tail_entries(path, want=40):
    """the last `want` parseable entries, newest first (grows the read window until it has them)"""
    size = os.path.getsize(path)
    n = 64 * 1024
    while True:
        with open(path, 'rb') as f:
            f.seek(max(0, size - n)); buf = f.read()
        lines = buf.split(b'\n')
        if size > n: lines = lines[1:]               # first line is probably cut
        out = []
        for ln in reversed(lines):
            if not ln.strip(): continue
            try: out.append(json.loads(ln))
            except ValueError: continue
            if len(out) >= want: break
        if len(out) >= want or n >= size or n >= 16 * 1024 * 1024: return out
        n *= 4


def _parse(path):
    st = os.stat(path)
    c = _cache.get(path)
    if c and c[0] == st.st_mtime and c[1] == st.st_size: return c[2]
    ents = _tail_entries(path)
    state, tool, last_tool, model, title, aname, cwd = None, None, None, None, None, None, None
    last_use, frame = None, None                      # the newest tool call (id, name, input, when); the newest screenshot's frame
    sends = []                                        # recent SendMessage calls: (tool_use id, to, timestamp)
    ai, entry, until = None, None, None
    for e in ents:                                    # newest first
        t = e.get('type')
        if t == 'custom-title' and title is None: title = e.get('customTitle')
        if t == 'agent-name' and aname is None: aname = e.get('agentName')
        if cwd is None and e.get('cwd'): cwd = e['cwd']
        if t == 'ai-title' and ai is None: ai = e.get('aiTitle')
        if entry is None and e.get('entrypoint'): entry = e['entrypoint']
        m = e.get('message') or {}
        if model is None and t == 'assistant' and m.get('model') and not m['model'].startswith('<'): model = m['model']
        if t == 'assistant':
            for b in (m.get('content') or []):
                if isinstance(b, dict) and b.get('type') == 'tool_use' and b.get('name') == 'SendMessage':
                    sends.append((b.get('id'), str((b.get('input') or {}).get('to', '')), e.get('timestamp', '')))
        if last_tool is None and t == 'assistant':
            lu = [b for b in (m.get('content') or []) if isinstance(b, dict) and b.get('type') == 'tool_use']
            if lu:
                last_tool = lu[-1].get('name')
                last_use = dict(id=lu[-1].get('id'), name=last_tool, input=lu[-1].get('input') or {}, at=_when(e.get('timestamp')))
        if frame is None and t == 'user' and isinstance(m.get('content'), list):
            for b in m['content']:
                if isinstance(b, dict) and b.get('type') == 'tool_result':
                    txt = json.dumps(b.get('content'))[:4000]
                    f = FRAME[0].search(txt) or FRAME[1].search(txt)
                    if f: frame = (int(f.group(1)), int(f.group(2)))
        if state is not None or t in SKIP: continue
        c = m.get('content')
        if t == 'assistant' and e.get('isApiErrorMessage'):
            state, tool, until = _api_error(e, m)
        elif t == 'assistant':
            uses = [b for b in (c or []) if isinstance(b, dict) and b.get('type') == 'tool_use']
            if uses:
                tool = uses[-1].get('name'); state = 'ask' if tool in ASK_TOOLS else 'tool'
            elif m.get('stop_reason') == 'end_turn': state = 'free'
            else: state = 'think'
        elif t == 'user':
            if isinstance(c, str) and c.startswith('[Request interrupted'): state = 'free'
            elif isinstance(c, list) and any(isinstance(b, dict) and b.get('type') == 'text' and str(b.get('text', '')).startswith('[Request interrupted') for b in c): state = 'free'
            else: state = 'think'
        elif t == 'system':
            if e.get('subtype') == 'turn_duration': state = 'free'
    if entry is None: entry = _head_entry(path)    # the tail can be all metadata (artifact monitors, cost-state...)
    if model is None: model = _last_model(path)    # (and a resumed session's tail has no reply in it yet)
    parsed = dict(state=state or 'free', tool=tool if state in ('tool', 'ask', 'limit', 'error') else None, until=until, last_tool=last_tool, last_use=last_use, frame=frame, sends=sends, ai=ai, entry=entry, model=model or '', title=title,
                  aname=aname, cwd=cwd)
    _cache[path] = (st.st_mtime, st.st_size, parsed)
    return parsed


def _when(ts):
    try: return calendar.timegm(time.strptime(ts[:19], '%Y-%m-%dT%H:%M:%S'))
    except (TypeError, ValueError): return time.time()


def _api_error(e, m):
    """a synthetic assistant message saying the API failed: ('limit' | 'error', what to show, until when)"""
    txt = ' '.join(str(b.get('text', '')) for b in (m.get('content') or []) if isinstance(b, dict))
    at = _when(e.get('timestamp'))
    if e.get('error') == 'rate_limit':
        r = re.search(r'resets\s+(\d{1,2})(?::(\d\d))?\s*([ap]m)', txt, re.I)
        if r:                                         # the next such clock time after the message, local time
            h = int(r.group(1)) % 12 + (12 if r.group(3).lower() == 'pm' else 0)
            lt = time.localtime(at)
            until = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, h, int(r.group(2) or 0), 0, 0, 0, -1))
            if until <= at: until += 86400
            return 'limit', 'back at %s:%s%s' % (r.group(1), r.group(2) or '00', r.group(3).lower()), until
        if 'credit' in txt.lower(): return 'limit', 'needs usage credits', at + 12 * 3600
        return 'limit', 'usage limit', at + 5 * 3600
    r = re.search(r'API Error:\s*(\d{3})\s*([A-Za-z ]{0,24})', txt)
    what = ('%s %s' % (r.group(1), r.group(2).strip().split('.')[0])).strip() if r else ('connection lost' if 'onnection' in txt else 'API error')
    return 'error', what.lower(), at + 600


_work = {}       # path -> [offset, last timestamp, {date: seconds}]
_TS = re.compile(rb'"timestamp":"([0-9T:-]{19})')


def work_today(path):
    """seconds this session spent working today: the gaps of under two minutes between its transcript entries,
    by local date (read incrementally; turn_duration records alone miss turns)"""
    w = _work.setdefault(path, [0, None, {}])
    try:
        size = os.path.getsize(path)
        if size < w[0]: w[:] = [0, None, {}]
        if size > w[0]:
            with open(path, 'rb') as f:
                f.seek(w[0]); buf = f.read(size - w[0])
            cut = buf.rfind(b'\n') + 1; w[0] += cut
            for ln in buf[:cut].split(b'\n'):
                r = _TS.search(ln)
                if not r: continue
                t = _when(r.group(1).decode())
                if w[1] is not None and 0 < t - w[1] < 120:
                    d = time.strftime('%Y-%m-%d', time.localtime(t))
                    w[2][d] = w[2].get(d, 0) + t - w[1]
                if w[1] is None or t > w[1]: w[1] = t
    except OSError:
        pass
    return w[2].get(time.strftime('%Y-%m-%d'), 0)


_names = {}
_born = {}
_entry = {}
_model = {}
_flags = {}     # path -> (size, the 🚩 line or None)


def _last_model(path):
    """the model of the newest reply anywhere in the transcript, reading back from the end (once per file size)"""
    try: size = os.path.getsize(path)
    except OSError: return None
    if _model.get(path, (None,))[0] == size: return _model[path][1]
    model, n = None, 256 * 1024
    with open(path, 'rb') as f:
        while model is None:
            f.seek(max(0, size - n)); buf = f.read()
            for ln in reversed(buf.split(b'\n')):
                if b'"assistant"' not in ln or b'"model"' not in ln: continue
                try: e = json.loads(ln)
                except ValueError: continue
                m = (e.get('message') or {}).get('model') or ''
                if e.get('type') == 'assistant' and m and not m.startswith('<'): model = m; break
            if n >= size: break
            n *= 4
    _model[path] = (size, model)
    return model


FLAG = '\U0001F6A9'


def _flag_line(text):
    """the last line of a reply that starts and ends with 🚩 (outside code fences, markdown emphasis and a short emoji
    sign-off after it aside), without the flags"""
    out, fence = None, False
    for ln in text.split('\n'):
        s = ln.strip()
        if s.startswith('```'): fence = not fence; continue
        s = s.strip('*_ ')
        if fence or not s.startswith(FLAG) or s.count(FLAG) < 2: continue
        body, tail = s[1:].rsplit(FLAG, 1)
        if len(tail) > 8 or any(ch.isalnum() for ch in tail): continue     # a sign-off after it is fine (" 🌻"), more words aren't
        out = body.strip('*_ ').strip() or out
    return out


def _human(e):
    """a message Mark wrote (or an interrupt, or a slash command): not a tool result, a peer's message or a harness note"""
    if e.get('type') != 'user' or e.get('isMeta') or e.get('isCompactSummary') or e.get('isSidechain'): return False
    o = e.get('origin')
    if isinstance(o, dict) and o.get('kind'): return o['kind'] == 'human'
    c = (e.get('message') or {}).get('content')
    if isinstance(c, list):
        if any(isinstance(b, dict) and b.get('type') == 'tool_result' for b in c): return False
        c = ''.join(b.get('text', '') for b in c if isinstance(b, dict))
    return isinstance(c, str) and not T3_RELAYED.match(c)   # T3 Code gives no origin, and relays agents' messages as user turns


# T3 Code's own turns, which carry no origin: another agent's message to this thread ("[T3 Code: the agent in T3
# thread …"), a scheduled task firing ("[T3 Code: scheduled task …"), a child thread's completion, and its restart notice
T3_RELAYED = re.compile(r'\s*(?:\[T3 Code: |Delegated task \S+ \(.*?\) in child thread \S+ \[\w+\]'
                        r'|Note: the T3 server restarted, and this background work)')


def _flag(path):
    """Agent.flag: the 🚩 line of the newest finished turn, unless Mark has written since (once per file size)"""
    try: size = os.path.getsize(path)
    except OSError: return None
    if _flags.get(path, (None,))[0] == size: return _flags[path][1]
    flag, n, done = None, 256 * 1024, False
    with open(path, 'rb') as f:
        while not done:
            f.seek(max(0, size - n)); buf = f.read()
            lines = buf.split(b'\n')
            if size > n: lines = lines[1:]
            mid, texts = None, []
            for ln in reversed(lines):
                if b'"user"' not in ln and b'"assistant"' not in ln: continue
                try: e = json.loads(ln)
                except ValueError: continue
                m = e.get('message') or {}
                if mid is not None:                       # gathering the rest of that reply (one entry per block)
                    if e.get('type') == 'assistant' and m.get('id') == mid:
                        texts += [b.get('text', '') for b in m.get('content') or [] if isinstance(b, dict) and b.get('type') == 'text']
                        continue
                    done = True; break
                if _human(e): done = True; break          # he has written since: nothing waiting
                if e.get('type') == 'assistant' and m.get('stop_reason') == 'end_turn' and not e.get('isApiErrorMessage'):
                    mid = m.get('id') or object()
                    texts = [b.get('text', '') for b in m.get('content') or [] if isinstance(b, dict) and b.get('type') == 'text']
            else:
                if mid is not None and n >= size: done = True
            if mid is not None and (done or n >= size):
                flag = _flag_line('\n'.join(reversed(texts))); done = True
            if n >= size or n >= 16 * 1024 * 1024: done = True
            n *= 4
    _flags[path] = (size, flag)
    return flag


def _head_entry(path):
    """how the session was started ('cli', 'sdk-...', ...), from the first entry that says (it doesn't change)"""
    if path in _entry: return _entry[path]
    entry = None
    try:
        with open(path) as f:
            for ln, _ in zip(f, range(50)):
                if '"entrypoint"' not in ln: continue
                try: entry = json.loads(ln).get('entrypoint')
                except ValueError: continue
                if entry: break
    except OSError:
        pass
    if entry: _entry[path] = entry
    return entry


def _first_time(path):
    """when the transcript began (its first timestamp); a stable order for the line (ctime changes on every write)"""
    if path in _born: return _born[path]
    t = None
    try:
        with open(path) as f:
            for ln, _ in zip(f, range(50)):
                ts = json.loads(ln).get('timestamp') if '"timestamp"' in ln else None
                if ts:
                    t = time.mktime(time.strptime(ts[:19], '%Y-%m-%dT%H:%M:%S')); break
    except (OSError, ValueError):
        pass
    _born[path] = t or os.path.getmtime(path)
    return _born[path]


def _whole_file_names(path):
    """the latest customTitle / agentName anywhere in the transcript (once per session; the tail may not have one)"""
    if path in _names: return _names[path]
    title = aname = ai = None
    try:
        with open(path, 'rb') as f:
            for ln in f:
                if b'"custom-title"' in ln or b'"agent-name"' in ln or b'"ai-title"' in ln:
                    try: e = json.loads(ln)
                    except ValueError: continue
                    title = e.get('customTitle') or title; aname = e.get('agentName') or aname
                    ai = e.get('aiTitle') or ai
    except OSError: pass
    _names[path] = (title, aname, ai)
    return title, aname, ai


def _look(model, sid, kind):
    """which sprite: a stable variant per session. The chibi stands for the agent, not the exact model: the big
    models (Opus, Fable, anything new) share the chibi Opus, so a session that switches between them keeps its face;
    Haiku and Sonnet (and a session whose model isn't known yet) get a Haiku"""
    h = int(hashlib.sha1(sid.encode()).hexdigest(), 16)
    if model and 'haiku' not in model and 'sonnet' not in model: return 'opus%d' % (h % 8)
    return 'haiku%02d' % (h % 12)


def live_sessions():
    """sessionId -> the running process's record (name, status 'busy'/'idle'/..., pid, socket), for live pids only"""
    out = {}
    for f in glob.glob(os.path.join(LIVE, '*.json')):
        try:
            d = json.load(open(f)); pid = int(d['pid'])
            os.kill(pid, 0)
            if d.get('procStart') and open('/proc/%d/stat' % pid).read().rsplit(')', 1)[1].split()[19] != str(d['procStart']):
                continue                              # the pid was reused (a record left from before a reboot)
        except (OSError, ValueError, KeyError, IndexError):
            continue
        out[d.get('sessionId')] = d
    return out


_t3 = [0.0, False]


def t3_running(now=None):
    """is T3 Code open? Its sessions (Claude Code with entrypoint 't3-code', and its Antigravity conversations) have no
    entry in the live registry, so this is how we know they've closed: no process running from its AppImage (the app, its
    node server, or the `t3` CLI's mount). Checked at most every 5 s"""
    now = now or time.time()
    if now - _t3[0] < 5: return _t3[1]
    hit = False
    for d in os.listdir('/proc'):
        if not d.isdigit(): continue
        try: exe = os.readlink('/proc/%s/exe' % d)   # the executable, not the arguments: a shell command may mention T3
        except OSError: continue
        if '/.mount_T3-Co' in exe or (os.path.basename(exe).startswith('T3-Code') and exe.endswith('.AppImage')): hit = True; break
    _t3[:] = [now, hit]
    return hit


T3_STATE = os.path.expanduser('~/.t3/userdata/statev2.sqlite')
T3_ASK = {'command': 'command approval', 'file-change': 'file approval', 'user_input': 'input needed'}
_t3_wait = [0.0, {}]


def t3_waiting(now=None):
    """T3 Code's open approval requests (its threads stall on these): {'ag:<conversation id>' or 'title:<thread title>': what
    it asks}, from its own state db, where a request is 'pending' until answered. Empty when T3 is closed. Every 2 s at most"""
    now = now or time.time()
    if now - _t3_wait[0] < 2: return _t3_wait[1]
    out = {}
    if t3_running(now) and os.path.exists(T3_STATE):
        try:
            with _ag_db(T3_STATE) as c:
                rows = c.execute("select r.kind, r.provider_turn_id, t.title from orchestration_v2_projection_runtime_requests r "
                                 "left join orchestration_v2_projection_threads t on t.thread_id = r.thread_id "
                                 "where r.status in ('pending', 'waiting')").fetchall()
        except Exception: rows = []
        for kind, turn, title in rows:
            what = T3_ASK.get(kind, 'permission prompt')
            m = re.search(r'antigravity%3A([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})', turn or '')
            if m: out['ag:' + m.group(1)] = what
            if title: out['title:' + title] = what
    _t3_wait[:] = [now, out]
    return out


_t3_names = [0.0, {}]
_t3_settled = {}                                       # T3 thread title -> when it settled (epoch s); filled with the names
_t3_subs = set()                                       # titles and ids of T3 threads that are another agent's subagent (helpers)
T3_SETTLED_S = 60                                      # a settled thread (a finished T3 subagent) stays this long, then goes
_UUID = r'([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})'


def t3_ag_threads(now=None):
    """{Antigravity conversation id: (T3 thread id, its title, its model)}: the name you gave the thread in T3, which is
    better than the conversation's own generated title, and the model picked for it (Antigravity can run Claude too).
    From T3's provider turns and threads. Every 10 s at most"""
    now = now or time.time()
    if now - _t3_names[0] < 10: return _t3_names[1]
    out = {}
    if t3_running(now) and os.path.exists(T3_STATE):
        try:
            with _ag_db(T3_STATE) as c:
                rows = c.execute("select x.pid, x.thread_id, t.title from ("
                                 "select provider_turn_id as pid, thread_id from orchestration_v2_projection_provider_turns "
                                 "where provider_turn_id like '%antigravity%' union "
                                 "select provider_thread_id, thread_id from orchestration_v2_projection_provider_threads "
                                 "where provider = 'antigravity') x "
                                 "join orchestration_v2_projection_threads t on t.thread_id = x.thread_id").fetchall()
                models, settled = {}, {}
                subs = {r[0] for r in c.execute("select child_thread_id from orchestration_v2_projection_subagents "
                                                "where child_thread_id is not null")}
                for tid, title, model, st in c.execute("select thread_id, title, json_extract(payload_json, '$.modelSelection.model'), "
                                                        "json_extract(payload_json, '$.settledAt') from orchestration_v2_projection_threads"):
                    models[tid] = model
                    if st and title: settled[title] = _iso(st)
                    if tid in subs and title: subs.add(title)
        except Exception: rows, models, settled, subs = [], {}, {}, set()
        _t3_settled.clear(); _t3_settled.update(settled)
        _t3_subs.clear(); _t3_subs.update(subs)
        for pid, tid, title in rows:
            m = re.search(r'(?:antigravity%3A|native-thread:)' + _UUID, pid or '')
            if m and title: out[m.group(1)] = (tid, title, models.get(tid) or '')
    _t3_names[:] = [now, out]
    return out


def _iso(ts):
    try: return calendar.timegm(time.strptime(ts[:19], '%Y-%m-%dT%H:%M:%S'))
    except (TypeError, ValueError): return None


def t3_helper(key, now=None):
    """is this T3 thread (by title or thread id) a subagent another agent started? Its 🚩 lines are for that agent, not
    for you, so they don't pop it up (a permission prompt still does: that one is yours)"""
    t3_ag_threads(now)
    return key in _t3_subs


def t3_settled(name, now=None):
    """has T3 settled this thread (by title) more than T3_SETTLED_S ago? Then it's off the row"""
    t3_ag_threads(now)
    st = _t3_settled.get(name)
    return bool(st and (now or time.time()) - st > T3_SETTLED_S)


FAKE_FLAGS = os.path.expanduser('~/.cache/ohaiku/fake-flags.json')
FAKE_ASKS = os.path.expanduser('~/.cache/ohaiku/fake-asks.json')     # and a stall: {"session name": "command approval"}   # for testing the pop-up: {"session name": "the flag"}


def scan(within=2 * 3600, now=None):
    now = now or time.time()
    out = []
    try: fake = json.load(open(FAKE_FLAGS))
    except (OSError, ValueError): fake = {}
    live = live_sessions()
    for path in glob.glob(os.path.join(ROOT, '*', '*.jsonl')):
        try: mt = os.path.getmtime(path)
        except OSError: continue
        sid = os.path.basename(path)[:-6]
        L = live.get(sid)
        if now - mt > within and not L: continue
        try: p = _parse(path)
        except OSError: continue
        if not L and (p['entry'] == 'cli' or (p['entry'] or '').startswith('sdk')): continue   # a command-line or headless (-p, Agent SDK) session whose process has exited: closed
        if not L and p['entry'] == 't3-code' and not t3_running(now): continue   # T3 Code's, and T3 is closed
        title, aname, ai = p['title'], p['aname'], p['ai']
        if not title and not aname:
            t2, a2, ai2 = _whole_file_names(path); title, aname, ai = t2, a2, ai or ai2
        tf = os.path.join(os.path.dirname(path), sid, 'custom-title.json')
        if not title and os.path.exists(tf):
            try: title = json.load(open(tf)).get('customTitle')
            except (OSError, ValueError): pass
        if L and L.get('name'): title = L['name']
        name = title or aname or ai or (os.path.basename(p['cwd']) if p['cwd'] else sid[:8])
        if p['entry'] == 't3-code' and t3_settled(name, now): continue      # a T3 subagent, finished and settled
        age = now - mt
        state = p['state']
        tool = p['tool']
        if p['entry'] == 't3-code' and 'title:' + name in t3_waiting(now):   # T3 holds its approval prompts itself
            state, tool = 'ask', t3_waiting(now)['title:' + name]
        elif L:                                       # the process says what it's doing right now
            st = L.get('status')
            if st == 'idle' and state in ('think', 'tool'): state = 'free'
            elif st == 'busy' and state == 'free': state = 'think'
            elif st == 'waiting': state, tool = 'ask', L.get('waitingFor') or 'waiting'   # a permission prompt, a dialog...
            elif st == 'shell' and state in ('think', 'tool'): state = 'free'               # idle, with a shell open
        elif state in ('think', 'tool') and age > 15 * 60: state = 'free'          # stalled, or closed mid-turn
        elif state == 'think' and age > 12 and p['last_tool']: state, tool = 'tool', p['last_tool']   # (see above)
        if state in ('limit', 'error') and p['until'] and now > p['until']: state, tool = 'free', None   # it has reset
        if state == 'free': state = 'done' if age < DONE_S else ('asleep' if age > SLEEP_S else 'free')
        out.append(Agent(kind='session', id=sid, parent=None, name=name, names=[n for n in (title, aname) if n], state=state, cwd=p['cwd'] or '',
                         sends=p['sends'], pid=int(L['pid']) if L else None, sock=(L or {}).get('messagingSocketPath'), live=bool(L), tool=tool, last_tool=p['last_tool'], last_use=p['last_use'], frame=p['frame'], model=p['model'],
                         age=age, look=_look(p['model'], sid, 'session'), born=_first_time(path), today=work_today(path), flag=fake.get(name) or (None if p['entry'] == 't3-code' and t3_helper(name, now) else _flag(path))))
        # subagents: shown while they run, and briefly once they finish
        for sp in glob.glob(os.path.join(os.path.dirname(path), sid, 'subagents', 'agent-*.jsonl')):
            try: smt = os.path.getmtime(sp)
            except OSError: continue
            if now - smt > 600: continue
            try: q = _parse(sp)
            except OSError: continue
            sage = now - smt
            sst, stool = q['state'], q['tool']
            if q['last_tool'] == 'SubagentHandback': sst = 'free'          # its final call; no end_turn follows
            elif sst == 'think' and sage > 12 and q['last_tool']: sst, stool = 'tool', q['last_tool']
            if sst == 'free':
                if sage > 8: continue
                sst = 'done'
            elif sage > 300: continue                     # stalled or killed
            aid = os.path.basename(sp)[:-6]
            desc = ''
            try: desc = json.load(open(sp[:-6] + '.meta.json')).get('description', '')
            except (OSError, ValueError): pass
            out.append(Agent(kind='sub', id=aid, parent=sid, name=desc or 'helper', names=[n for n in (title, aname) if n], state=sst, cwd=p['cwd'] or '', sends=q['sends'], pid=None, sock=None, live=False, tool=stool, last_tool=q['last_tool'],
                             model=q['model'], age=sage, look=_look(q['model'], aid, 'sub'), born=_first_time(sp), today=0, flag=None))
    out += antigravity(now, within)
    try: asks = json.load(open(FAKE_ASKS))
    except (OSError, ValueError): asks = {}
    for a in out:
        if a.name in asks: a.state, a.tool = 'ask', asks[a.name]
    return out


# --- Gemini's Antigravity (the IDE, its CLI `agy`, or `agy acp` under another app such as T3 Code) ----------------
# Each app-data dir keeps conversation_summaries.db (a row per conversation: title, status, times) and
# conversations/<id>.db (its steps: a type and a status code each). Read-only; a database without a -wal is opened
# immutable so that reading it creates nothing beside it. The codes are the protobuf enums in agy (checked Dec 2026).
_ag_born = {}     # conversation id -> when ohaiku first saw it (its place in the row)
AG_ROOTS = ('~/.gemini/antigravity*', '~/.t3/userdata/providers/antigravity/*/*')
AG_RUN = {'CASCADE_RUN_STATUS_RUNNING', 'CASCADE_RUN_STATUS_BUSY', 'CASCADE_RUN_STATUS_CANCELING'}
AG_LIVE = {1, 2, 8, 9, 11}                            # step status: pending, running, generating, waiting, queued
AG_WAITING, AG_ERROR = 9, 17                          # (status) waiting on you; (type) an error message
AG_TOOLS = {21: 'Bash', 28: 'Bash', 65: 'Bash', 100: 'Bash', 112: 'Bash', 8: 'Read', 13: 'Read', 47: 'Read', 52: 'Read',
            129: 'Read', 31: 'WebFetch', 5: 'Edit', 24: 'Edit', 86: 'Edit', 126: 'Edit', 7: 'Grep', 9: 'Grep', 25: 'Grep',
            54: 'Grep', 73: 'Grep', 33: 'WebSearch', 85: 'Agent', 127: 'Agent', 38: 'mcp__antigravity', 138: 'AskUserQuestion'}
AG_NAMED = {'run_command': 'Bash', 'read_file': 'Read', 'view_file': 'Read', 'edit_file': 'Edit', 'write_file': 'Edit',
            'create_file': 'Edit', 'grep_search': 'Grep', 'find_by_name': 'Grep', 'list_dir': 'Grep', 'search_web': 'WebSearch',
            'read_url_content': 'WebFetch', 'manage_task': 'TodoWrite'}


def _ag_db(f):
    import sqlite3
    return sqlite3.connect('file:%s?mode=ro%s' % (f, '' if os.path.exists(f + '-wal') else '&immutable=1'), uri=True, timeout=.2)


def _ag_time(ts):
    """'2026-12-01 15:46:43.89686923+00:00' -> epoch seconds"""
    try: return calendar.timegm(time.strptime(str(ts)[:19], '%Y-%m-%d %H:%M:%S'))
    except ValueError: return 0


def _pb_strings(b, depth=0):
    """the UTF-8 strings in a protobuf message, found by walking its fields (sub-messages too); [] if it isn't one"""
    out, i, n = [], 0, len(b)
    def varint(i):
        v, k = 0, 0
        while i < n:
            c = b[i]; i += 1; v |= (c & 0x7f) << k; k += 7
            if c < 0x80: return v, i
        raise ValueError
    try:
        while i < n:
            key, i = varint(i); wt = key & 7
            if key >> 3 == 0: raise ValueError
            if wt == 0: _, i = varint(i)
            elif wt == 1: i += 8
            elif wt == 5: i += 4
            elif wt == 2:
                ln, i = varint(i)
                if i + ln > n: raise ValueError
                chunk = b[i:i + ln]; i += ln
                sub = _pb_strings(chunk, depth + 1) if depth < 6 and ln > 1 else []
                if sub: out += sub
                else:
                    try: out.append(chunk.decode('utf-8'))
                    except UnicodeDecodeError: pass
            else: raise ValueError
        if i != n: raise ValueError
    except (ValueError, IndexError):
        return []
    return out


def _ag_flag(f):
    """Agent.flag for an Antigravity conversation: the 🚩 line of its newest reply (a planner response), unless your
    message came after it"""
    try:
        with _ag_db(f) as c: rows = c.execute('select step_type, step_payload from steps where step_type in (14, 15) order by idx desc limit 1').fetchall()
    except Exception: return None
    if not rows or rows[0][0] != 15: return None
    texts = [t for t in _pb_strings(rows[0][1] or b'') if FLAG in t]
    return _flag_line(max(texts, key=len)) if texts else None


def _ag_step(f):
    """(state, tool) from a conversation's newest steps"""
    try:
        with _ag_db(f) as c: rows = c.execute('select step_type, status, substr(step_payload, 1, 120) from steps order by idx desc limit 4').fetchall()
    except Exception: return None, None
    for typ, st, pay in rows:
        if typ in (14, 23, 90, 101): continue         # your message, a checkpoint, the harness's own notes
        tool = AG_TOOLS.get(typ)
        if typ == 132:                                # a generic tool call: its name is near the front ('call_..', 'run_command')
            names = re.findall(rb'[a-z][a-z_]{2,40}', pay or b'')
            n = next((x.decode() for x in names if not x.startswith(b'call_')), '')
            tool = AG_NAMED.get(n) or ('mcp__' + n if n.startswith('mcp') else 'TodoWrite' if n else None)
        if st == AG_WAITING: return 'ask', 'permission prompt' if tool != 'AskUserQuestion' else tool
        if typ == AG_ERROR: return 'error', 'error'
        if st in AG_LIVE: return ('tool', tool) if tool else ('think', None)
        return 'think', None                          # the last step is finished: between steps
    return 'think', None


def antigravity(now, within=2 * 3600):
    out = []
    for root in AG_ROOTS:
        if root.startswith('~/.t3/') and not t3_running(now): continue   # T3's conversations close with it
        for d in glob.glob(os.path.expanduser(root)):
            sf = os.path.join(d, 'conversation_summaries.db')
            if not os.path.exists(sf): continue
            try:
                with _ag_db(sf) as c:
                    rows = c.execute('select conversation_id, title, last_modified_time, status, workspace_uris, killed, '
                                     'parent_conversation_id, nesting_depth from conversation_summaries').fetchall()
            except Exception: continue
            for cid, title, lm, status, ws, killed, parent, depth in rows:
                f = os.path.join(d, 'conversations', cid + '.db')
                mt = max([_ag_time(lm)] + [os.path.getmtime(x) for x in (f, f + '-wal') if os.path.exists(x) and os.path.getsize(x)])   # (an empty -wal: any reader's open touches it)
                running = status in AG_RUN
                ask = t3_waiting(now).get('ag:' + cid) if root.startswith('~/.t3/') else None   # stalled on an approval in T3
                if killed or (now - mt > (600 if depth else within) and not running and not ask): continue
                state, tool = ('ask', ask) if ask else _ag_step(f) if running else ('free', None)
                age = now - mt
                if state == 'free': state = 'done' if age < DONE_S else ('asleep' if age > SLEEP_S else 'free')
                wsn = os.path.basename(re.sub(r'["\]\[/]+$', '', str(ws or '')).rstrip('/'))
                name = (title or '').strip() or wsn or 'Antigravity'
                t3 = t3_ag_threads(now).get(cid) if root.startswith('~/.t3/') else None
                sub = bool(depth and parent)
                out.append(Agent(kind='sub' if sub else 'session', id='ag:' + cid, parent=('ag:' + parent) if sub else None, name=name,
                                 names=[name], state=state, cwd=wsn, sends=[], pid=None, sock=None, live=running, tool=tool, last_tool=tool,
                                 last_use=None, frame=None, model='gemini', age=age, look='look-antigravity', born=_ag_born.setdefault(cid, mt),
                                 today=0, flag=None if sub or (t3 and t3_helper(t3[0], now)) else _ag_flag(f), harness='antigravity'))
                if t3:
                    out[-1].t3 = t3
                    if 'claude' in t3[2]:                     # Claude, run by Antigravity: the chibi Opus in Antigravity's ears, clip and scarf
                        out[-1].model, out[-1].look = t3[2], 'look-antigravity-claude'
    fresh = {}                                        # a conversation listed under two app-data dirs: the fresher entry
    for a in out:
        if a.id not in fresh or a.age < fresh[a.id].age: fresh[a.id] = a
    out = list(fresh.values())
    # the T3 thread's name, for the newest of its conversations (T3 may start a fresh one for the same thread)
    newest = {}
    for a in out:
        t3 = getattr(a, 't3', None)
        if t3 and (t3[0] not in newest or a.age < newest[t3[0]].age): newest[t3[0]] = a
    for a in newest.values(): a.name = a.t3[1]; a.names = [a.t3[1]]
    return [a for a in out if not (getattr(a, 't3', None) and t3_settled(a.t3[1], now))]


if __name__ == '__main__':
    for a in sorted(scan(), key=lambda a: a.born): print(a)
