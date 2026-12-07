#!/usr/bin/env python3
"""Who sent this transcript record? One answer for every tool that has to know whether *you* wrote something.

Claude Code writes your messages, other agents' messages, harness notes and tool results all as "user" records, and
each harness marks them differently (or not at all). Every tool that asked "did the person write this?" on its own got
some shape wrong; this is the one place that knows them all.

    from sender import who_sent, is_you
    who_sent(record)                -> 'you', 'peer', 'agent', 'notification', 'scheduled', 'channel', 'program',
                                       'harness', 'tool', or None (not a user turn: an assistant record, a summary...)
    who_sent(record, detail=True)   -> (who, how), e.g. ('you', 'queued'), ('agent', 't3-child'), ('harness', 'compact')
    is_you(record)                  -> who_sent(record) == 'you'

  you           the person at the keyboard: typed, queued mid-turn, a slash command, an interrupt, an accepted
                suggestion; in the CLI, VS Code or T3 Code
  peer          another session's message (cross-session messaging)
  agent         an agent that isn't a peer session: a coordinator's brief to its helper, or T3 Code relaying one
                thread's message or a child thread's completion to another
  notification  a background task or helper finishing (task-notification)
  scheduled     a scheduled task firing (T3 Code's)
  channel       a message from a connected channel
  program       a headless prompt (claude -p, the Agent SDK)
  harness       the harness speaking: system reminders, compact summaries, a slash command's output, restart notices
  tool          a tool result

Records are the parsed JSON lines of ~/.claude/projects/*/*.jsonl: "user" records, and "attachment" records of type
queued_command (a message sent while the agent was busy). Antigravity keeps its conversations in protobuf, not here.

    python3 sender.py --test              # the fixture: one record of every shape seen, each answer checked
    python3 sender.py FILE.jsonl ...      # tally a transcript's user turns by (who, how)
"""
import json, re, sys

WHO = ('you', 'peer', 'agent', 'notification', 'scheduled', 'channel', 'program', 'harness', 'tool')

ORIGIN = {'human': 'you', 'peer': 'peer', 'coordinator': 'agent', 'task-notification': 'notification', 'channel': 'channel'}

# What the text itself says, for records with no origin (T3 Code writes none; older Claude Code didn't either).
# First match wins; each pattern is anchored at the start of the message.
TEXT = [
    (r'\[T3 Code: the agent in T3 thread ', 'agent', 't3-relay'),
    (r'Delegated task \S+ \(.*?\) in child thread \S+ \[\w+\]', 'agent', 't3-child'),
    (r'\[T3 Code: scheduled task ', 'scheduled', 't3-scheduled'),
    (r'Note: the T3 server restarted, and this background work', 'harness', 't3-restart'),
    (r'\[T3 Code: ', 'harness', 't3-other'),
    (r'<cross-session-message[\s>]', 'peer', 'cross-session'),
    (r'<task-notification[\s>]', 'notification', 'task'),
    (r'<local-command-(?:stdout|stderr|caveat)>', 'harness', 'command-output'),
    (r'<system-reminder>', 'harness', 'reminder'),
    (r'This session is being continued from a previous conversation', 'harness', 'compact'),
    (r'<command-name>', 'you', 'command'),
    (r'\[Request interrupted by user', 'you', 'interrupt'),
]
TEXT = [(re.compile(r'\s*' + p), who, how) for p, who, how in TEXT]


def _text(c):
    """a message's text, or None when it is (or carries) a tool result"""
    if isinstance(c, list):
        if any(isinstance(b, dict) and b.get('type') == 'tool_result' for b in c): return None
        return ''.join(b.get('text', '') for b in c if isinstance(b, dict) and b.get('type') == 'text')
    return c if isinstance(c, str) else ''


def who_sent(rec, detail=False):
    out = _who(rec)
    return out if detail or out is None else out[0]


def is_you(rec):
    return who_sent(rec) == 'you'


