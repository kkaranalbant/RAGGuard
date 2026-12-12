import sqlite3
from contextlib import contextmanager
from threading import RLock

from langgraph.checkpoint.base import (
    WRITES_IDX_MAP,
    BaseCheckpointSaver,
    CheckpointTuple,
    get_checkpoint_metadata,
)


class LocalSaver(BaseCheckpointSaver):
    def __init__(self, path):
        super().__init__()
        self.lock = RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS steps (
          thread TEXT, ns TEXT, id TEXT, parent TEXT, kind TEXT, data BLOB,
          PRIMARY KEY(thread,ns,id));
        CREATE TABLE IF NOT EXISTS writes (
          thread TEXT, ns TEXT, id TEXT, task TEXT, idx INTEGER, channel TEXT, kind TEXT, data BLOB,
          PRIMARY KEY(thread,ns,id,task,idx));
        """)

    def get_tuple(self, config):
        c = config["configurable"]
        thread, ns = c["thread_id"], c.get("checkpoint_ns", "")
        target = c.get("checkpoint_id")
        with self.lock:
            row = self.db.execute(
                "SELECT id,parent,kind,data FROM steps WHERE thread=? AND ns=? AND (? IS NULL OR id=?) ORDER BY id DESC LIMIT 1",
                (thread, ns, target, target),
            ).fetchone()
            if row is None:
                return None
            key, parent, kind, data = row
            state, meta = self.serde.loads_typed((kind, data))
            pending = [
                (task, ch, self.serde.loads_typed((fmt, value)))
                for task, ch, fmt, value in self.db.execute(
                    "SELECT task,channel,kind,data FROM writes WHERE thread=? AND ns=? AND id=? ORDER BY task,idx",
                    (thread, ns, key),
                )
            ]

        def cfg(v):
            return {
                "configurable": {
                    "thread_id": thread,
                    "checkpoint_ns": ns,
                    "checkpoint_id": v,
                }
            }

        return CheckpointTuple(cfg(key), state, meta, cfg(parent) if parent else None, pending)

    def put(self, config, checkpoint, metadata, new_versions):
        c = config["configurable"]
        key = checkpoint["id"]
        kind, data = self.serde.dumps_typed((checkpoint, get_checkpoint_metadata(config, metadata)))
        with self.lock, self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO steps VALUES(?,?,?,?,?,?)",
                (
                    c["thread_id"],
                    c.get("checkpoint_ns", ""),
                    key,
                    c.get("checkpoint_id"),
                    kind,
                    data,
                ),
            )
        return {"configurable": {**c, "checkpoint_id": key}}

    def put_writes(self, config, writes, task_id, task_path=""):
        c = config["configurable"]
        with self.lock, self.db:
            for i, (channel, value) in enumerate(writes):
                kind, data = self.serde.dumps_typed(value)
                self.db.execute(
                    "INSERT OR REPLACE INTO writes VALUES(?,?,?,?,?,?,?,?)",
                    (
                        c["thread_id"],
                        c.get("checkpoint_ns", ""),
                        c["checkpoint_id"],
                        task_id,
                        WRITES_IDX_MAP.get(channel, i),
                        channel,
                        kind,
                        data,
                    ),
                )


@contextmanager
def saver(factory):
    engine = factory.kw["bind"]
    if engine.dialect.name == "postgresql":
        from langgraph.checkpoint.postgres import PostgresSaver

        url = engine.url.set(drivername="postgresql").render_as_string(hide_password=False)
        with PostgresSaver.from_conn_string(url) as pg:
            pg.setup()
            yield pg
    else:
        local = LocalSaver(engine.url.database + ".checkpoints")
        try:
            yield local
        finally:
            local.db.close()
