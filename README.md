# OlivaUTU · OlivaUpToYou

OlivOS 词库投稿插件。用户提交关键词和候选回复，管理员审核后生效。一个关键词可以有多条随机回复。普通消息只匹配一次，命中词条后才调用 `set_block(True)`。

## 安装与升级到 0.1.0

1. 停止 OlivOS。升级前备份 `plugin/conf/OlivaUTU/`、`plugin/data/OlivaUTU/` 和 `data/images/OlivaUTU/`。保留原配置、待审队列、词库和图片。
2. 把 `OlivaUTU.opk` 放在 OlivOS 的 `plugin/app/` 下。也可以安装源码目录 `plugin/app/OlivaUTU/`，其中应直接包含 `app.json`。两种方式只保留一份。
3. 启动后编辑 `plugin/conf/OlivaUTU/config.json`。将下面示例中的 ID 换成自己使用的账号，在插件菜单点击“重载配置”。新安装默认没有管理员、免审用户和通知收件人。
4. 用普通用户发送 `/submit 早安-早上好|今天也加油-contain`。管理员私聊机器人发送 `/submit pending`，复制 UUID，用 `/submit pending UUID` 预览，确认后使用 `/pass UUID`。发送“大家早安”应收到一条回复。

```json
{
    "ADMINISTRATORS": ["123456789"],
    "NEW_SUBMISSION_RECEIVE_PRIVATE": ["123456789"],
    "NEW_SUBMISSION_RECEIVE_GROUP": [],
    "WHITE_USERS": []
}
```

**升级时检查旧配置中的管理员和通知接收者。** 0.0.4 曾预填一个固定账号，升级会保留已有配置。若该账号不属于维护者，请手动移除。新版本会递归补齐缺省配置，数字 ID 统一转为字符串。通知列表为空也能通过待审列表审核。未设置管理员时只允许免审用户投稿。

沿用原版的全局词库和 ID 列表，所有启用本插件的账号共享权限、队列和词条。跨平台数字 ID 可能相同，建议只在同一信任范围启用。审核结果通过处理审核命令的机器人通知作者。建议在私聊中审核，群聊预览对群内成员可见。

## 命令

命令前缀为 `/`、`.` 或 `。`，支持以 @机器人 开头。`submit` 可写为 `sbm` 或 `投稿`。尖括号表示需替换的参数，方括号表示可选。

| 权限 | 命令 | 作用 |
| --- | --- | --- |
| 用户 | `/submit help` | 查看简要用法 |
| 用户 | `/submit [add] <关键词>-<回复>[-模式]` | 发起投稿，用竖线分隔随机候选回复 |
| 用户 | `/submit list [页码]` | 每页 10 条。在支持的 OneBot V11 上，无页码且有 11–500 条时尝试合并转发 |
| 用户 | `/getHash <关键词>` | 获取已发布词条使用的 HASH |
| 管理员 | `/submit pending [页码]` | 查询待审 UUID 和关键词 |
| 管理员 | `/submit pending <UUID>` | 查看投稿内容 |
| 管理员 | `/pass <UUID>` | 通过，别名为 adopt、采纳、通过 |
| 管理员 | `/reject <UUID>` | 拒绝，别名为 no、拒绝 |
| 管理员 | `/submit show <HASH>` | 查看作者及完整回复 |
| 管理员 | `/submit del <HASH>` | 删除整个词条及不再使用的图片 |

- `/submit 猫-喵` 只匹配“猫”。`/submit 天气-记得带伞-prefix` 可匹配“天气如何”。`/submit 下雨-记得带伞-contain` 可匹配“今天下雨了”。
- 关键词中的连字符写作 `\-`，回复中的字面竖线写作 `\|`。普通回复可以含连字符，末尾要保留字面量 `-full` 时写作 `\-full`。OP/CQ 消息段内部不切分。
- 同一关键词仅保留一种模式，避免新投稿改变全部历史回复的触发方式。相同模式合并作者和新回复，旧数据的重复回复权重保留。免审用户直接发布并收到成功提示，不再发送待审通知。
- 发生转发异常或协议不支持时只回第一页，可用 `/submit list 2` 继续。适配器若静默丢弃合并转发，可直接指定页码，包含第一页。
- `filter` 的 `FILTER_GROUP_TYPE` 和 `FILTER_PRIVATE_TYPE` 各自支持 `blacklist` 或 `whitelist`，对应两个 `*_LIST`。群聊按群 ID 过滤，私聊按用户 ID 过滤，命令也遵守过滤规则。管理员权限与 `WHITE_USERS` 免审权限独立。

## 数据和匹配规则

