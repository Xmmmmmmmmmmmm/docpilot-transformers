import argparse
import json
from urllib.parse import urlsplit, parse_qs
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from .corpus import ROOT, VERSION, sync, build
from .service import Assistant, configuration_status

# Tag v4.57.1 resolved using git ls-remote; peeled commit, not annotated tag ID.
REVISION = "8cb5963cc22174954e7dca2c0a3320b7dc2f4edc"


def serve(port):
    assistant = Assistant()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, status, value, content_type="application/json; charset=utf-8"):
            data = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            request_path = urlsplit(self.path).path
            if request_path == "/":
                self.send(200, (ROOT / "web.html").read_bytes(), "text/html; charset=utf-8")
            elif request_path == '/web.js':
                self.send(200, (ROOT/'web.js').read_bytes(), 'application/javascript; charset=utf-8')
            elif request_path.startswith('/api/runs/'):
                from .history import load_run
                try:
                    self.send(200, load_run(request_path.removeprefix('/api/runs/')))
                except FileNotFoundError:
                    self.send(404, {'error': '运行记录不存在'})
                except ValueError:
                    self.send(400, {'error': '运行编号或记录格式错误'})
            elif self.path == '/review':
                self.send(200, (ROOT / 'review.html').read_bytes(), 'text/html; charset=utf-8')
            elif self.path == '/review-parser.js':
                self.send(200, (ROOT / 'review-parser.js').read_bytes(), 'application/javascript; charset=utf-8')
            elif self.path.startswith('/api/review/'):
                from . import review
                try:
                    parsed = urlsplit(self.path)
                    if parsed.path == '/api/review/tasks':
                        tasks, annotations = review.state()
                        self.send(200, {**tasks, 'annotations': annotations['annotations'], 'sources': review.sources()})
                    elif parsed.path == '/api/review/source':
                        self.send(200, review.source(parse_qs(parsed.query).get('path', [''])[0]))
                    elif parsed.path == '/api/review/score':
                        self.send(200, review.score())
                    else:
                        self.send(404, {'error': 'Not found'})
                except (ValueError, KeyError, FileNotFoundError) as exc:
                    self.send(400, {'error': str(exc) if isinstance(exc, ValueError) else '审核文件不存在或格式错误，请运行 prepare-review。'})
            elif self.path == "/health":
                self.send(200, {"status": "ok", "version": VERSION, "chunks": len(assistant.searcher.chunks), "revision": REVISION})
            else:
                self.send(404, {"error": "Not found"})

        def do_POST(self):
            # Same-origin browser requests only; local development surface.
            origin = self.headers.get("Origin")
            if origin and origin != f"http://127.0.0.1:{port}":
                self.send(403, {"error": "Origin rejected"})
                return
            if self.path not in ("/api/ask", '/api/review/save'):
                self.send(404, {"error": "Not found"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 16384:
                    raise ValueError("Invalid request size")
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict):
                    raise ValueError("Expected JSON object")
                if self.path == '/api/review/save':
                    from .review import save
                    self.send(200, save(payload))
                    return
                if payload.get('agent') is True:
                    if payload.get('generate') is not True or any(payload.get(k) is True for k in ('rewrite','cache_only','read_context')):
                        raise ValueError('Agent需要显式生成，且不与模型改写、cache-only或固定补读混用')
                    policy=payload.get('agent_policy','native')
                    if policy not in ('native','evidence'):raise ValueError('未知Agent流程')
                    from .agent import Agent
                    from .evidence_agent import EvidenceAgent
                    runner=EvidenceAgent if policy=='evidence' else Agent
                    self.send(200,runner(assistant).ask(payload.get('query'),backend=payload.get('backend','hybrid_bilingual')))
                    return
                self.send(200, assistant.ask(payload.get("query"), generate=payload.get("generate") is True,
                                            rewrite=payload.get("rewrite") is True,
                                            cache_only=payload.get("cache_only") is True,
                                            backend=payload.get('backend', 'bm25'),
                                            read_context=payload.get('read_context') is True))
            except (ValueError, TypeError) as exc:
                self.send(400, {"error": str(exc)})
            except Exception as exc:
                from .diagnostics import record_error
                error_id = record_error(exc)
                self.send(500, {'error': f'本地服务内部异常，错误编号：{error_id}。请根据本地错误记录定位原因。',
                                'error_id': error_id})

    print(f"DocPilot: http://127.0.0.1:{port} (Ctrl+C to stop)", flush=True)
    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def main():
    parser = argparse.ArgumentParser(description="DocPilot / Transformers 文档助手")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("sync", help="Download fixed official snapshot")
    commands.add_parser("build", help="Build provenance-preserving BM25 corpus")
    bootstrap = commands.add_parser('bootstrap',help='Prepare the full pinned corpus without historical annotations or vectors')
    bootstrap.add_argument('--source-dir',help='Optional verified raw snapshot cache root; no network downloads')
    commands.add_parser('export-demo',help='Export approved, curated historical examples without credentials')
    commands.add_parser('restore-demo',help='Restore checked recorded examples locally; no model calls')
    for task_command in ('task-score', 'task-report'):
        task_parser = commands.add_parser(task_command, help='Offline supplemental user-task review; original audit retained')
        task_parser.add_argument('--batch', default='runs/quality_batch_final_prospective_20261201.json')
        if task_command == 'task-report':
            task_parser.add_argument('--output')
    packaging=commands.add_parser('package',help='Create a source-only local release candidate; does not publish')
    packaging.add_argument('--output',default='build/docpilot-v0.1.0-candidate.zip')
    packaging.add_argument('--version',default='0.1.0',help='Local archive version label, e.g. 0.2.0-review')
    release_check=commands.add_parser('check-release',help='Unpack candidate into a fresh key-free venv and verify locally')
    release_check.add_argument('--vector',action='store_true',help='Also install CPU dependencies and verify cached/downloaded model and vectors')
    release_check.add_argument('--agent',action='store_true',help='Also install optional LangGraph/SQLite profile and run recovery checks')
    release_check.add_argument('--source-dir',help='Optional verified raw cache; default downloads pinned sources')
    ask = commands.add_parser("ask")
    ask.add_argument("query")
    ask.add_argument("--generate", action="store_true", help="Call configured model API")
    ask.add_argument("--no-expand", action="store_true", help="Disable glossary for ablation")
    ask.add_argument("--rewrite", action="store_true", help="Use cached or model-written English query (may call API)")
    ask.add_argument("--cache-only", action="store_true", help="Never call model; use existing rewrites only")
    ask.add_argument('--backend', choices=['bm25', 'vector', 'hybrid', 'hybrid_terms', 'hybrid_bilingual'], default='bm25')
    ask.add_argument('--read-context', action='store_true', help='Read bounded introductions from already-hit imported API regions locally')
    commands.add_parser('prepare-model', help='Explicitly download pinned local embedding model (no API quota)')
    commands.add_parser('build-vectors', help='Encode current corpus locally on CPU')
    commands.add_parser('prepare-review', help='Prepare local evidence annotation tasks; no API calls')
    commands.add_parser('score-evidence', help='Score approved evidence only; no API calls')
    commands.add_parser('analyze-dev', help='Local evidence failure analysis and candidate experiments; no API')
    commands.add_parser('compare-ranking', help='Paired local development ranking experiment; no API calls')
    acceptance = commands.add_parser('accept-answers', help='Plan or explicitly run up to three answer acceptance cases')
    acceptance.add_argument('--cases', nargs='+', default=['padding', 'user-03', 'refuse-private'])
    acceptance.add_argument('--generate', action='store_true', help='Actually call configured model once per selected case')
    acceptance.add_argument('--max-calls', type=int, default=3)
    acceptance.add_argument('--read-context', action='store_true', help='Include local API region introductions; no extra model calls')
    commands.add_parser('score-answers', help='Aggregate explicitly approved answer reviews locally; no model calls')
    commands.add_parser('compare-context', help='Recompute frozen API introduction comparison; no model calls')
    commands.add_parser('compare-bilingual', help='Compare declared term expansion locally; no model calls')
    agent=commands.add_parser('agent',help='Plan or explicitly run bounded native tool-calling Agent')
    agent.add_argument('query');agent.add_argument('--run',action='store_true',help='Actually invoke model, at most three requests')
    agent.add_argument('--backend',choices=['bm25','vector','hybrid','hybrid_terms','hybrid_bilingual'],default='hybrid_bilingual')
    agent.add_argument('--max-model-calls',type=int,default=3)
    agent.add_argument('--policy',choices=['native','evidence'],default='native')
    quality=commands.add_parser('quality-eval',help='Plan or explicitly run a frozen quality batch')
    quality.add_argument('--cases',nargs='+',default=['user-03'])
    quality.add_argument('--variants',nargs='+',choices=['fixed','native','evidence'],default=['evidence'])
    quality.add_argument('--split',choices=['development','prospective_test'],default='development')
    quality.add_argument('--run',action='store_true')
    quality.add_argument('--max-calls',type=int,default=3)
    quality.add_argument('--per-agent-calls',type=int,choices=[2,3],default=3)
    quality_score=commands.add_parser('quality-score',help='Score a quality batch with explicit reviews; no model calls')
    quality_score.add_argument('batch',help='Local quality_batch_*.json path')
    quality_report=commands.add_parser('quality-report',help='Render an offline quality comparison from bound reviews')
    quality_report.add_argument('batch')
    quality_report.add_argument('--output',help='Optional .md file in docs/ or runs/')
    durable_start=commands.add_parser('durable-start',help='Plan or explicitly start optional persistent native Agent')
    durable_start.add_argument('query')
    durable_start.add_argument('--backend',choices=['bm25','vector','hybrid','hybrid_terms','hybrid_bilingual'],default='bm25')
    durable_start.add_argument('--max-model-calls',type=int,choices=[1,2,3],default=3)
    durable_start.add_argument('--pause-after-tool',action='store_true')
    durable_start.add_argument('--run',action='store_true')
    durable_resume=commands.add_parser('durable-resume',help='Inspect by default; --run explicitly continues a saved Agent')
    durable_resume.add_argument('run_id');durable_resume.add_argument('--run',action='store_true')
    durable_status=commands.add_parser('durable-status',help='Inspect saved state; never calls a model')
    durable_status.add_argument('run_id')
    commands.add_parser('durable-demo',help='Zero-API cross-process recovery and crash proof; optional dependencies needed')
    probe=commands.add_parser('probe-tools',help='Plan or explicitly perform one native tool compatibility request')
    probe.add_argument('--run',action='store_true')
    commands.add_parser('stage-expansion', help='Download pinned supplemental sources without changing corpus')
    commands.add_parser('expand-corpus', help='Snapshot, expand corpus, rebuild indexes and explicitly migrate labels')
    web = commands.add_parser("serve")
    web.add_argument("--port", type=int, default=8765)
    evaluation = commands.add_parser("eval", help="Run development-only retrieval checks; never calls API")
    evaluation.add_argument("--cases", default="evaluation/dev.jsonl")
    evaluation.add_argument('--vector', action='store_true', help='Include local vector and RRF comparison; no API')
    commands.add_parser("doctor", help="Check configuration without showing keys or calling API")
    args = parser.parse_args()
    if args.command == "sync":
        print(json.dumps(sync(REVISION), ensure_ascii=False, indent=2))
    elif args.command == 'bootstrap':
        from .bootstrap import bootstrap
        print(json.dumps(bootstrap(args.source_dir),ensure_ascii=False,indent=2))
    elif args.command in ('export-demo','restore-demo','package'):
        from .distribution import export_demo,restore_demo,package
        result=export_demo() if args.command=='export-demo' else restore_demo() if args.command=='restore-demo' else package(args.output,args.version)
        print(json.dumps(result,ensure_ascii=False,indent=2))
    elif args.command in ('task-score', 'task-report'):
        from .task_review import score, report
        print(json.dumps(score(args.batch), ensure_ascii=False, indent=2) if args.command == 'task-score' else report(args.batch, args.output))
    elif args.command=='check-release':
        from .release_check import check_release
        print(json.dumps(check_release(args.vector,args.source_dir,args.agent),ensure_ascii=False,indent=2))
    elif args.command == "build":
        chunks = build()
        print(json.dumps({"chunks": len(chunks), "oversized": sum(c["oversized"] for c in chunks)}))
    elif args.command == "ask":
        print(json.dumps(Assistant().ask(args.query, generate=args.generate, expand=not args.no_expand,
                                       rewrite=args.rewrite, cache_only=args.cache_only, backend=args.backend,
                                       read_context=args.read_context), ensure_ascii=False, indent=2))
    elif args.command in ('prepare-model', 'build-vectors'):
        from .vector import prepare_model, build_vectors
        print(json.dumps(prepare_model() if args.command == 'prepare-model' else build_vectors(), indent=2))
    elif args.command == "serve":
        serve(args.port)
    elif args.command in ('prepare-review', 'score-evidence'):
        from .review import prepare, score
        print(json.dumps(prepare() if args.command == 'prepare-review' else score(), ensure_ascii=False, indent=2))
    elif args.command == 'analyze-dev':
        from .analyze import analyze
        print(json.dumps(analyze(),ensure_ascii=False,indent=2))
    elif args.command == 'compare-ranking':
        from .ranking_experiment import compare
        print(json.dumps(compare(),ensure_ascii=False,indent=2))
    elif args.command == 'accept-answers':
        from .acceptance import run
        print(json.dumps(run(args.cases, generate=args.generate, max_calls=args.max_calls,
                             read_context=args.read_context), ensure_ascii=False, indent=2))
    elif args.command == 'score-answers':
        from .answer_review import score_answers
        print(json.dumps(score_answers(), ensure_ascii=False, indent=2))
    elif args.command == 'compare-context':
        from .context_experiment import compare_context
        print(json.dumps(compare_context(),ensure_ascii=False,indent=2))
    elif args.command == 'compare-bilingual':
        from .bilingual_experiment import compare
        print(json.dumps(compare(),ensure_ascii=False,indent=2))
    elif args.command=='agent':
        from .agent import Agent,POLICY
        from .evidence_agent import EvidenceAgent,POLICY as EVIDENCE_POLICY
        runner=EvidenceAgent if args.policy=='evidence' else Agent
        if not (2 if args.policy=='evidence' else 1)<=args.max_model_calls<=3:
            raise ValueError('所选Agent流程的模型调用预算不合法')
        result=runner().ask(args.query,backend=args.backend,max_model_calls=args.max_model_calls) if args.run else {'api_calls':0,'policy':EVIDENCE_POLICY if args.policy=='evidence' else POLICY,'max_model_calls':args.max_model_calls,'plan':'Explicit --run required; read-only local tools'}
        print(json.dumps(result,ensure_ascii=False,indent=2))
    elif args.command=='quality-eval':
        from .quality_eval import run
        print(json.dumps(run(args.cases,args.variants,args.split,args.run,args.max_calls,args.per_agent_calls),ensure_ascii=False,indent=2))
    elif args.command=='quality-score':
        from .quality_eval import score
        print(json.dumps(score(args.batch),ensure_ascii=False,indent=2))
    elif args.command=='quality-report':
        from .quality_eval import report
        rendered=report(args.batch,args.output)
        print(rendered['markdown'] if not args.output else json.dumps({k:v for k,v in rendered.items() if k!='markdown'},ensure_ascii=False,indent=2))
    elif args.command.startswith('durable-'):
        from .durable_store import DurableError
        try:
            if args.command=='durable-demo':
                from .durable_demo import demo
                result=demo()
            elif args.command=='durable-start' and not args.run:
                result={'api_calls':0,'plan':'Explicit --run starts the persistent native Agent; optional requirements-agent.txt',
                        'max_model_calls':args.max_model_calls,'backend':args.backend,'pause_after_tool':args.pause_after_tool}
            else:
                from .durable_agent import DurableAgent
                runner=DurableAgent()
                if args.command=='durable-start':
                    result=runner.start(args.query,backend=args.backend,max_model_calls=args.max_model_calls,pause_after_tool=args.pause_after_tool)
                elif args.command=='durable-resume' and args.run:
                    result=runner.resume(args.run_id)
                else:
                    result=runner.inspect(args.run_id)
            print(json.dumps(result,ensure_ascii=False,indent=2))
        except DurableError as exc:
            parser.error(str(exc))
    elif args.command=='probe-tools':
        from .agent import probe_tools
        print(json.dumps(probe_tools(args.run),ensure_ascii=False,indent=2))
    elif args.command in ('stage-expansion','expand-corpus'):
        from .upgrade import stage,expand
        print(json.dumps(stage() if args.command=='stage-expansion' else expand(),ensure_ascii=False,indent=2))
    elif args.command == "doctor":
        print(json.dumps(configuration_status(), ensure_ascii=False, indent=2))
    else:
        from .evaluate import evaluate
        print(json.dumps(evaluate(args.cases, include_vector=args.vector), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
