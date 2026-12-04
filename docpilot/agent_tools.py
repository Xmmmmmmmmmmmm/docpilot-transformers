"""Two read-only tools with run-scoped source IDs and fixed source identity."""
import hashlib
import json
from .corpus import ROOT,DATA,VERSION

TOOLS=[
 {'type':'function','function':{'name':'search_docs','description':'检索固定版本Transformers文档。使用简短明确的检索词补足当前证据缺口。总检索最多2次，含首次检索。',
  'parameters':{'type':'object','properties':{'query':{'type':'string','description':'待检索的术语、参数或缺口，最多800字符'}},'required':['query'],'additionalProperties':False}}},
 {'type':'function','function':{'name':'read_section','description':'补读本轮已见source_id对应的官方原文。overview读取API定义开头或Markdown当前章节开头；range读取指定原始行号。最多1次，最多60行/5000字符，不执行代码。',
  'parameters':{'type':'object','properties':{'source_id':{'type':'string'},'mode':{'type':'string','enum':['overview','range']},
    'start':{'type':'integer','description':'range模式起始行'},'end':{'type':'integer','description':'range模式结束行'}},
    'required':['source_id','mode'],'additionalProperties':False}}}
]


class ToolRejected(ValueError):
    pass


class Toolbox:
    def __init__(self,retrieve,backend,version=VERSION):
        self.retrieve,self.backend,self.version=retrieve,backend,version
        self.searches,self.reads=0,0
        self.sources={}
        self.chars=0
        self.exclusions=[]

    def add(self,items):
        accepted=[]
        for item in items:
            if item['version']!=self.version:
                self.exclusions.append({'id':item['id'],'reason':'version_mismatch'});continue
            if item['id'] in self.sources:
                accepted.append(self.sources[item['id']]);continue
            if len(self.sources)>=12 or self.chars+len(item['text'])>18000:
                self.exclusions.append({'id':item['id'],'reason':'evidence_budget_exceeded'})
                continue
            self.sources[item['id']]=item;self.chars+=len(item['text']);accepted.append(item)
        return accepted

    def search(self,query):
        if self.searches>=2:raise ToolRejected('search_budget_exhausted')
        self.searches+=1
        if not isinstance(query,str) or not 0<len(query.strip())<=800:raise ToolRejected('invalid_search_query')
        result=self.retrieve(query.strip(),self.backend)
        return result,self.add(result['results'])

    def execute(self,name,args):
        if not isinstance(args,dict):raise ToolRejected('arguments_must_be_object')
        if name=='search_docs':
            if set(args)!={'query'}:raise ToolRejected('invalid_search_arguments')
            _,items=self.search(args['query']);return items
        if name!='read_section':raise ToolRejected('unknown_tool')
        if self.reads>=1:raise ToolRejected('read_budget_exhausted')
        self.reads+=1
        if set(args)-{'source_id','mode','start','end'} or not {'source_id','mode'}<=set(args):raise ToolRejected('invalid_read_arguments')
        parent=self.sources.get(args['source_id']) if isinstance(args['source_id'],str) else None
        if parent is None:raise ToolRejected('unknown_source_id')
        manifest=json.loads((DATA/'manifest.json').read_text(encoding='utf-8'))
        if manifest['version']!=self.version or parent['revision']!=manifest['revision']:raise ToolRejected('source_identity_mismatch')
        item=next((f for f in manifest['files'] if f['path']==parent['path']),None)
        if item is None:raise ToolRejected('source_not_imported')
        local=(ROOT/item['local']).resolve()
        if not local.is_relative_to((DATA/'raw').resolve()):raise ToolRejected('source_path_rejected')
        raw=local.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=item['sha256']:raise ToolRejected('source_hash_mismatch')
        lines=raw.decode('utf-8').splitlines()
        if args['mode']=='overview':
            if 'start' in args or 'end' in args:raise ToolRejected('overview_has_no_explicit_range')
            region=next((r for r in item.get('regions',[]) if r['start']<=parent['start']<=parent['end']<=r['end']),None)
            if region:
                start,end=region['start'],min(region['end'],region['start']+59)
            else:
                start=parent['start']
                for n in range(start-1,-1,-1):
                    if lines[n].startswith('#'):
                        start=n+1;break
                end=min(len(lines),start+59)
        elif args['mode']=='range':
            start,end=args.get('start'),args.get('end')
        else:raise ToolRejected('unknown_read_mode')
        if type(start) is not int or type(end) is not int or not 1<=start<=end<=len(lines) or end-start+1>60:
            raise ToolRejected('invalid_or_oversized_line_range')
        text='\n'.join(lines[start-1:end])
        if len(text)>5000:raise ToolRejected('section_too_large')
        key=hashlib.sha256(f"{manifest['revision']}:{parent['path']}:{start}:{end}".encode()).hexdigest()[:16]
        source={**parent,'id':key,'start':start,'end':end,'text':text,'source_kind':'verified_read_section',
                'heading':'Verified section','url':f"https://github.com/huggingface/transformers/blob/{manifest['revision']}/{parent['path']}#L{start}-L{end}",
                'source_sha256':item['sha256']}
        accepted=self.add([source])
        if not accepted:raise ToolRejected('evidence_budget_full')
        return accepted


def evidence(items):
    return [{k:c[k] for k in ('id','path','start','end','title','heading','text','version')} for c in items]
