const assert=require('node:assert/strict');
const {parseEvidence}=require('../review-parser.js');
const path='docs/source/en/chat_templating.md', sources=[path,'docs/source/en/pad_truncation.md'];
assert.deepEqual(parseEvidence('chat_templating.md：78–84、93—97',path,sources),[
  {path,start:78,end:84},{path,start:93,end:97}]);
assert.deepEqual(parseEvidence('第 78 至 84 行',path,sources),[{path,start:78,end:84}]);
assert.deepEqual(parseEvidence('78',path,sources),[{path,start:78,end:78}]);
assert.deepEqual(parseEvidence('`docs/source/en/pad_truncation.md`:25-28',path,sources),[{path:sources[1],start:25,end:28}]);
assert.throws(()=>parseEvidence('9-2',path,sources));
assert.throws(()=>parseEvidence('../../.env:1-2',path,sources));
console.log('6 evidence input regression checks passed');
