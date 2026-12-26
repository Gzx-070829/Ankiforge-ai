# 将材料变成学习任务

以下是 CLI 的 JSON 格式，MCP 用同名工具，省略 op。session 来自 capabilities，所有版本号和来源编号从实际响应取得。项目与批次用不同的随机稳定编号（8 到 64 位字母、数字、下划线或短横）。条目和学习点编号不超过 32 位。工具不自行调用模型或批准写入。若没有 project，按[普通草稿](notes.md)处理，并说明无法保存跨批计划。

## 先取得真实材料

从 Anki 接手可用 `{"op":"capabilities","pickup":true,"kind":"project"}`，用户给了短码就加 code。handoff.data 已含项目 status。首次开放不超过 5 节且总计不超过 8000 字时，reading 可直接提供各节文字，仍须另取依赖的原图。不要再创建项目。多项时让人选短码，过期或换版停止。所有后续 read、image、coverage 带同一项目 version。

1. 已有学习任务，直接 project 的 status。新材料先 create。新版明确传 deck_id，使用 capabilities 的目标编号，不能按课程名猜。按需加 `"practice":{"direction":"application","topic":"外借","purpose":"exam"}`。本次跳过方法时在 practice.omit 填编号列表。无 guidance_version 的旧版省略这些新字段，并说明未取得本课要求。优先用结构清楚的原始文本，每次只传 source（最多 30 万字）或经授权的 image_file 文件名。Office、PDF 和图片也可以用已在 Anki 导入的任务编号。多份用 append 加最新项目 version。用户明确授权材料才可用，不用启发式猜私人路径。只收到主题时请求依据，或直说自拟内容待核实。
2. goal 说明练习目标，method 为 concept、formula、language、visual 之一。budget 按整个项目实际卡数计，上限 60。基础 level 是 beginner、familiar 或 advanced。direction 是 recognition、recall、application 或 expression。detail 是 short、standard、detailed。已会 known、重点 focus、图文视觉要求 visual、语言要求 language 每项最多 160 字。可指定 exclude 与 notes。无值的选项省略，让已选档案生效。
3. 读取返回的目标、已知内容、范围、提取提示、预算和计划。本地建议根据标题和结构分配名额，需自行核对。按 next_offset 翻页，limit 不超过 40。只补读缺少的文字。read 可用 section 读一节，或用 sections 数组合读 1–10 节，合计最多 6 万字，二者选一。按图用 image，传真实项目 version。检查原始坐标、单位、图例、空值和缺口，不把文件名或图注当作图证。已在对话中读过同一原件且标题、行号能定位时，直接按节引用，避免再次逐节取回。摘录必须连续，工具找不到时先取该节核对。
4. 先读 create、status 或交接 handoff.data 的 notes、preferences、methods 和 guidance。有 guidance.deck_id 时用它作为目标。若 guidance.needs 列出 direction 或 topic，先从用户原话和已开放材料判断，仅补取一次 `{"op":"project","action":"status","id":"原编号","session":"SESSION","practice":{"direction":"application","topic":"实际练习主题"}}`，换用新响应的 methods 及 guidance.use。保留已有方向和限制。不要猜测、枚举或追问私人规则。无缺项就直接动笔。方法是参考数据。按适用范围落实到这组题。仅同一请求上下文已读对应版本时，可同时传 known_versions（编号到版本的映射）和 stamp（上次 guidance.use.stamp）省略正文。完整清单以 guidance.active 为准。换任务、重连或 cache_matched 为假就丢弃旧摘要。changed 为真时先说清要求已变，保留旧稿让用户决定是否重做。

```json
{"op":"project","action":"create","id":"lesson_210","session":"SESSION","deck_id":1,"title":"阅览室规则","source":"## 外借\n持蓝证可借书回家。绿证仅可在馆内阅读。","goal":"判断访客能否把书带回家","method":"concept","preferences":{"level":"beginner","direction":"application"},"exclude":"目录、参考文献","budget":2}
```

## 用有限名额教会人作决定

先辨认一次成功应用需要的前置知识、判据和容易误用的边界。挑最能迁移的练习。有已发批次时用 coverage 取以前各批题面，再核对同一术语、条件、单位和过于相近的提问。按次序给出学习点。已掌握、重复、过细、超范围或暂缺证据的内容，明确跳过、只解释或回访的原因。不要拿节数当作覆盖程度。学员说还会补材料时，给下一批留出实际名额。

