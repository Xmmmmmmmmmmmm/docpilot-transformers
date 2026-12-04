"""Optional OpenAI-compatible generation. API credentials never go to the UI."""
import json
import os
import time
import uuid
import hashlib
from .corpus import ROOT, VERSION
from .retrieval import Searcher
from .llm import chat, parse_json, ModelError
from .rewrite import retrieve
from .answering import validate_answer, PROMPT_VERSION, SYSTEM


def settings():
    values = {}
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            if line.strip() and not line.lstrip().startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                values[k.strip()] = v.strip().strip("\"'")
    config = {k: (os.environ.get(k, "").strip() or values.get(k, "")) for k in
              ("DOCPILOT_API_KEY", "DOCPILOT_BASE_URL", "DOCPILOT_MODEL")}
    config['DOCPILOT_PROXY_MODE'] = (os.environ.get('DOCPILOT_PROXY_MODE', '').strip()
                                    or values.get('DOCPILOT_PROXY_MODE', '') or 'system')
    # Only use the provider-specific alias: an unrelated OPENAI_API_KEY must
    # never be silently sent to a different provider.
    if not config["DOCPILOT_API_KEY"]:
        config["DOCPILOT_API_KEY"] = (os.environ.get("DASHSCOPE_API_KEY", "").strip()
                                      or values.get("DASHSCOPE_API_KEY", ""))
    return config


def configuration_status():
    """Safe diagnostics: never return a credential, prefix, length or hash."""
    config = settings()
    return {"api_key_configured": bool(config["DOCPILOT_API_KEY"]),
            "base_url": config["DOCPILOT_BASE_URL"],
            "model": config["DOCPILOT_MODEL"],
            "proxy_mode": config['DOCPILOT_PROXY_MODE'],
            "ready": all(bool(config[k]) for k in ('DOCPILOT_API_KEY', 'DOCPILOT_BASE_URL', 'DOCPILOT_MODEL'))
                     and config['DOCPILOT_PROXY_MODE'] in ('system', 'direct'),
            "makes_api_call": False}


class Assistant:
    def __init__(self):
        self.searcher = Searcher()
        self.vector_searcher = None
        self.bilingual_searcher = None

    def searcher_for(self,backend):
        if backend not in ('bm25', 'vector', 'hybrid', 'hybrid_terms', 'hybrid_bilingual'):
            raise ValueError('检索方式必须是 bm25、vector、hybrid、hybrid_terms 或 hybrid_bilingual')
        if backend=='bm25':return self.searcher
        from .vector import VectorSearcher,HybridSearcher
        if self.vector_searcher is None:self.vector_searcher=VectorSearcher(self.searcher.chunks)
        lexical=self.searcher
        if backend=='hybrid_bilingual':
            from .bilingual import BilingualSearcher
            if self.bilingual_searcher is None:self.bilingual_searcher=BilingualSearcher(self.searcher.chunks)
            lexical=self.bilingual_searcher
        return self.vector_searcher if backend=='vector' else HybridSearcher(lexical,self.vector_searcher)

    def retrieve_evidence(self,query,backend='hybrid_bilingual'):
        return retrieve(self.searcher_for(backend),query,VERSION,settings(),rewrite=False,allow_network=False,
                        term_rerank=backend in ('hybrid_terms','hybrid_bilingual'))

    def ask(self, query, generate=False, expand=True, rewrite=False, cache_only=False, backend='bm25', read_context=False, non_thinking=False):
        if not isinstance(query, str) or not query.strip() or len(query) > 3000:
            raise ValueError("Question must contain 1–3000 characters")
        started = time.perf_counter()
        searcher = self.searcher_for(backend)
        config = settings()
        result = retrieve(searcher, query.strip(), VERSION, config,
                          rewrite=rewrite, allow_network=not cache_only, expand=expand,
                          term_rerank=backend in ('hybrid_terms', 'hybrid_bilingual'))
        if read_context:
            from .context import supplement
            result = supplement(result, self.searcher.chunks)
        result.update(run_id=uuid.uuid4().hex, answer=None, citations=[], usage=None,
                      status="retrieval_only", warning=result["rewrite"]["warning"],
                      model=config["DOCPILOT_MODEL"], generation_usage=None, model_error=None,
                      model_calls=result["rewrite"]["model_calls"])
        result['requested_backend'] = backend
        result['corpus_sha256'] = hashlib.sha256((ROOT/'data/index.json').read_bytes()).hexdigest() if (ROOT/'data/index.json').exists() else None
        result['generation_prompt_version'] = PROMPT_VERSION if generate else None
        if non_thinking:
            from .llm import native_options
            result['request_options'] = native_options(config)
        if cache_only and generate:
            raise ValueError("cache-only 模式不允许生成回答")
        if not result["results"]:
            result["status"] = "no_results"
            result["warning"] = "未检索到匹配片段；这不证明原始文档无答案。请检查问题、版本与知识库范围。"
        elif generate:
            if not all(config.values()):
                raise ValueError("请配置 DOCPILOT_BASE_URL、DOCPILOT_MODEL，以及 DOCPILOT_API_KEY 或 DASHSCOPE_API_KEY")
            sources = [{k: c[k] for k in ("id", "title", "heading", "text", "version")} for c in result["results"]]
            messages = [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": json.dumps({"question": query, "version": VERSION, "evidence": sources}, ensure_ascii=False)}]
            try:
                result["model_calls"] += 1
                response = chat(config, messages, max_tokens=1800, **(result.get('request_options',{})))
                result["generation_usage"] = response["usage"]
                answer = validate_answer(parse_json(response["content"]), {c["id"] for c in sources}, require_claims=True)
                result.update(answer)
                result["status"] = "insufficient_evidence" if answer["insufficient_evidence"] else "generated"
            except (ModelError, ValueError, KeyError, IndexError, TypeError) as exc:
                result.update(status="generation_failed", warning=str(exc) if isinstance(exc, ModelError) else "模型输出校验失败；保留检索结果，不展示未经校验的回答。")
                result['model_error'] = exc.public() if isinstance(exc, ModelError) else {'code': 'invalid_answer'}
        usages = [u for u in (result["rewrite"]["usage"], result["generation_usage"]) if isinstance(u, dict)]
        if usages:
            result["usage"] = {key: sum(u.get(key, 0) or 0 for u in usages)
                               for key in ("prompt_tokens", "completion_tokens", "total_tokens")}
        result["elapsed_seconds"] = round(time.perf_counter() - started, 3)
        run_dir = ROOT / "runs"
        run_dir.mkdir(exist_ok=True)
        (run_dir / (result["run_id"] + ".json")).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return result
