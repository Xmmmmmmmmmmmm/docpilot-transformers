"""Transparent BM25 baseline, not semantic/vector retrieval.

Chinese support here is a small declared glossary, not a general translator.
"""
import json
import math
import re
from collections import Counter
from .corpus import DATA

GLOSSARY = {
    "填充": "padding", "补齐": "padding", "截断": "truncation", "批量": "batch batching",
    "分词": "tokenizer tokenization", "保存": "save_pretrained", "加载": "from_pretrained load",
    "安装": "installation install pip", "离线": "offline", "缓存": "cache",
    "预处理": "preprocessing", "分类": "classification", "推理": "inference pipeline",
    "特殊标记": "special tokens", "最大长度": "max_length", "注意力掩码": "attention_mask",
    "张量": "tensors return_tensors", "故障": "troubleshooting", "报错": "error troubleshooting",
    "不同长度": "padding truncation", "自动类": "AutoModel AutoTokenizer",
}


def tokens(text):
    return re.findall(r"[a-z0-9_]+", text.lower())


class Searcher:
    def __init__(self, chunks=None):
        self.chunks = chunks if chunks is not None else json.loads((DATA / "index.json").read_text(encoding="utf-8"))
        self.counts = [Counter(tokens(c["title"] + " " + c["heading"] + " " + c["text"])) for c in self.chunks]
        self.lengths = [sum(c.values()) for c in self.counts]
        self.avg = sum(self.lengths) / max(1, len(self.lengths))
        self.df = Counter(t for counts in self.counts for t in counts)

    def search(self, query, version, k=5, expand=True):
        expanded = query
        if expand:
            expanded += " " + " ".join(value for key, value in GLOSSARY.items() if key in query)
        query_tokens = set(tokens(expanded))
        ranked = []
        for chunk, counts, length in zip(self.chunks, self.counts, self.lengths):
            if chunk["version"] != version:
                continue
            score = 0.0
            for token in query_tokens:
                tf = counts[token]
                if tf:
                    idf = math.log(1 + (len(self.chunks) - self.df[token] + .5) / (self.df[token] + .5))
                    score += idf * tf * 2.5 / (tf + 1.5 * (.25 + .75 * length / max(self.avg, 1)))
            if score > 0:
                ranked.append({**chunk, "score": round(score, 5)})
        ranked.sort(key=lambda x: (-x["score"], x["id"]))
        return {"query": query, "expanded_query": expanded.strip(), "version": version,
                "mode": "bm25_glossary" if expand else "bm25", "results": ranked[:k]}
