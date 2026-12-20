from copy import deepcopy
from pathlib import Path

from .jsonio import read_json, write_json

DATA_PATH = Path("plugin/data/OlivaUTU")
CONFIG_FILE = Path("plugin/conf/OlivaUTU/config.json")
IMAGE_PATH = Path("data/images/OlivaUTU")

DEFAULT_CUSTOM_CONFIG = {
    "NICKNAME": "Priestess",
    "ADMINISTRATORS": [],
    "WHITE_USERS": [],  # 白名单用户，请小心填写
    "NEW_SUBMISSION_RECEIVE_GROUP": [],
    "NEW_SUBMISSION_RECEIVE_PRIVATE": [],
    "filter": {
        "FILTER_GROUP_TYPE": "blacklist",  # blacklist/whitelist
        "FILTER_PRIVATE_TYPE": "blacklist",  # blacklist/whitelist
        "FILTER_GROUP_LIST": [],
        "FILTER_PRIVATE_LIST": [],
    },
    "msgCustom": {
        "PERMISSION_DENIED": "仅管理员可执行此命令。",
        "NOT_CONFIGURED": "尚未设置审核管理员，请联系机器人维护者。",
        "EMPTY_LIST": "词库暂无词条。",
        "MODE_CONFLICT": "该关键词已有其他匹配方式，请按原模式投稿或由管理员先删除旧词条。",
        "HELP": "/submit 关键词-回复1|回复2[-full/contain/prefix]\n/submit list [页码]，/getHash 关键词\n管理员可用 /submit pending 查看待审投稿，/submit show 或 del 加 HASH，/pass 或 /reject 加 UUID。",
        "NEW_SUBMISSION_RECEIVED": "你有一则新投稿申请！\n[作者]-[{author}]\n[关键词]-[{keyword}]\n[回复词]-{reply}\n[匹配类型]-[{match_type}]\n请使用以下命令审核：\n/pass {sbm_uuid}",
        "SUBMISSION_DELIVERED": "投稿已被提交✅，请等候审核通过\nUUID:{sbm_uuid}",
        "SUBMISSION_NOT_FOUND": "UUID为[{sbm_uuid}]的投稿未被找到:\n404 Not Found⚠️",
        "SUBMISSION_PASSED": "UUID为[{sbm_uuid}]的投稿已被通过！✅",
        "SUBMISSION_REJECTED": "UUID为[{sbm_uuid}]的投稿未被通过❌",
        "DATA_DELETED": "HASH为[{key_hash}]的回复词已删除✅",
        "DATA_NOT_FOUND": "HASH为[{key_hash}]的回复词未被找到:\n404 Not Found⚠️",
        "DATA_SHOW": "HASH-[{key_hash}]\n[作者]-{author}\n[关键词]-[{keyword}]\n[回复词]-{reply}\n[匹配类型]-[{match_type}]",
    },
}


def _complete(obj, defaults):
    if not isinstance(obj, dict):
        raise ValueError("配置项应为 JSON 对象")
    for key, default in defaults.items():
        if obj.get(key) is None:
            obj[key] = deepcopy(default)
        elif isinstance(default, dict):
            _complete(obj[key], default)
        elif not isinstance(obj[key], type(default)):
            raise ValueError(f"配置项 {key} 类型错误")
        elif isinstance(default, list):
            if any(type(i) not in (int, str) for i in obj[key]):
                raise ValueError(f"配置项 {key} 应为 ID 列表")
            obj[key] = [str(i) for i in obj[key]]


def load_config():
    raw = read_json(CONFIG_FILE) if CONFIG_FILE.exists() else {}
    conf = deepcopy(raw)
    _complete(conf, DEFAULT_CUSTOM_CONFIG)
    for scope in ("GROUP", "PRIVATE"):
        key = f"FILTER_{scope}_TYPE"
        mode = conf["filter"][key].lower()
        if mode not in ("blacklist", "whitelist"):
            raise ValueError(f"无效的过滤方式 {key}")
        conf["filter"][key] = mode
    for key in DEFAULT_CUSTOM_CONFIG["msgCustom"]:
        try:
            render(
                conf,
                key,
                sbm_uuid="id",
                key_hash="hash",
                author="1",
                keyword="key",
                reply=["text"],
                match_type="full",
            )
        except (ValueError, TypeError, AttributeError, IndexError, KeyError) as error:
            raise ValueError(f"消息模板 {key} 格式错误") from error
    if conf != raw:
        write_json(CONFIG_FILE, conf)
    return conf


def allowed(conf, group, target):
    filters = conf["filter"]
    scope = "GROUP" if group else "PRIVATE"
    listed = str(target) in filters[f"FILTER_{scope}_LIST"]
    return listed == (filters[f"FILTER_{scope}_TYPE"] == "whitelist")


class _Values(dict):
    def __missing__(self, key):
        return "NaN"


def render(conf, template, **values):
    return conf["msgCustom"][template].format_map(_Values(values))
