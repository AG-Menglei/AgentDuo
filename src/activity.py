"""Public Antigravity activity. Do not copy raw events or reasoning to the UI."""
import json
import math
import re
import time


# A tool can read a large file or print environment variables. Keep the list
# complete but bound individual fields before passing them to the desktop.
LIMIT = 8192
CREDENTIAL = re.compile(r'api[_-]?key|secret|password|passwd|token|authorization|cookie|credential|private[_-]?key', re.I)
SECRET = r'[\w.-]*(?:' + CREDENTIAL.pattern + r')[\w.-]*'
ASSIGNMENT = re.compile(r'''(?i)(?<!\w)(["']?''' + SECRET + r'''["']?\s*(?:[:=]\s*|\s+))(?:Bearer\s+|Basic\s+)?(?:"[^"\n]*"|'[^'\n]*'|[^\s,;]+)''')
HIDDEN_FILE = re.compile(r'(?i)(?:^|[/\\\s"\'])(?:\.env(?:\.[\w.-]+)?|[\w.-]*credentials?[\w.-]*|id_(?:rsa|ed25519|ecdsa)|[\w.-]+\.pem)(?:$|[\s/"\'])')
PRIVATE_KEY = re.compile(r'-----BEGIN [^-\n]*PRIVATE KEY-----.*?(?:-----END [^-\n]*PRIVATE KEY-----|\Z)', re.S)
CONTROL = re.compile(r'[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]')
OMIT = '••••••'


def safe_text(value, limit=LIMIT):
    if not isinstance(value, str):
        def filtered(x, depth=0):
            if depth > 16:
                return '…'
            if isinstance(x, dict):
                return {k: OMIT if CREDENTIAL.search(k) or k.lower() in ('env', 'headers', 'thought', 'reasoning', 'thinking')
                        else filtered(v, depth+1) for k, v in x.items()}
            if isinstance(x, list):
                return [filtered(v, depth+1) for v in x]
            return safe_text(x, limit) if isinstance(x, str) else x
        value = json.dumps(filtered(value), ensure_ascii=False, indent=2)
    else:
        value = value[:limit + 512].replace('\r\n', '\n')
        value = PRIVATE_KEY.sub(OMIT, value)
        value = ASSIGNMENT.sub(lambda m: m[1] + OMIT, value)
        value = re.sub(r'(?i)\b(Bearer|Basic)\s+[\w./+=-]+', r'\1 ' + OMIT, value)
        value = re.sub(r'\b(?:sk-[\w-]{12,}|gh[pousr]_[\w-]{12,}|github_pat_[\w-]{12,}|AIza[\w-]{24,})', OMIT, value)
        value = re.sub(r'(https?://)[^/\s@]+@', r'\1' + OMIT + '@', value)
    value = CONTROL.sub(lambda m: '\\u%04x' % ord(m[0]), value)
    value = value.encode('utf-8', 'replace').decode('utf-8')
    return value[:limit] + ('\n…（内容已截断）' if len(value) > limit else '')


def acp_content(items):
    """ACP sends replacement content arrays. Never render embedded media or HTML."""
    parts = []
    for item in items if isinstance(items, list) else ():
        if not isinstance(item, dict):
            continue
        kind = item.get('type')
        content = item.get('content') or {}
        if kind == 'content' and isinstance(content, dict) and content.get('type') == 'text':
            parts.append(str(content.get('text') or ''))
        elif kind == 'diff':
            parts.append('文件 ' + str(item.get('path', '')) + '\n修改前\n' + str(item.get('oldText') or '')
                         + '\n修改后\n' + str(item.get('newText') or ''))
        elif kind == 'terminal':
            parts.append('终端 ' + str(item.get('terminalId', '')))
    return '\n'.join(parts)


