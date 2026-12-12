"""Cached chat client for vLLM OpenAI-compatible endpoints (stdlib only).

Every call is content-addressed by (endpoint name, served model, messages, params) and stored under
results/calls/<model>/<sha>.json with latency and token usage, so any result can be replayed
without a GPU (`HC2_OFFLINE=1` forbids network calls and fails on cache misses).
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CALLS = REPO / 'results' / 'calls'
ENDPOINTS = Path(os.environ.get('HC2_ENDPOINTS', 'endpoints'))
_lock = threading.Lock()


class CacheMiss(RuntimeError):
    pass


# Per-model chat-template switches for "thinking" on/off. Muse-Glimmer has no off switch; its lowest
# documented reasoning strength ('low') is used as the non-thinking setting (DECISIONS D-019).
TEMPLATE_KW = {
    'muse30': lambda thinking: {'reasoning_strength': 'high' if thinking else 'low'},
    # gpt-oss cannot turn reasoning off either; 'low' is its minimum (same convention as Muse, D-019).
    'gptoss120': lambda thinking: {'reasoning_effort': 'high' if thinking else 'low'},
}

# Frontier models reached through their command-line clients (final report, D-063). `thinking` maps to the
# client's reasoning effort: high when on, low when off. No endpoint file is needed.
CLI_MODELS = {
    'gpt6sol': ('codex', 'gpt-6-sol'), 'gpt6luna': ('codex', 'gpt-6-luna'),
    'sonnet55': ('claude', 'claude-sonnet-5-5'), 'opus55': ('claude', 'claude-opus-5-5'),
}


def cli_call(kind: str, model: str, system: str, prompt: str, schema: dict | None, effort: str = 'high',
             timeout: int = 1500) -> dict:
    """One headless call to `codex exec` or `claude -p`. Returns {'text', 'seconds', 'usage', 'error'}."""
    import re, subprocess, tempfile
    t0 = time.monotonic()
    # realpath: codex cannot write its output file through a symlinked temp dir (/var/tmp -> /tmp on LC)
    with tempfile.TemporaryDirectory(dir=os.path.realpath(tempfile.gettempdir())) as d:
        if kind == 'codex':
            out = Path(d) / 'out.txt'
            cmd = ['codex', 'exec', '-m', model, '-c', f'model_reasoning_effort={effort}', '--sandbox', 'read-only',
                   '--skip-git-repo-check', '--ephemeral', '-C', d, '-o', str(out)]
            if schema is not None:
                sf = Path(d) / 'schema.json'; sf.write_text(json.dumps(schema)); cmd += ['--output-schema', str(sf)]
            p = subprocess.run(cmd + ['-'], input=system + '\n\n' + prompt, capture_output=True, text=True, timeout=timeout)
            text = out.read_text() if out.exists() else ''
            m = re.findall(r'tokens used\s*\n\s*([\d,]+)', p.stdout + '\n' + p.stderr)
            usage = {'total_tokens': int(m[-1].replace(',', ''))} if m else None
        else:
            cmd = ['claude', '-p', '--model', model, '--effort', effort, '--tools', '', '--output-format', 'json',
                   '--no-session-persistence', '--strict-mcp-config', '--setting-sources', '', '--system-prompt', system]
            if schema is not None:
                cmd += ['--json-schema', json.dumps(schema)]
            p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout, cwd=d)
            meta = json.loads(p.stdout)
            so = meta.get('structured_output')
            text = json.dumps(so, ensure_ascii=False) if so is not None else (meta.get('result') or '')
            usage = dict(meta.get('usage') or {}, cost_usd=meta.get('total_cost_usd'))
    return {'text': text, 'seconds': time.monotonic() - t0, 'usage': usage, 'stderr': p.stderr[-500:]}


def _chat_cli(name, messages, params, key, path, tag, json_schema, thinking):
    kind, model = CLI_MODELS[name]
    system = '\n'.join(m['content'] for m in messages if m['role'] == 'system')
    prompt = '\n\n'.join(m['content'] for m in messages if m['role'] != 'system')
    last = None
    for attempt in range(3):
        try:
            r = cli_call(kind, model, system, prompt, json_schema, 'high' if thinking else 'low')
            if r['text'].strip():
                break
            last = r['stderr']
        except Exception as e:  # timeouts, bad JSON from the client
            last = repr(e)
        time.sleep(10 * (attempt + 1))
    else:
        raise RuntimeError(f'cli model {name} failed: {last}')
    rec = {'key': key, 'model': name, 'hf_model': model, 'tag': tag, 'messages': messages, 'params': params,
           'text': r['text'], 'reasoning': None, 'finish_reason': 'stop', 'usage': r['usage'],
           'seconds': r['seconds'], 'endpoint_job': kind + '-cli', 'created': time.strftime('%Y-%m-%dT%H:%M:%S')}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f'.{threading.get_ident()}.tmp')
    tmp.write_text(json.dumps(rec, ensure_ascii=False)); tmp.replace(path)
    return rec


def template_kwargs(name, thinking):
    if name in CLI_MODELS:
        return {'effort': 'high' if thinking else 'low'}
    f = TEMPLATE_KW.get(name)
    return f(thinking) if f else {'enable_thinking': thinking}


def endpoint(name: str) -> dict:
    f = ENDPOINTS / f'{name}.json'
    if not f.exists():
        raise RuntimeError(f'no live endpoint for {name} ({f})')
    return json.loads(f.read_text())


def chat(name: str, messages: list, max_tokens: int = 1024, temperature: float = 0.0, thinking: bool = False,
         json_schema: dict | None = None, tag: str = '', timeout: int = 1800, extra: dict | None = None) -> dict:
    params = {'max_tokens': max_tokens, 'temperature': temperature, 'thinking': thinking,
              'template_kwargs': template_kwargs(name, thinking), 'json_schema': json_schema, 'extra': extra or {}}
    key = hashlib.sha256(json.dumps({'model': name, 'messages': messages, 'params': params},
                                    sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    path = CALLS / name / f'{key}.json'
    if path.exists():
        return json.loads(path.read_text())
    if os.environ.get('HC2_OFFLINE'):
        raise CacheMiss(f'{name}:{tag}:{key[:12]}')
    if name in CLI_MODELS:
        return _chat_cli(name, messages, params, key, path, tag, json_schema, thinking)
    ep = endpoint(name)
    body = {'model': name, 'messages': messages, 'max_tokens': max_tokens, 'temperature': temperature,
            'chat_template_kwargs': template_kwargs(name, thinking), **(extra or {})}
    if temperature == 0.0:
        body['seed'] = 848
    if json_schema is not None:
        body['response_format'] = {'type': 'json_schema',
                                   'json_schema': {'name': 'out', 'schema': json_schema, 'strict': True}}
    data = json.dumps(body).encode()
    last = None
    for attempt in range(5):
        t0 = time.monotonic()
        try:
            import random as _r
            url = _r.choice(ep['urls']) if ep.get('urls') else ep['url']  # several servers on one node (TUO)
            req = urllib.request.Request(url + '/chat/completions', data=data,
                                         headers={'Content-Type': 'application/json'})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                resp = json.loads(r.read())
            break
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
            if isinstance(e, urllib.error.HTTPError) and e.code == 400:
                raise RuntimeError(f'400 from {name}: {e.read()[:500]!r}')
            time.sleep(5 * (attempt + 1))
            ep = endpoint(name)
    else:
        raise RuntimeError(f'endpoint {name} failed: {last!r}')
    choice = resp['choices'][0]
    msg = choice['message']
    rec = {'key': key, 'model': name, 'hf_model': ep['model'], 'tag': tag, 'messages': messages, 'params': params,
           'text': msg.get('content') or '', 'reasoning': msg.get('reasoning_content') or msg.get('reasoning'),
           'finish_reason': choice.get('finish_reason'), 'usage': resp.get('usage'),
           'seconds': time.monotonic() - t0, 'endpoint_job': ep.get('job'),
           'created': time.strftime('%Y-%m-%dT%H:%M:%S')}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f'.{threading.get_ident()}.tmp')
    tmp.write_text(json.dumps(rec, ensure_ascii=False))
    tmp.replace(path)
    return rec


def parse_json(text: str):
    import re
    text = re.sub(r'<think>.*?</think>', '', text or '', flags=re.S).strip()
    if text.startswith('```'):
        text = re.sub(r'^```(?:json)?\s*', '', text); text = re.sub(r'\s*```$', '', text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        i, j = text.find('{'), text.rfind('}')
        if i >= 0 and j > i:
            return json.loads(text[i:j + 1])
        raise
