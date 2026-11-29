"""Cached chat client for vLLM OpenAI-compatible endpoints (stdlib only).

Every call is content-addressed by (endpoint name, served model, messages, params) and stored under
results_v2/calls/<model>/<sha>.json with latency and token usage, so any result can be replayed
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
CALLS = REPO / 'results_v2' / 'calls'
ENDPOINTS = Path(os.environ.get('HC2_ENDPOINTS', '/p/lustre1/rydzy1/hc2/endpoints'))
_lock = threading.Lock()


class CacheMiss(RuntimeError):
    pass


# Per-model chat-template switches for "thinking" on/off. Muse-Glimmer has no off switch; its lowest
# documented reasoning strength ('low') is used as the non-thinking setting (DECISIONS D-019).
TEMPLATE_KW = {
    'muse30': lambda thinking: {'reasoning_strength': 'high' if thinking else 'low'},
}


def template_kwargs(name, thinking):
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
            req = urllib.request.Request(ep['url'] + '/chat/completions', data=data,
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
