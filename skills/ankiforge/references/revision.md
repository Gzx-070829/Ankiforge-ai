# 检查和原位修改

## 同批的真实误解

合看题干与上一题翻面，按一次可能的错误策略实际作答。若能蒙对，优先只改变一个条件，或改问决定结论的依据。相同术语、复用定义或有意迁移本身无需改。能在起草时修好就修。仍需用户判断时在 submit 或 project.draft 顶层选填 `"set_check":[{"ids":["a","b"],"shortcut":"沿用上题的结论","why":"两题的许可对象不同，但只问能否进门，混淆权限也答对","fix":"第二题只改为能否带走书，并要求指出谁有权借出"}]`。每处指明 2–3 项，文字各最多 240 字，至多 6 处。没有就省略，不另开一轮模型。

## 有范围的修改先取范围

从 Anki 接手时先用 `{"op":"capabilities","pickup":true,"kind":"selection"}`，旧卡用 feedback，独立作答用 review。若有用户指定的六位短码，加 code。返回的 handoff.data 已完成对应 selection、feedback 或 prepare 读取，下文直接使用。旧版或已有完整交接指令时再手动读取。

返回 teaching 时只对选中项使用当前适用出题要求，优先遵守本次要求。规则不代表有权读取其他卡或原文。用户改题想以后沿用时，引导在 Anki 核对改前改后，点“以后也这样问”，可只试一次。不要把理由或原题私自带到其他会话。

逐条看 selected 中的 trial_issue.reason 和 detail。这是临时意见，不是学习记录。“能猜对”时让错误解法和正确解法的结果分开，或改问决定性一步。“理由没懂”时补上最短的成立条件。“已经会了”不代表用户允许排除或换题。只改有依据且需要改的字段，不把修改选择当作写入清单。只查改过的条目，按最新版本复查。不要索要试答内容或扩大到整批。

- 用户勾选了草稿条目时，传 `project` 的 `{"action":"selection","session":"SESSION","id":"BATCH_ID","version":3}`，把 3 换成交接指令中的版本。版本不符、撤回、过期或未给版本时停止，请用户提供当前指令，不要改用最新版本重试。读取 requirements、selected、version 和本次 selection。用 revise 原样带回 selection、当前 version、session 和批次 id。changes 每项只有 id 和要改的 front 或 back。不能改动用户补充、媒体、依据、张数或非勾选项。按原范围复查。用户要拆并卡或改变结构时，先列现状、预计新增和删除张数、受影响的历史，再给独立方案，不在文字补丁中偷偷改变。
- 用户在 Anki 发来原卡反馈时，用 project，action=feedback 和本次反馈 id。按原牌组和类型提交普通 submit，新建草稿 id 并带 feedback=反馈编号。items 仅含自定 id、原 note_id、revision 和必要的 front、back、extra 字段。现有摘录不能证明原件仍在，不要假称核对了新事实、图像或全文。保留助记和无关手改。遇到缺原件、条件不全或结构要变时明确说清。手动编辑、过期或换连接后请求可能失效，请按原任务查状态，不要改用搜索扩大范围。
- 其他简单修订见[普通草稿](notes.md)。已有任务改目标用 project.change。一次临时意见不能写成长期习惯，建议用户在学习偏好中选本次、课程或通用范围。

## 发回所选条目的最小修改

只发需要改动的字段。将以下示例中的会话、批次、版本、范围和条目值替换为工具返回的值，MCP 直接调用 revise 时去掉 op。

```json
{"op":"revise","session":"SESSION","id":"BATCH_ID","version":2,"selection":"SELECTION","changes":[{"id":"ITEM_ID","back":"新的简短答案。"}],"compact":true}
```

revise 不接受 checks。带 selection 的修订回执仅列本次修改的条目，total_items 是整批条数。修改成功后记录核对意见时另用 review.quick，只报本次实际复查的内容，以服务器刚返回的新版本为准。请求被拒时先核对工具定义和错误原因，不能丢掉 selection 或放宽范围。

## 默认轻量自查

首次制卡时可把 checks 附在 submit 或 project.draft 请求里。已提交或局部改动用 review 的 quick，带 session、批次 id 和最新 version，checks 只写实际检查过的条目。请求已含完整检查时，quick、record、revise 和 open 用 compact=true 保留检查范围与待办，按需用 status 取 only 指定项。按同章合并，不以颜色或确定性检查代表正确。例子见[项目](projects.md)。各条提供 id、decision、category、reason、text_access、image_seen。reason 最多 260 字，给出可核对的理由，避免每条一句套话。范围 full 表示已看该题所依赖的完整原文，excerpt 是只看摘录，none 是没有文字依据。image_seen 仅在这张卡有随卡图且你确实看过时填 true。只读了课件页图、没有给此卡附图时填 false，可在 reason 说明核对了哪一页。未覆盖处在 uncovered 写清，最多 200 字。