def _who(rec):
    if not isinstance(rec, dict): return None
    kind, ep = rec.get('type'), rec.get('entrypoint') or ''
    if kind == 'user':
        msg = rec.get('message') or {}
        text, origin, src = _text(msg.get('content')), rec.get('origin'), rec.get('promptSource')
        if text is None or 'toolUseResult' in rec: return 'tool', 'result'
        if rec.get('isCompactSummary'): return 'harness', 'compact'
        if rec.get('isSidechain'): return 'agent', 'sidechain'           # a helper's brief, in an old-style helper transcript
    elif kind == 'attachment' and (rec.get('attachment') or {}).get('type') == 'queued_command':
        a = rec['attachment']
        text, origin, src = _text(a.get('prompt')), a.get('origin'), a.get('commandMode')
        if text is None: return 'tool', 'result'
        if src == 'task-notification' and not origin: return 'notification', 'task'
    else:
        return None
    for rx, who, how in TEXT[:5]:                                       # T3 Code's own turns, whatever else the record says
        if rx.match(text): return who, how
    if isinstance(origin, dict) and origin.get('kind'):
        k = origin['kind']
        if k == 'human':
            for rx, who, how in TEXT:                                   # (a slash command's output can carry his origin)
                if who == 'harness' and rx.match(text): return who, how
            if rec.get('isMeta'): return 'harness', 'meta'               # so can what it prints (/context's table)
            return 'you', {'typed': 'typed', 'queued': 'queued', 'prompt': 'queued'}.get(src, src or 'typed')
        return ORIGIN.get(k, 'harness'), k
    for rx, who, how in TEXT:
        if rx.match(text): return who, how
    if rec.get('isMeta'): return 'harness', 'meta'
    if ep.startswith('sdk') and src == 'sdk': return 'program', 'sdk'   # claude -p, the Agent SDK
    return 'you', {'queued': 'queued', 'prompt': 'queued'}.get(src, 'typed')   # T3 Code and VS Code write no origin for you


# ---------------------------------------------------------------- the fixture
# One record of each shape found in real transcripts (Dec 2026: CLI 2.x, VS Code, T3 Code nightly, Agent SDK), with
# the message text replaced. The counts say how often each shape turned up in a week of one machine's transcripts.
def _u(text, ep='cli', **kw):
    return dict(type='user', entrypoint=ep, message=dict(role='user', content=text), **kw)


def _q(text, ep='cli', **a):
    return dict(type='attachment', entrypoint=ep, attachment=dict(type='queued_command', prompt=text, **a))


