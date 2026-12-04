"""Local E5 ONNX embeddings and exact cosine search for a small corpus.

Reference: https://huggingface.co/intfloat/multilingual-e5-small
No remote code is loaded, no inference API is called, no download during search.
"""
import hashlib
import json
import os
import threading
import time
from functools import lru_cache
from dataclasses import dataclass
from pathlib import Path
from urllib.request import Request, urlopen
from .corpus import DATA

MODEL_ID = 'intfloat/multilingual-e5-small'
MODEL_REVISION = '614241f622f53c4eeff9890bdc4f31cfecc418b3'
MODEL_DIR = DATA / 'models' / 'multilingual-e5-small'
VECTOR_DIR = DATA / 'vectors'
PREPROCESSING = 'e5-prefix-mean-normalized-window512-stride64-v1'
MODEL_FILES = ['onnx/model.onnx', 'tokenizer.json', 'README.md']


class VectorError(ValueError):
    pass


@dataclass
class Window:
    ids: list
    attention_mask: list
    type_ids: list


def sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def prepare_model():
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    records = []
    for name in MODEL_FILES:
        destination = MODEL_DIR / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        url = f'https://huggingface.co/{MODEL_ID}/resolve/{MODEL_REVISION}/{name}'
        if not destination.exists():
            temporary = destination.with_suffix(destination.suffix + '.part')
            downloaded, next_report = 0, 32 * 1024 * 1024
            print(f'Downloading {name} from pinned upstream revision...', flush=True)
            with urlopen(Request(url, headers={'User-Agent': 'DocPilot/0.3'}), timeout=60) as response, temporary.open('wb') as out:
                while block := response.read(1024 * 1024):
                    out.write(block)
                    downloaded += len(block)
                    if downloaded >= next_report:
                        print(f'{name}: {downloaded / 1024 / 1024:.0f} MiB', flush=True)
                        next_report += 32 * 1024 * 1024
            os.replace(temporary, destination)
        records.append({'path': name, 'sha256': sha256(destination), 'bytes': destination.stat().st_size, 'url': url})
    manifest = {'model': MODEL_ID, 'revision': MODEL_REVISION, 'license': 'MIT (upstream model card)', 'files': records}
    (MODEL_DIR / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    return manifest


def dependencies():
    try:
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer
        return np, ort, Tokenizer
    except ImportError as exc:
        raise VectorError('向量组件未安装。请使用 .venv/Scripts/python.exe，或安装 requirements-vector.txt。') from exc


class Encoder:
    def __init__(self):
        np, ort, tokenizer_class = dependencies()
        path = MODEL_DIR / 'manifest.json'
        if not path.exists():
            raise VectorError('本地模型不存在，请先运行 python -m docpilot prepare-model。')
        self.manifest = json.loads(path.read_text(encoding='utf-8'))
        if self.manifest['revision'] != MODEL_REVISION or self.manifest['model'] != MODEL_ID:
            raise VectorError('模型身份不匹配，请重新下载固定版本。')
        for record in self.manifest['files']:
            if sha256(MODEL_DIR / record['path']) != record['sha256']:
                raise VectorError('模型文件校验失败，请重新下载。')
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(MODEL_DIR / 'onnx/model.onnx'), sess_options=options, providers=['CPUExecutionProvider'])
        self.tokenizer = tokenizer_class.from_file(str(MODEL_DIR / 'tokenizer.json'))
        self.tokenizer.no_truncation()
        self.tokenizer.no_padding()
        if [self.tokenizer.token_to_id(t) for t in ('<s>', '<pad>', '</s>')] != [0, 1, 2]:
            raise VectorError('Tokenizer special tokens 与固定模型预期不一致。')
        self.lock = threading.Lock()

    def windows(self, text):
        with self.lock:
            prefix, body = text.split(': ', 1)
            if prefix not in ('query', 'passage'):
                raise VectorError('E5 必须使用 query 或 passage 前缀。')
            prompt = self.tokenizer.encode(prefix + ': ', add_special_tokens=False).ids
            content = self.tokenizer.encode(body, add_special_tokens=False).ids
        capacity = 512 - 2 - len(prompt)
        result = []
        for start in range(0, max(len(content), 1), capacity - 64):
            ids = [0] + prompt + content[start:start + capacity] + [2]
            result.append(Window(ids, [1] * len(ids), [0] * len(ids)))
            if start + capacity >= len(content):
                break
        return result

    def encode(self, encoded):
        np, _, _ = dependencies()
        embeddings = []
        for offset in range(0, len(encoded), 4):
            batch = encoded[offset:offset + 4]
            size = max(len(e.ids) for e in batch)
            ids = np.full((len(batch), size), 1, dtype=np.int64)  # XLM-R pad token
            mask = np.zeros_like(ids)
            types = np.zeros_like(ids)
            for row, e in enumerate(batch):
                ids[row, :len(e.ids)] = e.ids
                mask[row, :len(e.ids)] = e.attention_mask
                types[row, :len(e.ids)] = e.type_ids
            available = {'input_ids': ids, 'attention_mask': mask, 'token_type_ids': types}
            outputs = self.session.run(None, {i.name: available[i.name] for i in self.session.get_inputs()})
            hidden = next((o for o in outputs if o.ndim == 3), None)
            if hidden is None:
                raise VectorError('预期 ONNX 输出 token hidden states，实际输出不兼容。')
            pooled = (hidden * mask[..., None]).sum(axis=1) / mask.sum(axis=1)[:, None]
            norms = np.linalg.norm(pooled, axis=1, keepdims=True)
            if not np.isfinite(pooled).all() or (norms <= 0).any():
                raise VectorError('模型产生无效向量。')
            embeddings.append((pooled / norms).astype(np.float32))
        return np.concatenate(embeddings)

    @lru_cache(maxsize=256)
    def query(self, text):
        # E5 query prefix is required even for Chinese.
        windows = self.windows('query: ' + text)
        return self.encode(windows).mean(axis=0), len(windows)


