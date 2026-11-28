# -*- coding: utf-8 -*-
"""Lưu 'Danh sách đã lưu' và 'Yêu thích' dạng JSON trong thư mục profile của addon."""
import json
import os
import time


class Store(object):
    def __init__(self, path):
        self.path = path

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, list) else []
        except (IOError, OSError, ValueError):
            return []

    def save(self, items):
        folder = os.path.dirname(self.path)
        if folder and not os.path.isdir(folder):
            os.makedirs(folder)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def has(self, item_id):
        return any(i.get("id") == item_id for i in self.load())

    def add(self, item):
        """Thêm (hoặc đưa lên đầu nếu đã có). Trả về True nếu là mục mới."""
        items = self.load()
        old = [i for i in items if i.get("id") == item["id"]]
        items = [i for i in items if i.get("id") != item["id"]]
        entry = dict(old[0]) if old else {}
        entry.update(item)
        entry["added"] = int(time.time())
        items.insert(0, entry)
        self.save(items)
        return not old

    def remove(self, item_id):
        items = self.load()
        self.save([i for i in items if i.get("id") != item_id])

    def get(self, item_id):
        return next((i for i in self.load() if i.get("id") == item_id), None)

    def rename(self, item_id, name):
        items = self.load()
        for i in items:
            if i.get("id") == item_id:
                i["name"] = name
        self.save(items)