沿用两个 UTF-8 JSON 文件中的 `data` 对象。已审核的 `custom.json` 按关键词 UTF-8 字节的 MD5 十六进制串索引，待审的 `cache.json` 按 UUID 索引。此标识只用于查找。已审核的 `author` 是 ID 列表，待审的 `author` 是单个 ID。旧词条缺少下列可选字段时使用示例中的默认值。

```json
{
    "author": ["123456789"],
    "keyword": "早安",
    "reply": ["早上好", "今天也加油"],
    "match_type": "full",
    "match_place": 3,
    "priority": 0
}
```

- `match_place` 为 1 时仅群聊，2 时仅私聊，3 时两者均可。此值控制触发范围，词条列表仍为共享列表。
- `priority` 是整数，较小的先匹配。同值依次优先全文、前缀、包含，再按关键词从长到短、字典序排序。两端空白会被去掉，正文区分大小写。旧版已有的 `contain` 词条现在会实际触发，升级前建议检查过短的关键词。
- 读取时构建全文字典及排序好的前缀、包含列表。普通消息不会读磁盘。编辑前先关闭插件，保存后重载再开启。文件的时间、大小或文件标识变化时，写操作会被阻止直到重载。加载错误会记录日志并保留上一份可用数据，首次加载失败时修复文件后可用菜单重试。
- 同一插件进程内用锁保护读改写，单文件经同目录临时文件替换。审核通过先提交词库和顶层 `last_approved`，再移除待审记录。如果中途终止，下次加载会按此 UUID 清理已通过记录。请勿多进程共写同一目录。回退时停止 OlivOS 并成套恢复之前的备份。
- 新投稿允许文字、普通 OP 表情和回复中的 QQ 图片。仅下载指定 QQ 图床的 HTTPS 图片，不跟随重定向。单次至多 4 张，单张 5 MiB、2500 万像素，使用 Pillow 校验 JPEG、PNG、GIF、WebP。协议端需能读取 `data/images/OlivaUTU/`。旧版已保存的回复保持原样，升级前请检查来自不可信来源的消息码。

## 从 ChanceCustom 迁移普通词条

在源码根目录运行以下命令。输出必须是一个尚不存在的文件。

```shell
python -m tools.import_chance path/to/ChanceCustom/custom.json converted.json
```

工具只转换 v2 的 `data.unity` 全局文本词条，保留 `matchPlace` 和 `priority`，将 `perfix` 归一化为 `prefix`，将星号分隔的回复转成列表，并处理常见转义。账号专属词库、分群限制、正则表达式、初始化、脚本、分页和消息码会报告并跳过。工具不执行脚本，也不写入运行中的插件目录。

先查看跳过报告并检查同优先级词条的顺序。停机并备份后，空库可使用转换结果作为 `plugin/data/OlivaUTU/custom.json`。已有词库请仅合并确认无冲突的 `data` 项，保留现有顶层字段。不要同时启用两个插件中相同的规则，以免重复响应或相互阻断。

## 开发与验证

在仓库根目录使用 Python 3.9+。单元测试使用标准库，图片内容校验依赖 Pillow。构建产物位于 `dist/OlivaUTU.opk`。

```shell
python -m unittest discover -s tests -v
python -m tools.build
```

| 文件 | 职责 |
| --- | --- |
| `main.py` | OlivOS 事件入口、菜单和重载 |
| `commands.py`、`service.py` | 消息解析、权限判断、通知和原生转发 |
| `data.py`、`store.py`、`jsonio.py` | 词条校验、匹配索引、审核持久化、文件替换 |
| `images.py`、`config.py` | 图片下载清理、配置与消息模板 |

### 参考实现

- [OlivOS 22ac88a](https://github.com/OlivOS-Team/OlivOS/tree/22ac88a/OlivOS/core/core) 的 `pluginAPI.py`、`API.py`、`messageAPI.py` 和 `opkAPI.py` 用于核对分发、拦截、消息码与安装包。转发使用事件方法，不读取账号令牌。原版的 UserConfDB 封装没有接入业务，保留 JSON 为唯一数据源。
- [ChanceCustom e9d76b6](https://github.com/OlivOS-Team/ChanceCustom/tree/e9d76b6/ChanceCustom) 的 `load.py`、`replyCore.py` 和 `replyReg.py` 用于核对 v2 格式、匹配范围及转义。
- [OlivaDiceCore](https://github.com/OlivOS-Team/OlivaDiceCore/tree/544fa43/OlivaDiceCore)、[OlivaDiceJoy](https://github.com/OlivOS-Team/OlivaDiceJoy/tree/44d3115/OlivaDiceJoy) 和 [OlivaDiceMaster](https://github.com/OlivOS-Team/OlivaDiceMaster/tree/1596735/OlivaDiceMaster) 用于对照事件入口、统一消息处理和管理命令的组织方式。运行时无须安装这些插件。

许可证见 [LICENSE](LICENSE)。
