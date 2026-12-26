# 沿用获准的出题要求

AnkiForge 0.26.1 与五个 Skills 1.9.0 一起使用。内置方法包与技能版本独立。用户操作见[个人方法](course_methods.md)。完整请求以 [Skill](../skills/ankiforge/SKILL.md)、[普通草稿](../skills/ankiforge/references/notes.md)和[项目](../skills/ankiforge/references/projects.md)为准。

## 连接与起草

首次使用先让助手实际执行 capabilities。工具请求包含诊断程序发出的调用，插件不能据此验证某款宿主或账号。短码用于定位交接，授权由本机状态决定。MCP 的八个工具沿用原名，省略 op。CLI 默认从标准输入读取 JSON。也可以在解压后的 ankiforge 目录直接使用下列命令。

```text
python scripts/forge.py doctor --mcp
python scripts/forge.py prepare --deck "摄影练习" --method formula --direction application --topic "帧间隔"
```

日常制卡跳过诊断。不要把日志中的连接数据发给他人。

| 任务 | 动笔前 | 提交 |
| --- | --- | --- |
| 普通小请求 | capabilities 带 prepare。deck 用全名，或传 deck_id，省略两者则取当前普通牌组 | submit 用同一目标、同一 method，原样附 use |
| 助手新项目 | capabilities 取得目标。project.create 带 deck_id、学习目标和必要的 practice | project.draft 绑定项目版本和批次编号，附 use |
| Anki 发起 | 用户交接后 capabilities 带 pickup、kind 及相应短码，查看 handoff.data | 继续该项目，不重建。有 guidance.deck_id 时使用该目标 |
| 续作 | project.status 核对新版本和范围，必要时看选定章节 | 按剩余计划与最新要求起草 |
| 选题修改 | 仅读取获准的选择、现有意见和可用的 teaching 提示 | 用原任务和版本，只修选中字段，按需重看最新预览 |

普通路径在 guidance 内读取 notes、preferences、methods 和 active。项目路径中前三项在项目顶层，active 在 guidance 内。起草凭据为 guidance.use 整个对象。遇到 needs 时，只从本次要求和已开放材料判断缺少的练习方向或主题。用 prepare 或带 practice 的 project.status 补一次，不能靠枚举关键词探测私人规则。回传当前收到的 use，工具只记录版本一致的取用过程。未带凭据的旧稿不补造来源。

缓存仅在同一连接、同一目标与相同要求下复用。known_versions 之外带回上次的 stamp。只认当前 active。没有明确的缓存命中就丢弃旧内容。若本机档案、授权、版本或牌组变化，重新匹配，向用户说明差异。旧版插件没有 guidance_version 时退回普通功能，说明无法确认个人方法，省略新版字段。

## 内容与旧卡

按本次明示、课程、通用偏好的顺序处理。练习类别选 concept、formula、language 或 visual。练习动作另用 direction，应用为 application，理解为 recognition，表达为 expression，回忆为 recall。purpose 可选 exam 或 understand。临时省略用 omit。

先看能否用错误做法得满分。考虑改变一个有依据的条件，或直接要求写出分岔的一步。无数字分类把同一非决定性细节放进不同答案的情境。跨题捷径可用 set_check 标明关联条目、猜法、错误原因与最小修正。没有问题就省略。字面检查无法判断全部语义。

有单牌组查询授权才按关键词搜索，先读 summary，按需查看 detail。保留原卡和复习历史需要沿用原模板、笔记编号和修订标识。原位更新使用普通 submit，项目草稿可以附比较建议。matches 的 new、update、covered、pending 需要逐项给理由。相同目标的旧笔记已经够用时可直接建议复习。禁止为了达到数量要求强行添加或改写。断线按原编号查状态，逐项检查，禁止代替确认。

本轮没有把 Agent 调用托管到插件内，没有改全局客户端配置。SDK 工具握手、实际 CLI 往返和当前会话生成三种证据请分开看。