class Activity:
    """One reader per stage. Merge partial updates in first-seen order."""
    def __init__(self, publish):
        self.publish = publish
        self.calls = {}
        self.note = ''
        self.serial = 0
        self.anonymous = None
        self.analysis = None

    def message(self, text):
        if isinstance(text, str):
            self.note = (self.note + text)[:LIMIT + 1]

    def change(self, key, **values):
        item = dict(self.calls.get(key) or {'started': time.time()})
        item.update(values)
        if self.calls.get(key) == item:
            return
        item['revision'] = item.get('revision', 0) + 1
        self.calls[key] = item
        self.publish(key, item)

    def advance(self):
        # Only intermediate public responses belong here. The final answer
        # already has its own message. Thought text is never consumed.
        if self.note.strip():
            self.serial += 1
            self.change(('note', self.serial), kind='note', state='done', output=safe_text(self.note))
        self.note = ''
        if self.analysis is not None:
            self.change(self.analysis, state='done')
            self.analysis = None

    def thinking(self, done=False):
        if self.analysis is None:
            self.advance()
            self.serial += 1
            self.analysis = ('analysis', self.serial)
            self.change(self.analysis, kind='analysis', state='running')
        if done:
            self.advance()

    def tool(self, ident, state, name=None, title=None, params=None, output=None, error=None,
             duration=None, locations=None, content=None):
        self.advance()
        if ident is None or ident == '':
            if self.anonymous is None:
                self.serial += 1
                self.anonymous = ('unknown', self.serial)
            key = self.anonymous
            if state in ('done', 'failed', 'cancelled'):
                self.anonymous = None
        else:
            key = ('tool', str(ident))
        old = self.calls.get(key, {})
        if old.get('state') in ('cancelled', 'denied'):
            state = old['state']
        elif error:
            state = 'failed'
        elif old.get('state') == 'failed' or (
                old.get('state') == 'done' and state not in ('failed', 'cancelled')):
            state = old['state']
        values = dict(kind='tool', state=state or old.get('state', 'running'))
        if name and (name != 'other' or not old.get('name')):
            values['name'] = safe_text(name, 120)
        if title:
            values['title'] = safe_text(title, 400)
        if isinstance(params, str) and params.lstrip().startswith(('{', '[')):
            try:
                params = json.loads(params)
            except (ValueError, RecursionError):
                pass
        if params is not None and (params or not old.get('input')):
            values['input'] = safe_text(params)
            if isinstance(params, dict):
                for field in ('CommandLine', 'command', 'commandLine', 'command_line', 'AbsolutePath',
                              'TargetFile', 'DirectoryPath', 'SearchPath', 'Query', 'Pattern',
                              'path', 'file_path', 'filePath', 'query', 'url'):
                    if params.get(field):
                        values['target'] = safe_text(params[field], 320)
                        break
        if isinstance(locations, list):
            paths = [dict(path=loc.get('path'), line=loc.get('line')) for loc in locations
                     if isinstance(loc, dict) and loc.get('path')]
            if paths:
                values['locations'] = safe_text(paths)
                values.setdefault('target', old.get('target') or safe_text(paths[0]['path'], 320))
        for field, value in (('output', output), ('content', content), ('error', error)):
            if value is not None and value != '':
                values[field] = safe_text(value)
        if old.get('sensitive') or any(HIDDEN_FILE.search(values.get(k, old.get(k, '')))
                                       for k in ('target', 'title', 'locations', 'input')):
            for field in ('input', 'output', 'error', 'content', 'title', 'target', 'locations'):
                if field in old or field in values:
                    values[field] = '已隐藏敏感文件内容'
            values['sensitive'] = True
        if isinstance(duration, (float, int)) and 0 <= duration < 1e9 and math.isfinite(duration):
            values['seconds'] = duration
        if values['state'] in ('done', 'failed', 'denied', 'cancelled') and 'finished' not in old:
            values['finished'] = time.time()
        self.change(key, **values)

    def native(self, step):
        typ, state = step.get('step_type'), step.get('state')
        if typ == 'thinking':
            self.thinking(state == 'DONE')
        elif typ == 'agent_response':
            if self.analysis is not None:
                self.advance()
            self.message(step.get('text_delta'))
        elif typ == 'checkpoint':
            self.change(('checkpoint', str(step.get('step_index'))), kind='checkpoint',
                        state='done' if state == 'DONE' else 'running')
        elif typ == 'tool':
            info = step.get('tool_info')
            info = info if isinstance(info, dict) else {}
            status = {'DONE': 'done', 'FAILED': 'failed', 'ERROR': 'failed',
                      'CANCELLED': 'cancelled', 'CANCELED': 'cancelled'}.get(state, 'running')
            self.tool(step.get('step_index'), status, step.get('tool_name') or info.get('name'),
                      params=info.get('parameters'), output=info.get('output'),
                      error=info.get('error') or step.get('error'), duration=step.get('duration_seconds'))

    def acp(self, update):
        kind = update.get('sessionUpdate')
        if kind == 'agent_thought_chunk':
            self.thinking()
        elif kind == 'agent_message_chunk':
            if self.analysis is not None:
                self.advance()
            part = update.get('content') or {}
            if isinstance(part, dict) and part.get('type') == 'text':
                self.message(part.get('text'))
        elif kind == 'plan' and isinstance(update.get('entries'), list):
            self.advance()
            lines = [str(item.get('content')) for item in update['entries']
                     if isinstance(item, dict) and item.get('content')]
            if lines:
                self.serial += 1
                self.change(('plan', self.serial), kind='plan', state='done', output=safe_text('\n'.join(lines)))
        elif kind in ('tool_call', 'tool_call_update'):
            status = {'pending': 'pending', 'in_progress': 'running', 'completed': 'done',
                      'failed': 'failed', 'cancelled': 'cancelled', 'canceled': 'cancelled'}
            self.tool(update.get('toolCallId'), status.get(update.get('status')), update.get('kind'),
                      update.get('title'), update.get('rawInput'), update.get('rawOutput'),
                      update.get('error'), locations=update.get('locations'), content=acp_content(update.get('content')))
