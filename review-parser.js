// Evidence input helpers shared by the browser and the Node regression checks.
function parseEvidence(text, selectedPath, sourcePaths) {
  let current = selectedPath;
  const resolve = value => {
    value = value.trim().replace(/`/g, '').replace(/\\/g, '/');
    if (sourcePaths.includes(value)) return value;
    const matches = sourcePaths.filter(p => p.split('/').pop() === value);
    if (matches.length === 1) return matches[0];
    throw Error('找不到文档：' + value + '。请选择已导入的文档。');
  };
  return text.normalize('NFKC').split(/[\n,，、;；]+/).filter(s => s.trim()).map(line => {
    line = line.trim().replace(/`/g, '');
    const m = line.match(/^(?:(.+?)\s*:\s*)?(?:第\s*)?(\d+)\s*(?:[-–—~～至]\s*(\d+))?\s*行?$/);
    if (!m) throw Error('无法识别证据：' + line + '。可直接填写 25-28，或用下方按钮添加当前文档行号。');
    current = resolve(m[1] || current);
    const start = Number(m[2]), end = Number(m[3] || m[2]);
    if (start < 1 || end < start) throw Error('证据起止行号不正确');
    return {path: current, start, end};
  });
}
if (typeof module !== 'undefined') module.exports = {parseEvidence};
