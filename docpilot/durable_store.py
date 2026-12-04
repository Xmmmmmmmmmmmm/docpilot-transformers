"""Local request journal and process-scoped run lock, separate from checkpoints."""
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path


class DurableError(ValueError):
    pass


def checked_id(run_id):
    if not isinstance(run_id, str) or not re.fullmatch(r'[a-f0-9]{32}', run_id):
        raise DurableError('运行编号必须是32位小写十六进制ID')
    return run_id


@contextmanager
def run_lock(database, run_id):
    """OS releases the lock on normal exit or process termination; no stale lease."""
    checked_id(run_id)
    folder = Path(database).parent/'locks'; folder.mkdir(parents=True, exist_ok=True)
    path = folder/(Path(database).stem+'-'+run_id+'.lock')
    with path.open('a+b') as handle:
        handle.seek(0, 2)
        if handle.tell() == 0:
            handle.write(b'0'); handle.flush()
        handle.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise DurableError('同一运行正在其他进程执行，请稍后查看状态') from None
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == 'nt':
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


class Journal:
    def __init__(self, database):
        self.database = Path(database).resolve()
        self.database.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.execute('PRAGMA journal_mode=WAL')
            conn.executescript('''
                CREATE TABLE IF NOT EXISTS docpilot_threads (
                    run_id TEXT PRIMARY KEY, initial_state TEXT NOT NULL, pause_after_tool INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS docpilot_requests (
                    run_id TEXT NOT NULL, sequence INTEGER NOT NULL, status TEXT NOT NULL,
                    payload TEXT, PRIMARY KEY(run_id, sequence)
                );
            ''')

    def connect(self):
        # Callers use a context manager and explicitly close through a wrapper.
        return _connection(self.database)

    def create(self, run_id, state, pause):
        with self.connect() as conn:
            try:
                conn.execute('INSERT INTO docpilot_threads VALUES (?, ?, ?)',
                             (checked_id(run_id), json.dumps(state, ensure_ascii=False), int(pause)))
            except sqlite3.IntegrityError:
                raise DurableError('运行已存在，使用resume而不是重新开始') from None

    def thread(self, run_id):
        with self.connect() as conn:
            row = conn.execute('SELECT initial_state,pause_after_tool FROM docpilot_threads WHERE run_id=?',
                               (checked_id(run_id),)).fetchone()
        if row is None:
            raise DurableError('运行不存在')
        return json.loads(row[0]), bool(row[1])

    def uncertain(self, run_id):
        with self.connect() as conn:
            return [r[0] for r in conn.execute(
                "SELECT sequence FROM docpilot_requests WHERE run_id=? AND status='in_flight' ORDER BY sequence",
                (checked_id(run_id),))]

    def reserve(self, run_id, sequence):
        with self.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            row = conn.execute('SELECT status,payload FROM docpilot_requests WHERE run_id=? AND sequence=?',
                               (run_id, sequence)).fetchone()
            if row:
                return False, row[0], json.loads(row[1]) if row[1] else None
            conn.execute("INSERT INTO docpilot_requests VALUES (?, ?, 'in_flight', NULL)", (run_id, sequence))
        return True, 'in_flight', None

    def finish(self, run_id, sequence, status, payload):
        if status not in ('complete', 'failed'):
            raise DurableError('请求日志状态错误')
        with self.connect() as conn:
            updated = conn.execute(
                "UPDATE docpilot_requests SET status=?,payload=? WHERE run_id=? AND sequence=? AND status='in_flight'",
                (status, json.dumps(payload, ensure_ascii=False), run_id, sequence))
            if updated.rowcount != 1:
                raise DurableError('请求日志已变化，停止执行')


@contextmanager
def _connection(database):
    conn = sqlite3.connect(str(database), timeout=15)
    try:
        with conn:
            yield conn
    finally:
        conn.close()
