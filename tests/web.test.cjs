const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.textContent = ''; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  set innerHTML(_) { throw Error('Unsafe HTML rendering'); }
}
const surfaces = new Map(['#query','#submit','#status','#answer','#results','#backend','#generate','#rewrite','#agent','#agent-policy'].map(id=>[id,new Node(id)]));
let calls = 0;
const context = vm.createContext({document:{querySelector:id=>surfaces.get(id),createElement:tag=>new Node(tag)},
  URLSearchParams, location:{search:''}, fetch:()=>{calls++; throw Error('Unexpected network request');}});
vm.runInContext(fs.readFileSync('web.js','utf8'),context);
const source = {id:'real',title:'Official',heading:'API',start:10,end:20,version:'v1',url:'https://example.org',text:'evidence'};
const result = {query:'question',mode:'hybrid_rrf_terms',status:'generated',elapsed_seconds:1,
  model:'test',rewrite:{status:'disabled'},model_calls:1,retrieval_query:'question',run_id:'a'.repeat(32),
  results:[source],answer:'compatibility',claims:[{text:'<img src=x onerror=alert(1)>',citations:['real']}],limitations:[],citations:['real']};
context.renderRun(result,true);
function all(node) { return [node,...node.children.flatMap(all)]; }
const rendered = all(surfaces.get('#answer'));
assert(rendered.some(n=>n.textContent==='<img src=x onerror=alert(1)>'));
assert(rendered.some(n=>n.href==='#source-real'));
assert(rendered.some(n=>n.href==='/?run='+'a'.repeat(32)));
assert(rendered.some(n=>n.textContent.includes('本次查看不调用模型')));
assert.equal(surfaces.get('#results').children[0].id,'source-real');
assert.equal(calls,0);
context.renderRun({...result,elapsed_seconds:null,execution_mode:'injected_fixture',
  agent:{limits:{model_calls:3},counters:{model_calls:1,searches:2,reads:0},termination_reason:'',events:[]},
  durable:{phase:'tool_complete',resumable:true}},true);
assert(surfaces.get('#status').textContent.includes('耗时未统计'));
assert(all(surfaces.get('#answer')).some(n=>n.textContent.includes('实际模型API调用为0')));
assert(all(surfaces.get('#answer')).some(n=>n.textContent.includes('durable-resume')));
assert.equal(calls,0);
surfaces.get('#agent').checked=true;surfaces.get('#agent').onchange();
assert.equal(surfaces.get('#generate').checked,true);
assert.equal(surfaces.get('#rewrite').disabled,true);
assert.equal(surfaces.get('#agent-policy').disabled,false);
surfaces.get('#agent').checked=false;surfaces.get('#agent').onchange();
assert.equal(surfaces.get('#generate').checked,false);
assert.equal(surfaces.get('#agent-policy').disabled,true);
context.renderRun({...result,agent:{limits:{model_calls:3},counters:{model_calls:2,searches:2,reads:0},termination_reason:'answered',events:[]}},true);
assert(all(surfaces.get('#answer')).some(n=>n.textContent==='Agent执行记录'));
assert.equal(calls,0);
context.renderRun({...result,evidence_ledger:{items:[{id:'p1',requirement:'<script>unsafe</script>',aspect:'scope',status:'partial',gap:'缺少限定',evidence:[{source_id:'real',quote:'原文摘录'}]}]}},true);
assert(all(surfaces.get('#answer')).some(n=>n.textContent==='证据清单'));
assert(all(surfaces.get('#answer')).some(n=>n.textContent==='原文摘录'));
assert(all(surfaces.get('#answer')).some(n=>n.textContent.includes('<script>unsafe</script>')));
assert.equal(calls,0);
context.renderRun({...result,claims:[],limitations:['没有密码依据'],insufficient_evidence:true},true);
assert(all(surfaces.get('#answer')).some(n=>n.textContent==='没有密码依据'));
const legacy = {...result,claims:undefined,answer:'legacy answer'};
context.renderRun(legacy,true);
assert(all(surfaces.get('#answer')).some(n=>n.tag==='pre' && n.textContent==='legacy answer'));
assert.equal(calls,0);
context.renderRun({...result,context_read:{enabled:true,added_ids:['extra'],warnings:[]}},true);
assert(all(surfaces.get('#answer')).some(n=>n.textContent.includes('补充 1 条定义上下文')));
assert.equal(calls,0);
context.renderRun({...result,requested_backend:'hybrid_bilingual',lexical_expansion:{matches:[{term:'解码',english:'decode batch_decode'}]}},true);
assert.equal(surfaces.get('#backend').value,'hybrid_bilingual');
assert(all(surfaces.get('#answer')).some(n=>n.textContent.includes('解码 → decode batch_decode')));
assert.equal(calls,0);
console.log('Structured citations, text safety, refusal, legacy and zero-call replay checks passed');
