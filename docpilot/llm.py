"""One bounded OpenAI-compatible request; no automatic retry or model fallback."""
import json
import ssl
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen, build_opener, ProxyHandler


class ModelError(Exception):
    def __init__(self, message, code='model_error', diagnostic=None):
        super().__init__(message)
        self.code = code
        # Only controlled values, never raw exception messages or credentials.
        self.diagnostic = diagnostic or {}

    def public(self):
        return {'code': self.code, **self.diagnostic}


def native_options(config):
    host=urlparse(config.get('DOCPILOT_BASE_URL','')).hostname or ''
    # Forced/disabled tool selection is documented for non-thinking DashScope.
    return {'enable_thinking':False} if host.endswith('.aliyuncs.com') else {}


def chat(config, messages, max_tokens, tools=None, tool_choice=None, timeout=60, enable_thinking=None):
    if not all(config.get(k) for k in ('DOCPILOT_API_KEY', 'DOCPILOT_BASE_URL', 'DOCPILOT_MODEL')):
        raise ModelError("模型配置不完整，请运行 python -m docpilot doctor")
    proxy_mode = config.get('DOCPILOT_PROXY_MODE', 'system')
    if proxy_mode not in ('system', 'direct'):
        raise ModelError('DOCPILOT_PROXY_MODE 必须为 system 或 direct', 'invalid_proxy_mode')
    base = config["DOCPILOT_BASE_URL"].rstrip("/")
    parsed = urlparse(base)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ModelError("Base URL 必须是无内嵌凭据和查询参数的 HTTPS 地址")
    body = {"model": config["DOCPILOT_MODEL"], "messages": messages,
            "stream": False, "max_tokens": max_tokens}
    if not 0 < timeout <= 60:
        raise ModelError('请求超时必须在0到60秒之间', 'invalid_timeout')
    if tools is not None:
        body.update(tools=tools,tool_choice=tool_choice or 'auto',parallel_tool_calls=False)
    if enable_thinking is not None:
        if type(enable_thinking) is not bool:raise ModelError('enable_thinking必须为布尔值','invalid_thinking_mode')
        body['enable_thinking']=enable_thinking
    request = Request(base + "/chat/completions", data=json.dumps(body).encode(),
                      headers={"Authorization": "Bearer " + config["DOCPILOT_API_KEY"], "Content-Type": "application/json"})
    # Project-local choice: do not modify OS proxy settings or global openers.
    transport = build_opener(ProxyHandler({})).open if proxy_mode == 'direct' else urlopen
    try:
        with transport(request, timeout=timeout) as response:
            payload = json.load(response)
        raw = payload['choices'][0]['message']
        if not isinstance(raw,dict):raise ValueError('Invalid message')
        content, calls = raw.get('content'), raw.get('tool_calls') or []
        if not isinstance(calls,list) or len(calls)>4:
            raise ValueError('Invalid tool calls')
        normalized=[]
        for call in calls:
            if not isinstance(call,dict) or not isinstance(call.get('function'),dict):raise ValueError('Invalid tool call')
            fn=call['function']
            if call.get('type')!='function' or not isinstance(call.get('id'),str) or not 0<len(call['id'])<=200 or not isinstance(fn.get('name'),str) or not isinstance(fn.get('arguments'),str) or len(fn['arguments'])>16000:
                raise ValueError('Invalid tool call')
            normalized.append({'id':call['id'],'type':'function','function':{'name':fn['name'],'arguments':fn['arguments']}})
        if not isinstance(content,str) and not (tools is not None and normalized and content is None):
            raise ValueError("Non-text response")
        if tools is None and normalized:
            raise ValueError('Unrequested tool call')
        message={'role':'assistant','content':content}
        if normalized:message['tool_calls']=normalized
        return {"content": content or '', "message":message,"tool_calls":normalized,
                "finish_reason":payload['choices'][0].get('finish_reason'),"usage": payload.get("usage"),
                "model": payload.get("model", config["DOCPILOT_MODEL"])}
    except HTTPError as exc:
        raise ModelError(f"模型接口 HTTP {exc.code}；检查额度、地域和模型 ID。本程序不会自动重试或更换模型。",
                         'http_error', {'http_status': exc.code, 'proxy_mode': proxy_mode}) from None
    except (URLError, OSError, HTTPException) as exc:
        cause = exc.reason if isinstance(exc, URLError) else exc
        if isinstance(cause, TimeoutError):
            code, message = 'timeout', '模型接口连接或读取超时；请检查网络与代理。'
        elif isinstance(cause, ssl.SSLError):
            code, message = 'tls_error', '模型接口 TLS 连接失败；请检查代理与系统证书。'
        else:
            code, message = 'connection_error', '模型网络连接中断或无法建立；请检查网络与代理。'
        raise ModelError(message + f' 当前网络模式：{proxy_mode}；未自动重试，已保留检索依据。',
                         code, {'exception_type': type(cause).__name__, 'proxy_mode': proxy_mode}) from None
    except (ValueError, KeyError, IndexError, TypeError):
        raise ModelError('模型响应不是有效的聊天文本格式；未自动重试，已保留检索依据。',
                         'invalid_response', {'proxy_mode': proxy_mode}) from None


def parse_json(content):
    import re
    return json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip()))