- keep 配 correct。可选润色用 optional 配 optional，保留正确答案。
- 需要修改用 revise 配 fact、condition、unsupported、citation、off_topic、goal、burden 之一。仅建议最小必要补丁。
- 没有根据或答案不唯一且题面声称唯一，用 uncertain 配 uncertain 并说清缺口。看不到图不能猜。
- 较复杂读图、跨段推断、有争议的内容、重要事实修订、影响多项的变化，或用户要求更严格时，选出相关项升级。不要把每次小改都扩大为全批重做。自动修订最多一次，对改动项复查，仍有疑点交给人。

## 增强复核
由当前 Agent 完成，工具不调用模型。用 review。若 operations 没有 review，说明旧版只能由你在会话中核对，不能存入复核记录。支持时可在 submit、revise 或 record 上用 defer_open=true，最后 open 一次。复核已有草稿如已知版本，先不要读出带答案的 status。新制卡的同一会话已见自己生成的内容，不能声称盲审。

所有 review 操作带当前 session、任务 id、version 和 action。只在用户已允许相应上下文处理材料时使用新上下文，禁止另行上传。以本次具体要求为先。

1. prepare 可用 only 指定条目编号，默认选中项。看 goal、preferences 和 questions，并查自己获准查看的原件。自动接手时 available 指示本版可取原件。用户临时开放的原文才加 include_source=true，随卡图用 image 加 item_id 取得。已用 project.image 读过同一版原图时可直接依据像素核对，无需再请求临时图片授权。若原件版本不同，优先取得当前版本。授权失效时不要自行扩大读取范围。
2. 先独立作答，无法判断则指出缺口。compare 带 method 与 answers，逐项写 id、independent_answer（简答即可）、text_access（full、excerpt 或 none）、image_seen（是否确实看过对应图）。method 默认为 same_session，只有新上下文在看候选前独立作答才用 separate_context。比较返回的 candidates、changes 和 recheck。重看问题实际索取的内容，核算单位与前提。跨段结论回查所有必要句；允许算式和表达合理等价。
3. record 带本轮 comparison 和同一批 reports。每项填 id、decision、category、evidence（具体位置）、reason（简短理由）。可接受用 keep / correct；必要修改用 revise 搭配 fact、condition、unsupported、citation、off_topic、goal 或 burden，并写 suggestion。材料能支持而只漏引时才用 citation。可选润色用 optional / optional 与 suggestion。缺少原件或有多种解释时用 uncertain / uncertain 与 uncovered，不猜。对应图没看或全文未覆盖要如实标记。
4. record 成功会换版。只需建议时到此为止。获准修订时，仅对必要的问题用一次 revise，带 review_fix=true、最新 version 和最小 changes，不重发整卡，不动用户无关手改。再对改动项复核一次，特别查新增条件、错误与记忆负担。任务最多自动修订一批，剩余疑点交人处理。用户随后主动要求的局部修改仍可进行。普通任务目标改变时用 goal，可配空 changes。冲突或断线先查最新版本，不能覆盖他人改动或重复新建。

用 open 携 session 和 id 请求展示。由用户在 Anki 核对后批准，绝不模拟点击、直接写库或换通道代替确认。已打开窗口若显示新版本，提醒用户查看最新预览。临时原件授权会在换版、关闭或断开时失效，二检时若仍有获准原件可直接使用。

```json
{"op":"status","session":"SESSION","id":"example_01"}
```

断线或超时后重新取 capabilities，核对 library 和目标，用原任务 id 查询 status。counts 为历史笔记，cards 为历史卡数，current 描述之后变化。优先用 status 结果中的 search 浏览器查询串定位已写入笔记。不确定项按 reconcile_query 核对，不重新投递。区分本机回读和他端同步。



批次查询 status 可用 only=["id"] 只返回指定条目。compact=true 只要状态、实际计数、提醒和复核决定。简要回执不会返回题答、原图和完整解释。需要判断或修复内容时再查询变动项。

用户要求等待时，在新版客户端用 `{"op":"status","session":"SESSION","id":"BATCH_ID","version":3,"wait_seconds":15}`，替换成本批实际版本。每次限 1–20 秒，自动用简报，遇换版或问题立即返回。仍是 draft 就说待确认，勿常驻轮询。用户之后说已确认时再查一次，按 counts 和 cards 区分新增、更新、跳过与实际卡数。
