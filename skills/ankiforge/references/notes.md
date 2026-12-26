# 连接、来源和普通草稿

以下用 Skill 根目录为工作目录。MCP 参数省略 op，CLI 用标准输入，不把原文拼进终端指令。普通单批追加、原位修改和 0.19 兼容路径使用 submit。新版长任务优先使用 project。

优先使用已连接的 ankiforge MCP 工具，参数省略 op。也可用 Python 3.9+ 运行 [标准库客户端](../scripts/forge.py)。已连接时直接执行 `python scripts/forge.py prepare --deck "普通牌组全名" --method concept --direction application --topic "本次重点"` 或发下面的 capabilities JSON。只有诊断时才用 doctor。其余请求用 JSON 序列化器构造，将 UTF-8 JSON 对象经标准输入送至 `python scripts/forge.py`。不要将原文拼进命令行。独立测试连接可附 `--link 文件`。MCP 可用独立环境运行 [forge_mcp.py](../scripts/forge_mcp.py) 的 `--doctor` 和 `--config codex` 或 `--config json` 检查设置。

快速制卡第一步可发 `{"op":"capabilities","prepare":{"deck":"阅览室","method":"concept","topic":"外借","direction":"application"}}`。deck 省略时取当前牌组。method 选 concept、formula、language、visual。topic 限 80 字。方向明确就带 direction。如 guidance.needs 提示缺项，结合本次授权材料补一遍 prepare，不枚举私人主题。按需带 purpose 或 omit。核实 guidance.deck_id、method、notes、preferences、methods、practice_hint。active 是本次可用版本。提交时把返回的 **guidance.use 整个对象**放到同级 use，不能只传 stamp。旧版没有 guidance_version，说明未取得本课问法，按返回支持的字段制卡，省略 use、matches、set_check 和裁图。勿把课程名称当牌组名推断绑定。

在普通请求的 prepare、项目请求的 practice 可按需放 `"languages":{"v":1,"source":"en","question":"zh","answer":"en","check":"zh"}`。只传要求改变的项目。支持 zh、en、ja、ko、fr、de、es、pt、it、ru、ar。保留返回的 guidance.use，查看 guidance.languages 和 language_overrides。无需改变课程默认值。

只读取本次任务需要的 capabilities 字段。短码取件仅返回当前交接和必要能力，缺少全局列表时沿用交接目标，不另取无关资料。明确要求优先。按名称匹配目标，默认用 deck_id 和 model_id。歧义时询问，缺少兼容模板时提示在“连接与权限”创建独立问答类型。连接失败时运行 `python scripts/forge.py doctor --mcp`，区分连接、复核和 SDK 状态。`--config codex` 或 `--config json` 可用已有解释器生成配置。不要擅自登记客户端或切换学习库。

用随机任务 id，如 uuid.uuid4().hex，贯穿修订、批准与重试。任务 id 为 8–64 位，条目 id 为 1–32 位，限 ASCII 字母、数字、短横与下划线。每批 1–30 条笔记，其中最多修改 10 条不同的已有笔记。可按本次要求传 preferences，如 {"level":"beginner","budget":2,"detail":"short"}，不改变长期偏好。

短对话单批由 capabilities 直接到 submit，以下旧版最小示例在新版需增加实际 use，附[本批自查 checks](revision.md) 和 compact=true，默认打开审核。仅有对话时把已核实的相关要点整理成短 source，locator 标“会话整理 · 对应主题”，quote 连续引用整理稿，保留用户纠正的条件。不要传无关聊天或已纠正的旧说法。有正式原件时引用原件。

```json
{"op":"submit","session":"SESSION","id":"example_01","deck_id":1,"model_id":2,"goal":"想起外借条件","method":"concept","source":"蓝证可以借书，绿证仅限馆内阅读。","items":[{"id":"a","front":"图书借回家需要哪种颜色的证件？","back":"蓝证。","evidence":[{"locator":"原创示例","quote":"蓝证可以借书","kind":"quote"}]}]}
```