H, P = {'kind': 'human'}, {'kind': 'peer'}
TR = [{'type': 'tool_result', 'tool_use_id': 'toolu_x', 'content': 'ok'}]
FIXTURE = [   # (record, expected (who, how), how often seen)
    (_u(TR, toolUseResult={}), ('tool', 'result'), 67349),
    (_u('Can you look at this?', origin=H, promptSource='queued'), ('you', 'queued'), 8422),
    (_u(TR, 't3-code', toolUseResult={}), ('tool', 'result'), 39379),
    (_u('<system-reminder>\nnote\n</system-reminder>', isMeta=True, promptSource='system'), ('harness', 'reminder'), 2977),
    (_u('a peer says hi', origin=P, isMeta=True, promptSource='system'), ('peer', 'peer'), 1784),
    (_q('<task-notification>\n<task-id>b1</task-id>\n</task-notification>', origin={'kind': 'task-notification'}, commandMode='task-notification'),
     ('notification', 'task-notification'), 1177),
    (_u('<task-notification>\n</task-notification>', origin={'kind': 'task-notification'}, promptSource='system'),
     ('notification', 'task-notification'), 1076),
    (_u('Caveat: a meta note', isMeta=True), ('harness', 'meta'), 938),
    (_u('Run the analysis and write the report', 'sdk-cli', promptSource='sdk'), ('program', 'sdk'), 665),
    (_q('Mid-turn note: also check the log', origin=H, commandMode='prompt'), ('you', 'queued'), 650),
    (_u('Fix the button colour', 'claude-vscode', promptSource='sdk'), ('you', 'typed'), 433),
    (_u('[T3 Code: the agent in T3 thread "lead" (t-1) sent this message, not the user.]\nhere is the plan', 't3-code', promptSource='sdk'),
     ('agent', 't3-relay'), 361),
    (_u('Looks good, go ahead', origin=H, promptSource='typed'), ('you', 'typed'), 312),
    (_u('Delegated task node:delegated-task:abc (fuzz) in child thread t-2 [completed]\nreport...', 't3-code', promptSource='sdk'),
     ('agent', 't3-child'), 307),
    (_q('status?', origin=P, commandMode='prompt'), ('peer', 'peer'), 296),
    (_u('<local-command-stdout>done</local-command-stdout>', isMeta=True), ('harness', 'command-output'), 269),
    (_u('<command-name>/model</command-name>\n<command-args></command-args>'), ('you', 'command'), 269),
    (_u('<local-command-caveat>Caveat: the messages below...</local-command-caveat>'), ('harness', 'command-output'), 264),
    (_u('This session is being continued from a previous conversation that ran out of context.', isCompactSummary=True),
     ('harness', 'compact'), 251),
    (_u('Add a test for it', 'claude-vscode', origin=H, promptSource='sdk'), ('you', 'sdk'), 236),
    (_u('hmm the fuzzer is still running eh?', 't3-code', promptSource='sdk'), ('you', 'typed'), 218),
    (_q('<cross-session-message from="x">hello</cross-session-message>', origin=P, commandMode='prompt'), ('peer', 'peer'), 195),
    (_u('an older typed message, before origin existed'), ('you', 'typed'), 120),
    (_u('[Request interrupted by user]'), ('you', 'interrupt'), 96),
    (_u('a summary written as a plain message', isCompactSummary=True), ('harness', 'compact'), 92),
    (_u('an older queued message', promptSource='queued'), ('you', 'queued'), 62),
    (_u('<system-reminder>\nnote\n</system-reminder>', 't3-code', isMeta=True), ('harness', 'reminder'), 40),
    (_q('[T3 Code: the agent in T3 thread "lead" (t-1) sent this message, not the user.]\nwait', 't3-code', commandMode='prompt'),
     ('agent', 't3-relay'), 25),
    (_q('Delegated task node:delegated-task:d (x) in child thread t-3 [failed]\n...', 't3-code', commandMode='prompt'), ('agent', 't3-child'), 25),
    (_q('one more thing', 't3-code', commandMode='prompt'), ('you', 'queued'), 23),
    (_q('<task-notification>\n</task-notification>', commandMode='task-notification'), ('notification', 'task'), 26),
    (_u('<system-reminder>\nsomething\n</system-reminder>'), ('harness', 'reminder'), 16),
    (_u('[T3 Code: scheduled task "scheduled-task:0000" fired]\ncheck the build', 't3-code', promptSource='sdk'),
     ('scheduled', 't3-scheduled'), 8),
    (_u('a channel message', origin={'kind': 'channel'}, isMeta=True, promptSource='system'), ('channel', 'channel'), 6),
    (_u('try the second option', origin=H, promptSource='suggestion_accepted'), ('you', 'suggestion_accepted'), 3),
    (_u('Note: the T3 server restarted, and this background work was stopped.', 't3-code', promptSource='sdk'),
     ('harness', 't3-restart'), 3),
    (_u('<local-command-stdout>ok</local-command-stdout>', origin=H), ('harness', 'command-output'), 1),
    (_u('## Context Usage\n\n**Tokens:** 1k / 1m', origin=H, isMeta=True), ('harness', 'meta'), 1),
    (_u('a brief from the coordinator', isSidechain=True), ('agent', 'sidechain'), 0),
    (_u('a brief', origin={'kind': 'coordinator'}), ('agent', 'coordinator'), 0),
    (dict(type='assistant', message=dict(role='assistant', content='hi')), None, 0),
    (dict(type='summary', summary='x'), None, 0),
]


def test(verbose=False):
    bad = [(r, want, _who(r)) for r, want, _ in FIXTURE if _who(r) != want]
    for r, want, got in bad:
        print('WRONG', json.dumps(r)[:110], 'want', want, 'got', got)
    print(f'{len(FIXTURE) - len(bad)} of {len(FIXTURE)} shapes right')
    return not bad


if __name__ == '__main__':
    if sys.argv[1:] == ['--test']:
        sys.exit(0 if test() else 1)
    from collections import Counter
    n = Counter()
    for path in sys.argv[1:]:
        for line in open(path, errors='replace'):
            try: n[who_sent(json.loads(line), detail=True)] += 1
            except ValueError: pass
    for k, v in n.most_common():
        if k: print(v, *k)