@lru_cache(maxsize=1)
def encoder():
    return Encoder()


def build_vectors():
    np, _, _ = dependencies()
    model = encoder()
    chunks = json.loads((DATA / 'index.json').read_text(encoding='utf-8'))
    windows, parents = [], []
    for chunk in chunks:
        text = 'passage: ' + chunk['title'] + '\n' + chunk['heading'] + '\n' + chunk['text']
        encoded = model.windows(text)
        windows.extend(encoded)
        parents.extend([chunk['id']] * len(encoded))
    started = time.perf_counter()
    vectors = model.encode(windows)
    VECTOR_DIR.mkdir(exist_ok=True)
    temporary = VECTOR_DIR / 'index.tmp.npz'
    np.savez_compressed(temporary, vectors=vectors, parents=np.array(parents))
    metadata = {'model': MODEL_ID, 'revision': MODEL_REVISION, 'preprocessing': PREPROCESSING,
                'model_sha256': model.manifest['files'][0]['sha256'],
                'corpus_sha256': sha256(DATA / 'index.json'), 'vector_sha256': sha256(temporary),
                'dimensions': int(vectors.shape[1]), 'chunks': len(chunks), 'windows': len(windows),
                'elapsed_seconds': round(time.perf_counter() - started, 3)}
    os.replace(temporary, VECTOR_DIR / 'index.npz')
    temp_meta = VECTOR_DIR / 'manifest.tmp.json'
    temp_meta.write_text(json.dumps(metadata, indent=2), encoding='utf-8')
    os.replace(temp_meta, VECTOR_DIR / 'manifest.json')
    return metadata


def exact_search(chunks, vectors, parents, query, version, k):
    np, _, _ = dependencies()
    query = np.asarray(query, dtype=np.float32)
    norm = np.linalg.norm(query)
    if not np.isfinite(query).all() or norm <= 0 or query.shape != (vectors.shape[1],):
        raise VectorError('查询向量无效或维度不一致。')
    scores = vectors @ (query / norm)
    by_id = {c['id']: c for c in chunks if c['version'] == version}
    best = {}
    for parent, score in zip(parents, scores):
        if str(parent) in by_id:
            best[str(parent)] = max(best.get(str(parent), -2), float(score))
    ranked = sorted(best, key=lambda key: (-best[key], key))[:k]
    return [{**by_id[key], 'score': round(best[key], 6)} for key in ranked]


def rrf(lists, k=5, constant=60):
    combined, scores, ranks = {}, {}, {}
    for name, items in lists.items():
        seen = set()
        for rank, item in enumerate(items, 1):
            key = item['id']
            if key in seen:
                continue
            seen.add(key)
            combined[key] = item
            scores[key] = scores.get(key, 0) + 1 / (constant + rank)
            ranks.setdefault(key, {})[name] = rank
    return [{**combined[key], 'score': round(scores[key], 8), 'ranks': ranks[key]}
            for key in sorted(scores, key=lambda key: (-scores[key], key))[:k]]


class VectorSearcher:
    def __init__(self, chunks):
        np, _, _ = dependencies()
        meta_path = VECTOR_DIR / 'manifest.json'
        if not meta_path.exists():
            raise VectorError('向量索引不存在，请先运行 python -m docpilot build-vectors。')
        self.meta = json.loads(meta_path.read_text(encoding='utf-8'))
        if self.meta['corpus_sha256'] != sha256(DATA / 'index.json'):
            raise VectorError('文档索引已变化，请重新 build-vectors，禁止混用旧向量。')
        if self.meta['revision'] != MODEL_REVISION or self.meta['preprocessing'] != PREPROCESSING:
            raise VectorError('模型或预处理版本不一致，请重新 build-vectors。')
        if self.meta['vector_sha256'] != sha256(VECTOR_DIR / 'index.npz'):
            raise VectorError('向量文件校验失败，请重新 build-vectors。')
        with np.load(VECTOR_DIR / 'index.npz', allow_pickle=False) as saved:
            self.vectors, self.parents = saved['vectors'], saved['parents']
        if self.vectors.shape != (self.meta['windows'], self.meta['dimensions']) or len(self.parents) != len(self.vectors):
            raise VectorError('向量形状与元数据不匹配。')
        self.chunks = chunks

    def search(self, query, version, k=5, expand=True):
        local = encoder()
        if local.manifest['files'][0]['sha256'] != self.meta['model_sha256']:
            raise VectorError('查询与文档使用了不同模型权重，请重建索引。')
        vector, windows = local.query(query)
        result = exact_search(self.chunks, self.vectors, self.parents, vector, version, k)
        return {'query': query, 'expanded_query': query, 'version': version, 'mode': 'vector',
                'embedding_model': MODEL_ID, 'query_windows': windows, 'results': result}


class HybridSearcher:
    def __init__(self, lexical, vector):
        self.lexical, self.vector = lexical, vector

    def search(self, query, version, k=5, expand=True):
        a = self.lexical.search(query, version, k=20, expand=expand)
        b = self.vector.search(query, version, k=20)
        result = {'query': query, 'expanded_query': a['expanded_query'], 'version': version,
                'mode': 'hybrid_rrf', 'embedding_model': MODEL_ID, 'query_windows': b['query_windows'],
                'results': rrf({'bm25': a['results'], 'vector': b['results']}, k=k)}
        if 'lexical_expansion' in a:
            result['lexical_expansion'] = a['lexical_expansion']
            result['mode'] += '_bilingual'
        return result
