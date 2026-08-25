# Knowledge Gap Preview / 知识缺口预览

Knowledge Gap Preview is an **experimental, session-only self-assessment**. It asks **up to three by default** about source-grounded plan points, or **one or two when fewer meaningful essential points exist**, and **never more than five**. The user selects Mastered, Uncertain, Needs review, or Unknown; there is no AI grading and it is **not objective measurement** of knowledge or ability.

知识缺口预览是**实验性的会话内自评**。默认最多询问三个有来源依据的计划知识点；有意义的核心知识点较少时只询问一到两个，任何情况下都不超过五个。用户自行选择“已掌握、不确定、需要复习、未知”；系统不进行 AI 诊断评分，也不是对知识或能力的客观测量。

The status-only adjustment can demote or skip a mastered point and promote a needs-review point inside the existing card hard cap. Point facts and source chunks do not change. It uses **zero extra Provider calls**, stores no answers, and is **not persisted** after the window session. Skip leaves the original plan unchanged; any preview failure falls back to the original plan.

状态调整只能在现有卡片硬上限内降低或跳过“已掌握”点、提高“需要复习”点；事实与来源片段不变。此步骤不增加 Provider 调用，不保存答案，窗口会话结束后不持久化。跳过或预览失败时继续使用原计划。
