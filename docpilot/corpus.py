"""Download an immutable upstream snapshot and preserve source-line provenance."""
import hashlib
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
VERSION = "v4.57.1"
PAGES = ["quicktour", "pipeline_tutorial", "models", "fast_tokenizers",
         "pad_truncation", "tokenizer_summary", "llm_tutorial",
         "chat_templating", "installation", "troubleshooting"]


def get(url):
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers={"User-Agent": "DocPilot-learning/0.1"}), timeout=35) as r:
                return r.read()
        except HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise RuntimeError(f"Download failed (HTTP {exc.code}): {url}") from exc
            time.sleep(attempt + 1)
        except Exception:
            if attempt == 2:
                raise
            time.sleep(attempt + 1)


def sync(revision):
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("revision must be a full 40-character commit SHA")
    if (DATA/'manifest.json').exists() and json.loads((DATA/'manifest.json').read_text(encoding='utf-8')).get('profile'):
        raise ValueError('当前为扩充语料；禁止用基础sync静默降回10篇。请使用快照显式恢复。')
    raw_dir = DATA / "raw" / revision
    raw_dir.mkdir(parents=True, exist_ok=True)
    manifest = {"version": VERSION, "revision": revision,
                "fetched_at": datetime.now(timezone.utc).isoformat(), "files": []}
    # Fetch the license before retrieving content; retain it with the snapshot.
    license_bytes = get(f"https://raw.githubusercontent.com/huggingface/transformers/{revision}/LICENSE")
    (DATA / "UPSTREAM_LICENSE").write_bytes(license_bytes)
    for page in PAGES:
        source_path = f"docs/source/en/{page}.md"
        url = f"https://raw.githubusercontent.com/huggingface/transformers/{revision}/{source_path}"
        content = get(url)
        local = raw_dir / f"{page}.md"
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(content)
        manifest["files"].append({"path": source_path, "local": str(local.relative_to(ROOT)),
                                  "sha256": hashlib.sha256(content).hexdigest(), "download_url": url})
    # Only publish a manifest once every required file has downloaded.
    (DATA / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def split_markdown(text, max_chars=2200):
    """Group whole paragraphs/fences; never split a fenced code block.

    Oversized blocks are deliberately retained whole. They are flagged in the
    index rather than silently truncating a runnable example.
    """
    lines = text.splitlines()
    title, heading = "Document", ""
    block, block_start, fenced, marker = [], 1, False, ""
    in_comment = False
    blocks = []
    for n, line in enumerate(lines, 1):
        match = re.match(r"^\s*(`{3,}|~{3,})", line)
        if match:
            fence = match.group(1)
            if not fenced:
                fenced, marker = True, fence
            elif fence[0] == marker[0] and len(fence) >= len(marker):
                fenced = False
        if not fenced and not match and "<!--" in line:
            in_comment = True
        hidden_comment = in_comment
        if in_comment and "-->" in line:
            in_comment = False
        h = re.match(r"^(#{1,6})\s+(.+)", line) if not fenced and not match and not hidden_comment else None
        if h:
            if block:
                blocks.append((block_start, n - 1, heading, "\n".join(block)))
                block = []
            heading = h.group(2)
            if h.group(1) == "#":
                title = heading
        # Remove non-content markup but retain original line coordinates.
        cleaned = "" if hidden_comment or (re.match(r"^\s*(\[\[autodoc\]\]|</?(?:Tip|hfoptions|hfoption)\b)", line) and not fenced) else line
        if not block:
            block_start = n
        block.append(cleaned)
        if not line.strip() and not fenced:
            blocks.append((block_start, n, heading, "\n".join(block)))
            block = []
    if block:
        blocks.append((block_start, len(lines), heading, "\n".join(block)))
    chunks, current = [], None
    for start, end, h, content in blocks:
        if not content.strip():
            continue
        if current and (current[2] != h or len(current[3]) + len(content) > max_chars):
            chunks.append(current)
            current = None
        if current is None:
            current = [start, end, h, content]
        else:
            current[1] = end
            current[3] += "\n" + content
    if current:
        chunks.append(current)
    return title, chunks


def build():
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    chunks = []
    for item in manifest["files"]:
        raw = (ROOT / item["local"]).read_bytes()
        if hashlib.sha256(raw).hexdigest() != item["sha256"]:
            raise ValueError(f"Snapshot integrity mismatch: {item['path']}")
        lines = raw.decode('utf-8').splitlines()
        regions = item.get('regions', [{'start': 1, 'end': len(lines)}])
        all_parts = []
        for region in regions:
            first, last = region['start'], region['end']
            if not 1 <= first <= last <= len(lines):
                raise ValueError('Source region outside original file')
            title, parts = split_markdown('\n'.join(lines[first-1:last]))
            title = region.get('title', title)
            all_parts.extend((title, start+first-1, end+first-1, heading, content) for start,end,heading,content in parts)
        for title, start, end, heading, content in all_parts:
            chunk_id = hashlib.sha256(f"{manifest['revision']}:{item['path']}:{start}:{end}".encode()).hexdigest()[:16]
            chunks.append({"id": chunk_id, "title": title, "heading": heading, "text": content,
                           "path": item["path"], "start": start, "end": end,
                           "version": manifest["version"], "revision": manifest["revision"],
                           "source_kind": item.get('source_kind', 'guide'),
                           "oversized": len(content) > 2200,
                           "url": f"https://github.com/huggingface/transformers/blob/{manifest['revision']}/{item['path']}#L{start}-L{end}"})
    # Preserve the existing pinned snapshot identity on every OS. The original
    # Windows snapshot used CRLF; never let platform newline conversion alter it.
    payload=json.dumps(chunks,ensure_ascii=False,indent=2).replace('\n','\r\n').encode('utf-8')
    (DATA / 'index.json').write_bytes(payload)
    return chunks
