"""串行化同一 OlivOS 插件进程内的读改写。网络调用留在锁外。"""

import uuid
from itertools import chain
from threading import RLock

from . import config, images
from .data import Index, ModeConflict, key_hash, merge, normalize
from .jsonio import read_json, write_json


def _load(path, pending):
    if not path.exists():
        write_json(path, {"data": {}})
    doc = read_json(path)
    if not isinstance(doc, dict) or not isinstance(doc.get("data"), dict):
        raise ValueError(f"{path} 缺少 data 对象")
    for identifier, unit in doc["data"].items():
        try:
            value = normalize(unit, pending)
            if not pending and key_hash(value["keyword"]) != identifier:
                raise ValueError("关键词和 HASH 不一致")
            doc["data"][identifier] = value
        except ValueError as error:
            raise ValueError(f"{path} 中的 {identifier} 无效: {error}") from error
    return doc


def _stamp(path):
    stat = path.stat()
    return stat.st_mtime_ns, stat.st_size, stat.st_ino


class ExternalEdit(OSError):
    pass


class Store:
    def __init__(self, log):
        self.log = log
        self.lock = RLock()
        self.custom_path = config.DATA_PATH / "custom.json"
        self.cache_path = config.DATA_PATH / "cache.json"
        self.reload()

    def reload(self):
        with self.lock:
            conf = config.load_config()
            custom = _load(self.custom_path, pending=False)
            cache = _load(self.cache_path, pending=True)
            # 通过时先提交词库。如果进程在清理待审队列前终止，按同一次提交的 UUID 恢复。
            approved = custom.get("last_approved")
            if approved is not None and not isinstance(approved, str):
                raise ValueError("last_approved 应为 UUID 字符串")
            if approved in cache["data"]:
                del cache["data"][approved]
                write_json(self.cache_path, cache)
            index = Index(custom["data"])
            self.stamps = {path: _stamp(path) for path in (self.cache_path, self.custom_path)}
            self.conf, self.custom, self.cache, self.index = conf, custom, cache, index
            self.dirty = False

    def _check_files(self):
        # 外部编辑或重载失败时，不允许旧的内存副本覆盖磁盘。
        for path, stamp in self.stamps.items():
            if _stamp(path) != stamp:
                raise ExternalEdit(f"{path} 已被外部更改，请检查后重载")

    def match(self, message, place):
        with self.lock:
            return self.index.match(message, place)

    def keywords(self):
        with self.lock:
            return [entry["keyword"] for entry in self.custom["data"].values()]

    def pending(self):
        with self.lock:
            return [(uid, unit["keyword"]) for uid, unit in self.cache["data"].items()]

    def preview(self, identifier):
        with self.lock:
            return self.cache["data"].get(identifier)

    def get(self, identifier):
        with self.lock:
            return self.custom["data"].get(identifier)

    def _save_queue(self, items):
        doc = dict(self.cache, data=items)
        self._check_files()
        write_json(self.cache_path, doc)
        self.stamps[self.cache_path] = _stamp(self.cache_path)
        self.cache = doc
        self.dirty = False

    def flush(self):
        with self.lock:
            if self.dirty:
                self._save_queue(self.cache["data"])

    def _publish(self, identifier, unit):
        # 上个 UUID 的队列修改落盘后，才能覆盖恢复标记。
        self.flush()
        entries = self.custom["data"].copy()
        key = key_hash(unit["keyword"])
        entries[key] = merge(entries.get(key), unit)
        self._save_entries(dict(self.custom, data=entries, last_approved=identifier))

    def _save_entries(self, doc):
        index = Index(doc["data"])
        self._check_files()
        write_json(self.custom_path, doc)
        self.stamps[self.custom_path] = _stamp(self.custom_path)
        self.custom, self.index = doc, index

    def submit(self, author, keyword, replies, mode, auto):
        identifier = str(uuid.uuid4())
        unit = normalize(
            dict(author=author, keyword=keyword, reply=replies, match_type=mode), pending=True
        )
        with self.lock:
            old = self.get(key_hash(keyword))
            if old and old["match_type"] != mode:
                raise ModeConflict()
            if auto:
                self._publish(identifier, unit)
            else:
                self._save_queue({**self.cache["data"], identifier: unit})
        return identifier, unit

    def review(self, identifier, approve):
        with self.lock:
            items = self.cache["data"].copy()
            unit = items.pop(identifier, None)
            if unit is None:
                return None
            if approve:
                self._publish(identifier, unit)
                self.cache = dict(self.cache, data=items)
                self.dirty = True
                try:
                    self.flush()
                except OSError:
                    self.log(3, "OlivaUTU 词条已生效，待审队列将在下次写入或重启时恢复。")
            else:
                self._save_queue(items)
                self._cleanup(unit)
            return unit

    def delete(self, identifier):
        with self.lock:
            entries = self.custom["data"].copy()
            unit = entries.pop(identifier, None)
            if unit is not None:
                self._save_entries(dict(self.custom, data=entries))
                self._cleanup(unit)
            return unit

    def _cleanup(self, unit):
        try:
            images.cleanup(unit, chain(self.custom["data"].values(), self.cache["data"].values()))
        except OSError as error:
            self.log(3, f"OlivaUTU 图片清理失败: {error}")
