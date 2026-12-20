"""OlivOS 入口。框架通过关键字 plugin_event、Proc 调用静态方法。"""

from .service import handle
from .store import Store


class Event:
    store = None
    enabled = True

    @staticmethod
    def init(plugin_event, Proc):
        Event.store = None
        Event.enabled = True
        Event._load(Proc)

    @staticmethod
    def _load(proc):
        try:
            if Event.store is None:
                Event.store = Store(proc.log)
            else:
                Event.store.reload()
        except (OSError, ValueError) as error:
            proc.log(4, f"OlivaUTU 加载失败，未启用新配置: {error}")
            return
        if not Event.store.conf["ADMINISTRATORS"]:
            proc.log(3, "OlivaUTU 尚未配置 ADMINISTRATORS，普通投稿不可用。")
        proc.log(2, "OlivaUTU 已加载配置及词库。")

    @staticmethod
    def group_message(plugin_event, Proc):
        if Event.enabled and Event.store is not None:
            handle(plugin_event, Event.store, group=True)

    @staticmethod
    def private_message(plugin_event, Proc):
        if Event.enabled and Event.store is not None:
            handle(plugin_event, Event.store, group=False)

    @staticmethod
    def menu(plugin_event, Proc):
        if plugin_event.data.namespace != "OlivaUTU":
            return
        action = plugin_event.data.event
        if action == "plugin_reload":
            Event._load(Proc)
        elif action in ("plugin_on", "plugin_off"):
            Event.enabled = action == "plugin_on"
            Proc.log(2, "OlivaUTU 已开启" if Event.enabled else "OlivaUTU 已关闭")

    @staticmethod
    def save(plugin_event, Proc):
        if Event.store is not None:
            Event.store.flush()
