"""Build, unpack and verify a local candidate in a fresh credential-free venv."""
import json
import os
import shutil
import socket
import subprocess
import time
import urllib.request
import zipfile
from datetime import datetime,timezone
from pathlib import Path
from .corpus import ROOT
from .distribution import package,reject_secrets
from .review import digest,write


def check_release(vector=False,source_dir=None,agent=False):
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    proof=ROOT/'build'/('repro-'+stamp);proof.mkdir(parents=True)
    packaged=package(proof/'tested-source.zip')
    clean=proof/'source';clean.mkdir()
    with zipfile.ZipFile(packaged['archive']) as archive:
        for name in archive.namelist():
            target=(clean/name).resolve()
            if ':' in name or '\\' in name or not target.is_relative_to(clean.resolve()):
                raise ValueError('Unsafe release archive path')
        archive.extractall(clean)
    if (clean/'.env').exists():raise ValueError('Live .env entered source archive')
    env=dict(os.environ)
    for key in list(env):
        if key.startswith(('DOCPILOT_','DASHSCOPE_')) or key in ('OPENAI_API_KEY','HF_TOKEN','HUGGING_FACE_HUB_TOKEN','PYTHONPATH','PYTHONHOME'):
            env.pop(key,None)
    env['PYTHONIOENCODING']='utf-8'
    report={'type':'isolated_release_verification','created_at':datetime.now(timezone.utc).isoformat(),
            'tested_archive_sha256':packaged['sha256'],'credentials_removed':True,'model_api_calls':0,
            'vector_requested':vector,'agent_requested':agent,'steps':[],'tested_runtime_files':[]}
    with zipfile.ZipFile(packaged['archive']) as archive:
        manifest=json.loads(archive.read('RELEASE_MANIFEST.json'))
        report['tested_runtime_files']=[r for r in manifest['files'] if r['path'].startswith(('docpilot/','tests/','evaluation/','examples/','licenses/')) or r['path'] in ('web.html','web.js','review.html','review-parser.js','requirements-vector.txt','requirements-agent.txt')]

    def run(name,args,timeout=300):
        print('Checking '+name+' ...',flush=True)
        started=time.perf_counter()
        result=subprocess.run(args,cwd=clean,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=timeout)
        output=result.stdout+'\n'+result.stderr;reject_secrets(output.encode())
        (proof/(name+'.log')).write_text(output,encoding='utf-8')
        report['steps'].append({'name':name,'exit_code':result.returncode,'seconds':round(time.perf_counter()-started,3)})
        write(proof/'report.json',report)
        if result.returncode:raise RuntimeError('Isolated verification failed: '+name+'; see local build log')
        print(name+' passed',flush=True)
        return result.stdout

    import sys
    run('create_venv',[sys._base_executable,'-m','venv',str(clean/'.venv')])
    python=str(clean/'.venv'/('Scripts/python.exe' if os.name=='nt' else 'bin/python'))
    config=run('credential_check',[python,'-m','docpilot','doctor'])
    if json.loads(config)['api_key_configured']:raise ValueError('Isolated process still has model credentials')
    args=[python,'-m','docpilot','bootstrap']
    if source_dir:args+=['--source-dir',str(Path(source_dir).resolve())]
    report['bootstrap']=json.loads(run('bootstrap',args,timeout=300))
    run('restore_demo',[python,'-m','docpilot','restore-demo'])
    run('prepare_review',[python,'-m','docpilot','prepare-review'])
    run('score_answers',[python,'-m','docpilot','score-answers'])
    run('score_evidence',[python,'-m','docpilot','score-evidence'])
    final_batch='runs/quality_batch_final_prospective_20261201.json'
    run('score_prospective',[python,'-m','docpilot','quality-score',final_batch])
    run('report_prospective',[python,'-m','docpilot','quality-report',final_batch,'--output','runs/rebuilt-final-prospective.md'])
    run('score_tasks',[python,'-m','docpilot','task-score'])
    run('report_tasks',[python,'-m','docpilot','task-report','--output','runs/rebuilt-task-review.md'])
    run('stdlib_tests',[python,'-m','unittest','discover','-s','tests','-q'])
    run('frontend_tests',['node','--test','tests/web.test.cjs','tests/review-parser.test.cjs'])
    run('keyword_query',[python,'-m','docpilot','ask','padding truncation','--cache-only'])
    if vector or agent:
        requirements='requirements-agent.txt' if agent else 'requirements-vector.txt'
        run('install_optional',[python,'-m','pip','install','--disable-pip-version-check','--quiet','-r',requirements])
        run('pip_check',[python,'-m','pip','check'])
        observed=run('dependency_freeze',[python,'-m','pip','freeze'])
        (proof/'requirements-observed.txt').write_text(observed,encoding='utf-8')
        report['observed_dependency_lock_sha256']=digest(proof/'requirements-observed.txt')
    if vector:
        from .vector import MODEL_DIR,sha256
        cache=MODEL_DIR/'manifest.json'
        if cache.exists():
            model_manifest=json.loads(cache.read_text(encoding='utf-8'))
            target=clean/'data/models/multilingual-e5-small';target.mkdir(parents=True)
            for item in model_manifest['files']:
                original=(MODEL_DIR/item['path']).resolve()
                if not original.is_relative_to(MODEL_DIR.resolve()) or sha256(original)!=item['sha256']:
                    raise ValueError('Cached model identity failed')
                destination=target/item['path'];destination.parent.mkdir(parents=True,exist_ok=True)
                try:os.link(original,destination)
                except OSError:shutil.copyfile(original,destination)
            shutil.copyfile(cache,target/'manifest.json')
            report['model_acquisition']='verified_cached_files_no_weight_redownload'
        else:
            run('download_model',[python,'-m','docpilot','prepare-model'])
            report['model_acquisition']='pinned_model_download'
        report['vectors']=json.loads(run('build_vectors',[python,'-m','docpilot','build-vectors']))
        run('full_tests',[python,'-m','unittest','discover','-s','tests','-q'])
        result=json.loads(run('vector_query',[python,'-m','docpilot','ask','怎样只解码模型新生成的回复，不输出前面的提示词？','--backend','hybrid_bilingual','--cache-only']))
        if result['model_calls'] or result['results'][1]['id']!='d80f0e1223d9fc86':
            raise ValueError('Isolated vector retrieval did not reproduce target evidence')
        run('bilingual_comparison',[python,'-m','docpilot','compare-bilingual'])
    elif agent:
        run('agent_profile_tests',[python,'-m','unittest','discover','-s','tests','-q'])
    if agent:
        run('durable_plan',[python,'-m','docpilot','durable-start','padding'])
    with socket.socket() as probe:
        probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
    log=(proof/'http_server.log').open('w',encoding='utf-8')
    process=subprocess.Popen([python,'-m','docpilot','serve','--port',str(port)],cwd=clean,env=env,
                             stdout=log,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    base=f'http://127.0.0.1:{port}'
    try:
        for attempt in range(100):
            try:
                with opener.open(base+'/health',timeout=1) as response:
                    if json.load(response)['chunks']==293:break
            except OSError:time.sleep(.1)
        else:raise RuntimeError('Isolated HTTP server did not become ready')
        for path in ('/','/web.js','/?run=674958900ba349e69f8dc9ad1f82c8e5','/api/runs/674958900ba349e69f8dc9ad1f82c8e5','/api/review/tasks',
                     '/api/runs/88597b2d032943d4bced39e154adbd9e','/api/runs/a368a0c5a48749f38814adf7f22493c2',
                     '/api/runs/7c2d96864599412f9e9f1db1f30c5762'):
            with opener.open(base+path,timeout=5) as response:
                if response.status!=200:raise ValueError('HTTP check failed')
        report['http_smoke']='passed'
    finally:
        process.terminate()
        try:process.wait(timeout=5)
        except subprocess.TimeoutExpired:process.kill();process.wait()
        log.close()
    report['status']='passed'
    report['proof_directory']=str(proof.resolve())
    write(proof/'report.json',report)
    write(ROOT/'build/repro-latest.json',report)
    return {'status':'passed','model_api_calls':0,'bootstrap':report['bootstrap'],
            'vector_checked':vector,'agent_checked':agent,'model_acquisition':report.get('model_acquisition'),
            'report':str((proof/'report.json').resolve())}