- goal 最多 300 字。文字材料 source 最多 10 万字。evidence 为 1–8 条，locator 是 1–100 字的文档简名和区块，不含路径。文字依据含 1–360 字连续原文 quote，可给 kind（quote、summary、derived、uncertain）及不含查询参数的 HTTPS 引用 url。重复摘录使用 offset，CRLF 转 LF 后按 Unicode 码点从零计。单段可简写 quote 和 locator。
- 如果依据就是随卡图片，使用 `{"kind":"image","locator":"标定图 · 右侧水平段"}`，不附 quote 或 offset。它绑定校正方向后的图像版本，不能证明读图结论。学习卡 3 的图证核实整图后可在该图证对象加千分比矩形 roi 和 practice_crop=true，保留刻度、轴、单位、图例、必要的空值规则。若题设与原页标题冲突，先在 front 说清本次题设。裁取不确定就保留全页。可与文字依据混合。新增项都只有图证时可省略 source。
- front 最多 500 字，back 最多 1500 字，extra 最多 600 字，普通文本或受限 MathJax。用 \(...\) 或 \[...\] 并用 JSON 序列化器转义。长式按推理步骤分成短式，无需样式、宏或排版命令。若报不支持的命令，保留数学含义，改用基础记号，沿用原任务编号。双向题的两个方向都要能独立作答。optional_reverse 用 reverse 控制。原生 cloze 的 front 如“水的化学式是 {{c1::H₂O}}。”，back 可空。一个编号生成一张，不在补充或来源添加挖空。
- 图片使用已授权图片文件夹的文件名 image_file，CLI 增加 `--images 目录`。PNG/JPEG 单图 ≤4 MiB，800 万像素，整批文件 ≤5 MiB，请求 ≤8 MiB。caption 为背面图注，双向模板没有补充或来源栏时，图注、补充与来源仅留在任务中。仅在确认支持 occlusion 的模板时使用 occlusions 数组，每个不重叠矩形生成一张。按方向校正后左上为原点，x、y、w、h 为宽高千分比整数，1–6 个。逐一确认标记被遮住，其他可见标注不泄题。
- 已有笔记先取得用户在 Anki 对单个牌组本次授权。传 `{"op":"search","session":"SESSION","deck_id":1,"query":"外借","view":"summary","limit":4}`。只读足以判断的内容。选中后保留原 query 并换 view=detail、加 note_id。若 capabilities 含 detail_batch，多个已选项改用 note_ids 传 1–10 个不同编号，省略单个编号、limit 和 offset。按编号核对 hits 与 omissions，不能按返回顺序套用。摘要分页的 limit 最多 10，按需传 next_offset 作为 offset。说明 complete、skipped 和 notice 中的限制。查询只回传笔记里的内容。没有独立附加栏的双向卡，原任务中的图注、来源和补充不会带入，不要在更新笔记时附加这些字段。仅对确认的 editable 命中提交同类型更新，每项只需 id、note_id、revision 和需要更改的字段。全为更新且不改来源可省略 source。版本过期先重读差异，不删旧卡重建。

同目标仅缺一句且可安全修改，用上述原位项。目标改变就另提新题。可以在 submit 顶层添加 `"matches":[{"id":"a","note_id":123,"revision":"按 detail 原样取","decision":"new","reason":"已有定义，本题练条件判断"}]`。每条关联一项和同牌组同模板、已授权可编辑的旧笔记，最多 10 条。原位更新传 update，已有同题同答传 covered，有疑问传 pending，后二者默认不勾选。非完全相同的 covered 会回到待确认。项目不原位更新。仅需复习时可指出对应旧卡，无须为了凑数提交。卡片存在不说明本人已掌握。

## 审核、修订与恢复

看 assessment 各项及实际 preview_cards。收到 budget_notice 时先和本次张数要求核对。摘录匹配只能证明存在。核对整卡能否答、条件和单位是否正确、来源能否回访、是否值得再练。只改实际需要的字段。例中若把题面换成“蓝证和绿证哪个可外借”，就从主动提取变成了选择，只有目标改变时才这样做。

```json
{"op":"revise","session":"SESSION","id":"example_01","version":1,"changes":[{"id":"a","extra":"绿证仅限馆内阅读。"}]}
```

改题答、补充或 selected 时只传变动字段。换图请同时核对并传回已有图注、图证位置及重新确认的 occlusions。移除图片传 image 为 null，并将图证换成文字依据。修改文字摘录时附上新 source，重验整条 evidence 时只传允许的输入字段，不回传来源版本摘要或行号。冲突先读最新任务，保留用户改动。



普通 submit 和新版 project.draft 均支持 checks 与 compact=true，详见[审核](revision.md)。目标模板无法显示要求的字段时先换兼容模板或请用户选择，否则明确说明哪些只留在草稿里。学习卡为用户主动创建的单向模板，问题和方向放 front，核心结论、必要前提放 back，步骤例子放 extra，来源由工具从依据生成。不要改造已有模板。
