# 工作台与审核流程 · 0.20.0

**Create → Review → Write**。工作台生成的问答、手写笔记和外部 Agent 提交的内容都进入同一个审核服务。以下源码路径相对于 `ankiforge_ai/`。

## 学习任务的两个起点

- 在 Anki 打开 `ui/learning_page.py` 或经 Agent 的 `project` 动作开始。以当前用户配置和学习库内的项目为单位，共用 `agent/projects.py` 的资料、范围、偏好、计划、版本与批次关联。等待接手时没有后台推送和隐式模型调用。未送审输入和项目编辑走本地保存路径。旧工作台仍有独立的临时输入。
- `document/learning_source.py` 处理章节与位置，`learning_office.py` 和 `learning_pdf.py` 区分文本、图和缺口。仅引用模式会重新核对文件。Agent 通过限时授权分段读取或按需取图。计划可单独编辑，首批也能将计划与草稿同时提交。生成质量由读过材料的方法与 Agent 决定。
- `agent/project_drafts.py` 将学习点、来源与已有版本化草稿放进同一事务。草稿按分配预留，写入后按实际回执结算。章节暂停或重试无需替换其他批次。更改目标或追加资料会指出待复查处，用户已有内容保留。
- `agent/learning_library.py` 管理通用与课程偏好和可选方法。本次要求优先。方法 JSON 不执行脚本。`ui/card_feedback.py` 通过 `agent/feedback.py` 只将一次授权选中的旧卡交给 Agent。修改后仍需预览和批准。
- `ui/agent_review.py` 与 `ui/batch_panel.py` 分开维护批改范围和写入选择。勾选请求绑定版本，可撤回。内容检查沿用逐项依赖，轻量检查和先答后对照分别记录。学习任务和旧版草稿经同一写入和冲突处理路径。Qt 与摘要共用 `ui/learning_theme.py`。原生预览由目标笔记类型渲染，`agent/study_face.py` 仅用于主动创建的可选学习卡。

## 手写或内置生成到草稿

- `ui/card_maker_panel.py` 处理 Qt 窗口、用户动作和异步结果。工作台服务密钥（API key）仅在本次会话使用（session-only）。导入不会触发生成。用户主动生成时附带目标和结构化选项，个人偏好文字需要本次勾选。
- `workbench/` 是纯 Python 应用层，负责状态、失效规则、审核命令与生成生命周期。Qt、具体 Anki 适配器（concrete Anki adapters）和服务请求留在外层。`document/`、`intelligence/`、`pipeline/` 分别承载文档、生成规划和候选处理逻辑。
- `BeginnerFlowSession` 仍保存工作台临时状态。兼容桥（compatibility bridge）将版本、计数、安全标识和状态投影到不含正文的快照。生成生命周期的兼容别名（compatibility alias）保留旧调用路径。旧工作台写入协调器不参与当前批准流程。
- 新的整批生成会替换旧候选。文档失败分块重试需显式确认，沿用原请求的目标、服务、设置和剩余预算。重试时重新决定是否附发当前偏好文字。回调核对请求、运行标识、设置和调用预算记录。重试按候选标识追加本次新结果，保留已有编辑、复制及审核决定，清除过期的查重与写入预览。
- `ui/workbench_factory.py` 从当前批次整理来源和初始选择。可用的 `SourceSpan` 提供文件简名和可靠位置。工作台采用 `ready / review / blocked` 初检状态，近重复（near-duplicate）只提供配对线索。实际提交另查学习库。详见[来源和偏好](card_quality_and_source_evidence.md)。

## 草稿、连接与恢复

`agent/workbench.py` 从工作台提交内容计算稳定任务编号。`agent/service.py` 的 `local_batch` 在相同请求重试时返回原任务。旧任务已取消、记录正文已清除或完成批次写入的笔记全部移除时，本机工作台可询问是否另开一批。用户同意后，由原编号和学习库身份派生后继编号。再次打开会找到同一后继草稿。此操作仅供本地工作台，外部客户端断线后应查询原任务。

本机连接默认关闭。CLI 和可选 MCP 适配器经 `agent/transport.py` 提交请求。外部操作包括读取能力、在授权牌组内搜索、提交、修订、打开和查询任务。网络线程只把请求送入有限队列。普通后台线程（ordinary background thread）不能直接操作 Anki 学习库。`ui/agent_controller.py` 在主线程定时接收请求并绑定当前学习库，通过 QueryOp 读取，通过 CollectionOp 写入。关闭学习库时停止连接并关闭审核窗口。

`agent/service.py` 按用户配置保存任务、版本、学习偏好与回执。`agent/edits.py` 负责本机审核编辑的暂存和合并。外部修订会锁定过时预览，冲突需要用户逐项选择。未正式保存的本地改动不提供给 Agent。工作台的八项常规偏好由 `workbench/preferences.py` 单独定义。数据清理见[隐私说明](ai_settings_and_privacy.md)。

## 模板、批准与回读

`agent/templates.py` 核验单向、双向、可选反向和原生 Cloze。`agent/occlusion.py` 单独核对原生图片遮挡结构。创建独立 AnkiForge Basic 须在连接与模板页单独确认。现有模板保持原样。[兼容表](compatibility-018.md)列出各类型的实际支持范围。

`ui/agent_review.py` 等待当前预览、公式及图片加载完整。用户在 Anki 批准后，服务重新核对版本、目标、选中项、渲染结果与重复项。`agent/existing.py` 另对已有笔记复核授权牌组、版本、媒体和卡片序号，只允许保留原卡的更新。`agent/collection.py` 执行学习库操作和回读。逐项记录用于重启后核对，无法确认的项目保留待核对状态。详见[写入与恢复](write_safety_and_traceability.md)。

## 早期设计约定

早期界面设计的 warm charcoal / soft orange visual pass 属于独立视觉层（separate final layer），不改变写入条件。原设计对候选相似提示的限定仍适用（not a semantic deduplication engine）。