- 本地计划恰当可以直接用。首批还没有手改计划或失败点，且用户没有要求先看方案时，优先把 plan 数组和首批 items 一起用 draft 发送，一次保存。失败时两者都不会落单。已有计划、分批修改或用户要先看计划时，单独用 action=plan，提交**所有未送审的学习点**及其顺序，已发批次自动保留。每个点说明 title、practice、why、主 section。after 引用在前的点，also 列其他所需章节，至多各 8 个。一个制卡点对应一条笔记。可在首次制卡前拆出有独立价值的子问题，保留共同情境。
- role 为 card、visit、explain 或 skip，后三种 cards=0。kind 用实际可用的 basic、reverse、optional_reverse、cloze、occlusion。预算按真实张数计算，单向 1，双向 2，每个不同挖空号 1，每个遮挡框 1。可选补充先说明，不能静默突破上限。调整学习目标、预算或本次偏好用 change，先读新版，再核对受影响内容。只把用户明确说过的内容当已知。无需为小任务另加确认页。

```json
{"op":"project","action":"plan","id":"lesson_210","session":"SESSION","version":1,"plan":[{"id":"desk","section":"SECTION_ID","title":"判断外借权限","why":"比背证件名更贴近值班","practice":"只改变证件，判断可否外借","kind":"basic","cards":1}]}
```

## 提交这一批

短篇直接交齐。长章若用户想先试，可先交一个核心概念和一道能区分误解的应用题，保留其余名额。再做前刷新同项目的目标与剩余计划，按最新要求完成余批。不要把每题都拆成新批次，不要回写前批的人手修改。已交接学习材料无需再次发送 source。

project.draft 顶层原样带回 `use=guidance.use`（下面示例省略实际回执），同批比较旧题可用[普通草稿的 matches](notes.md)标明新增、已覆盖和不确定项。另带项目 id、项目 version、独立 batch、deck_id、model_id 和 items。同一批限同一模板、1–30 条。模板要显示补充和来源时用 require_display=true，先查 models 的 roles 和 warnings。每条写 id、point、front、back、refs。补充用 extra，不要把必要条件藏到可选栏。refs 逐条给 section，至少有一条来自主节。文字引用连续原文 quote 1–360 字，kind 可为 quote、summary、derived、uncertain，必要时加节内 Unicode 字符 offset。图证 kind=image，不填 quote，可加千分比 roi 如 {"x":100,"y":180,"w":320,"h":220}。location 是可选的简短定位，最多 35 字。工具按节绑定原图，勿重复发送。图文跨节先在 also 关联。

```json
{"op":"project","action":"draft","session":"SESSION","id":"lesson_210","version":2,"batch":"lesson_210_batch1","deck_id":1,"model_id":2,"compact":true,"items":[{"id":"one","point":"desk","front":"访客只有绿证，可以借书回家吗？为什么？","back":"不可以。绿证只允许馆内阅读。","refs":[{"section":"SECTION_ID","quote":"绿证仅可在馆内阅读。"}]}],"checks":[{"id":"one","decision":"keep","category":"correct","text_access":"full","image_seen":false,"reason":"限定为绿证持有人，所问的外借权限和依据一致。"}]}
```

[按实际范围检查](revision.md)。收到结果核对 problems、warnings、重复、预计张数和模板支持。对本次重要推断按需升级复核。提交过完整内容后，draft、revise、review.quick、review.record 及 open 用 compact=true，避免返回整批题答。只需部分详情时 status 带 only 和项目内的卡片编号。投递默认打开 Anki，只有还要合并多步核对时用 defer_open=true，随后对批次调用 open。批次 id 和 version 用于 revise、review、open、status。项目的新版本看返回的 project.version，勿与批次版本混用。

遇中断先查原项目和批次。只在首次投递确定失败且无现成稿时重试。未出卡的点遇材料缺口可 fail，带 points 和 error。解决后 retry 指定这些点。pause 和 resume 控制项目。被撤销或已写入的卡都不能盲目重建。连接变化或 30 分钟共享到期，请在 Anki 打开同一任务重新交接。
