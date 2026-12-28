# GLAB multi-agent harness v0.6.2

湖泊水华事件重构原型，Python 3.10+。本版把原来的规则主控升级为 **LLM Main**，加入独立 **Retrieval agent**，并让同一个 **Checker角色**按任务类型检查检索、抽取和归并。保留原始材料、候选版本、调用记录和人工审核出口。

八种职责：Literature Scout（启动文献摸底）、Main、Retrieval、Extractor、Linker、Checker、Auditor，以及独立的Evolution候选提案。Evolution目前只生成待验证方案，**没有自动评测、晋升或“已证明改进”功能**。人类标注与最终确认不能由模型代替。

## v0.6 来源并行与Main状态压缩

`examples/global-fast.config.json` 在现有自主收集配置上开启 `source_workflows: true`、`compact_main: true`、`max_parallel_sources: 6`。每个检索任务最多返回6个来源，以便形成并行批次；总来源与调用预算保持不变。旧配置默认保持逐步派发和完整状态；模型仍为gpt-5.6-sol medium。

Main可用 `process_sources` 一次选定配置允许的已有来源（默认3个，上限6个）。不同来源并行处理，各自按抓取→提取→检查→必需审计顺序执行；失败或分歧立即停止该来源的工作流，由Main决定返工或交人工。Main等待本批来源返回后再作决策，不会在工作流运行期间更改技能。检索、湖泊属性调查和分歧处理仍由Main单独安排。每个来源最多一个在途角色调用，共用原有调用/预算限制。

Main默认读取摘要，需要时通过 `inspect_state` 获取指定来源或其他允许状态的完整内容。Extractor、Checker、Auditor收到的原文不截断。完整状态保存至 `main_state_full.json`，工作流记录保存至 `workflows.json`，实际子步骤写入trace，避免把程序执行步骤算作Main决策。

v0.6.1另加 `parallel_reworks: true`：Main可用 `rework_sources` 明确批准最多6个需要修复的来源各返工一次，再并行复查和必需审计。只有仍有返工额度的来源可选；再次分歧仍返回Main，不会由工作流自行反复重试。

这不是增加角色种类；是让已有角色处理不同来源时并行运行。长PDF分块、湖泊属性证据跨批次复用仍未实现。预算按调用前保守预留控制，超时不会中断另一条已经开始的调用。并行上限是每次运行配置的来源数（最高6个），不是全服务器并发限制。

v0.6.2把可配置来源并发上限从3扩至6；`global-fast.config.json`启用6份处理/返工并行，原总来源8份、调用160次、token 4,000,000的预算保持不变。增大的是同一预算下的并发，而不是自动扩大整个批次。6份快照实测只检验并发稳定性，不与此前不同材料规模的3份批次直接计算加速比。

## 运行方式

本地已有Codex登录时，不需要把密钥复制到这个项目。所有角色均在独立临时目录、独立会话运行；禁用shell、其他子agent、连接器和插件；Literature Scout、Retrieval（包括湖泊属性检索）及Auditor的独立补漏模式打开网页搜索。

```bash
python -m unittest discover -s tests -v
python -m glab run --manifest examples/live-pilot.manifest.json --config examples/codex-live.config.json --out runs/my-live-pilot
```

配置明确使用 `gpt-5.6-sol`，`reasoning_effort: medium`。模型名与推理强度分开设置，不能把 `gpt5.6sol-medium` 直接当作API模型ID。也支持原有OpenAI兼容Chat Completions接口，见 `examples/live.config.json`；但集成式自主网页检索目前依赖Codex CLI提供的网页工具，普通API模式不能声称已经执行搜索。

官方接口说明：[GPT-5.6 Sol](https://developers.openai.com/api/docs/models/gpt-5.6-sol)、[Codex模型与搜索配置](https://developers.openai.com/codex/config-basic)。

输入manifest含总目标 `objective`、允许尝试的地区 `regions` 和可选已有来源 `sources`。示例仅覆盖巴西、英国2023年，**不是全球收集方案**。Main自己生成各地区的小任务，确定语言、单一来源类型、检索目标和查询预算。

## 实际交互

1. Main读取目标与覆盖状态，创建小任务，选择下一步动作；它不是只写一份随后被忽略的计划。
2. Retrieval根据小任务实际搜索，返回来源与缺口。Checker检查检索任务是否满足。
3. 没有找到资料时，Main可在限次范围内修改任务，换来源类型/查询策略；旧查询与失败记录保留在 `coverage.json`。
4. 来源通过后，Main安排抓取、Extractor抽取、Checker核验；错误由Main选择返工或交人工。
5. 有多条可用水华事件记录时，Main安排Linker归并建议，再让Checker复核；不会为了凑流程强行合并不同事件。
6. Main安排Auditor从原文独立重做抽取，比较结果；高风险、空结果和选定样本必须抽审后才能结束。
7. 人工审核通过后才可导出已验证事件；模型完成流程仍只产生候选。

Auditor既能独立读原文，也能在Main调用coverage_audit时独立重新搜索。独立搜索仅接收collection_scope和地区，不接收主检索结果、候选记录或失败上下文。当前检索复核主要检查查询/候选来源适配，事件真实性仍需原文抽取与后续检查。跨批次全球覆盖策略、完整自然湖泊实体库和独立人工金标准尚未实现。

程序只允许Main选择当前状态下的合法动作，不能跳过Checker、必需抽审或人工门槛。任务格式不合法时向Main返回错误，限次纠正；没有悄悄回到规则主控或自动改用别的模型。Main的小任务依然有范围限制，子agent在范围内自主执行。

## 查看输出

- `review.html` / `candidates.csv`：候选和审核材料。
- `main_decisions.json` / `main_rejections.json`：Main选择的动作及被程序拒绝的动作。
- `coverage.json`：地区任务、任务修订历史、查询、来源和缺口。
- `sources/` / `sources.json`：原文快照与哈希；原始材料可能受来源版权或访问条件限制。
- `calls/`：各角色的请求和公开结构化结果；Codex transport文件保存请求模型、推理强度和网页工具动作。**不保存模型私有推理。**
- `trace.jsonl` / `run.json`：耗时、usage、调用数、错误与完成状态。
- `audit.json`、`groups.json`、`errors.json`：抽审、分组、失败。
- `reviews.json` / `group_reviews.json`、`verified_records.json` / `verified_events.json`：人工审核与结果。

每次运行使用新目录，拒绝覆盖历史。`complete=true`只说明这次有界流程完成且没有未解决的执行错误，不代表地区已找全或事实得到人工验证。未命中来源仍是明确记录的检索缺口。已解决的检索失败保留在历史，并标记由哪次修订解决。

## 预算与限制

配置限制Main步数、模型调用数、来源数、任务数、返工数、查询预算和超时。普通模型调用预算在调用前检查；实际usage与保守预留分别记录。Codex内部基础提示词、网页工具与推理也产生token，不能把自写prompt长度当作计费量。没有服务账单，因此不报告虚构费用。

网页查询预算目前通过给Retrieval的任务限制与返回查询列表校验实现，工具动作另外保存供核对；这**不是对单次Codex内部搜索的实时硬中断器**。每次角色调用有进程超时，整轮时间预算在下一次调用前检查。

支持本地UTF-8文本、HTML与公开URL；PDF在安装pdftotext时自动转文本并保存原始字节；扫描件无法提取文字时保留为线索。过长材料报错而不静默截断。本工具供可信本地研究使用，没有多人登录或生产级服务部署。尚不支持中断后的自动恢复、网页直接编辑字段、卫星影像下载或标注。

## 人工审核

打开HTML检查来源及候选指纹，再由真实审核人执行：

```bash
python -m glab review --run runs/my-live-pilot --id W001-001 --action approve --reviewer '实际审核人姓名' --note '具体核对依据' --fingerprint '候选完整指纹'
```

也可 `reject` 或 `needs_evidence`。姓名是本地记录字段，不是身份认证。硬校验失败或非 `bloom_event` 不能进入事件库。同一事件分组须先确认所有来源，再使用 `--group --id G001` 和分组指纹提交决定。未裁决分组不重复计为多个事件；撤回成员确认会撤回相应合并事件。

## Evolution：提案，不自动接受

可验证的跨批次候选评测、人工晋升与回退流程见 [SELF_EVOLUTION.md](SELF_EVOLUTION.md)。该流程需要独立人工金标准；没有标注时不会把候选升级为有效改进。

```bash
python -m glab propose --run runs/my-live-pilot --config examples/codex-live.config.json --out runs/my-proposal
```

Evolution读取错误、缺口、抽审与已有人工反馈，最多提出两项prompt或调度改动。输出强制标记 `proposed_not_evaluated`，不修改活动prompt。正式接受还需要固定开发验证集、独立人工标注、新旧版本同预算比较及回退标准；最终测试集不得参与选择。

## 对照与离线测试

`--mode direct`：抽取；`fixed`：抽取＋归并建议；`rule_based`：v0.1规则调度的完整检查流程；`multi_agent`：LLM Main动态派发。模式之间的差异不自动构成科学结论，仍需公平对照与独立标注。

旧离线fixture是手工编写的测试响应，只适用于规则模式：

```bash
python -m glab run --manifest examples/pilot.manifest.json --config examples/replay.config.json --mode rule_based --out runs/replay-demo
```

单元测试还覆盖LLM Main合法动作、缺口反馈修订、检查门槛和格式纠错。离线测试不能替代真实模型调用或效果评测。

## 实际试运行

[v0.6.2六来源容量测试](SIX_SOURCE_RESULTS.md)：6份原文4分35秒，峰值6调用并行，无模型传输错误；1项乱码审计错误仍保留。未做同6份的3并发对照，不宣称速度再次翻倍。

[加速对照](THROUGHPUT_RESULTS.md)：同3份原文耗时8分59秒→5分05秒→3分43秒，Main调用24→10→8；三组都保留乱码审计错误，输出质量尚未证明等价。

见 [PILOT_RESULTS.md](PILOT_RESULTS.md)：指定模型的两地区真实检索、动态任务修订和日期返工记录，以及尚未解决的审计分歧。

## 启动文献摸底（v0.3）

Literature Scout 在 Main 第一次派任务前检索综述、全球清单和公开数据。它输出可复用材料、获取状态、局限与检索建议，保存为 `literature.json`，交给 Main 的后续决策上下文。综述不会自动转成事件记录，湖泊名单和卫星产品也不会自动成为人工标签。

```bash
# 仅运行文献摸底（本次实测使用的命令）
python -m glab scout --manifest examples/literature.manifest.json --config examples/codex-literature.config.json --out runs/my-literature
# 启动摸底后，再进入原有 Main 流程
python -m glab run --manifest examples/live-pilot.manifest.json --config examples/codex-literature.config.json --out runs/my-bootstrap-pilot
```

新配置启用 `literature_bootstrap`，旧配置仍可复现无摸底的旧流程。默认摸底预算4条查询、最多6篇，计入整轮调用预算；该角色失败时流程显式停止，不静默跳过。完整串联的交接逻辑有离线测试；本次新增真实试验仅运行了摸底阶段，没有重新跑一遍事件收集。

整体为 **7个运行角色（含启动摸底）+1个Evolution角色**。每个都有独立提示和调用上下文。Evolution现在也可以提出摸底提示的候选修改，仍不得自行生效。

## 对照收集协议与扩展批次

本轮对照本地Overleaf提交11d00e6中的 `paper.tex` 与 `sources/collection-prompt.txt`，快照/哈希在 `results/protocol-dec19`。远端登录失败，在线最新版本未核实。范围是自然湖泊、所有藻类、无预设年份；水库/河流/人工水体排除。一次调用的预算不等于全球条目上限。

新增自然湖泊证据、湖区、藻类、原文指标及单位字段。`glab.collection_export.collect` 将自然属性未知者保留为线索，监测汇总和排除项另表，未接纳检索来源也不丢弃。提供 `scripts/package_collection.py`（需要openpyxl）生成保留旧工作表的累计Excel，不自动归并不同批次事件。

`scripts/audit_coverage.py` 是Auditor的独立地区重搜模式：不读取主检索结果，另用六条查询找线索；再用正常Main流水线读取原文。不是新增加一个角色，且检索自报天然属性不能作为正文证据。它保留为独立命令入口；v0.4起同类能力已成为Main可选动作，单次运行内可直接检索、选择线索并回收检查。早期手工转交批次不冒充Main自主完成。

全球首次扩展暴露了检索检查过严问题：部分有用来源因任务覆盖不全或天然属性证据不全被拒绝。本次保留这些来源在待核线索表；后续提示改为允许部分覆盖进入原文检查，并要求多种来源类型。该提示改动发生在首轮启动后，不冒称已由这次首轮验证。全文过长和访问失败继续单独保留，不能解释为没有事件。


## Main自主修复与技能库（v0.5）

```bash
python -m glab run --manifest examples/main-skills.manifest.json --config examples/main-skills.config.json --out runs/new-skills-pilot
```

此示例启用`autonomous_remediation`，Main可调用独立覆盖搜索、回收此前被拒线索、查找并核对湖泊天然属性、调整本轮策略。新发现的线索必须重新走原文抓取、抽取和核对流程。原文审计出现分歧时，Main可选择限次返工或交人工。天然属性补证保存在独立registry，只绑定已核对的事件来源，不改写原始事件字段。

Main有三个初始skill：线索回收、天然属性补证、独立补漏。它可以用`add_skill`创建新流程，随后用`use_skill`启用；之后仍由Main选择每一步，不自动跳过任何检查。新skill包含适用条件、已有工具步骤、各角色的指导和创建依据，不包含可执行代码或新增权限。具体见[MAIN_SKILLS.md](MAIN_SKILLS.md)。

`skill_library`由运行配置指定；示例为当前工作目录下的`skill_library/`。Main新建的skill保存为`skill.json`及可读的`SKILL.md`。下一轮自动读入，但由Main决定是否使用。新skill的状态为`candidate_unvalidated`：可以调用，不表示效果已经验证。每轮`skills.json`、`skill_outcomes.json`和决策日志记录创建、调用及后续结果；新增skill不能覆盖现有技能或改写历史记录。

`adapt_strategy`为本轮短期调整；`add_skill`为可复用流程积累。两者都不能修改预算、工具权限、原文证据规则或人工确认字段。跨版本Evolution仍只提出待验证方案。

示例配置的一次有限检索不是“全球收齐”。扩展批次可用`examples/global-autonomous.config.json`配合global-first-batch.manifest.json；必须保留所有失败与未处理线索，并与历史批次核对。

### 来源预算耗尽后的调度修复（Dec19）
`max_sources` 是累计接纳来源的尝试上限，抓取失败仍占用名额，不自动扩充预算。名额耗尽后，未执行的检索任务标为 `budget_blocked` 并保留；Main 不再获得新建或执行检索的动作，已有来源继续抽取、检查、审计和归并。未覆盖地区记录在错误中，允许结束本批，但不宣称完成全球覆盖。Main 状态分别显示已接纳尝试数、成功读取数和剩余名额。检索结果接纳时再次检查上限，超额线索保留在检索报告中。89项本地测试通过；没有新实跑速度结论。

### 下载恢复（v0.6.3 / Dec20）

下载参数由运行配置控制，事件来源、规则流水线和天然属性补证共用：

- `max_source_bytes`：默认仍为 4,000,000；允许显式设置到 50,000,000。
- `fetch_retries`：默认 0；最多 2 次额外 HTTP 尝试，只重试超时、连接中断、暂时 DNS 错误和 HTTP 408/500/502/503/504。
- `fetch_timeout`：默认每次 30 秒，最大 60 秒。它是底层网络操作超时，不是整个下载的墙钟截止时间。
- 403/404/429、TLS 验证失败、永久 DNS 错误、包含 Retry-After 的失败响应、大小超限不自动重试。失败以可解释类别报告，不复制响应正文。
- 每次远程抓取在 `fetches/<source_id>.json` 保存尝试记录；成功后的来源元数据包括下载字节数、尝试数和完整原文摘要。HTTP 重试不添加来源名额，不改模型调用预算；失败来源仍计入来源尝试上限。

`examples/fetch-recovery.config.json` 是单独的恢复配置（20 MB、一次额外重试）。原配置与既有运行保持不变。更大 PDF 下载不等于长文已解决：`max_source_chars` 和模型预算仍然生效，超限不截断、不进入抽取，也不能当作没有事件。分页/分块及覆盖审计仍待实现；扫描型 PDF 仍无 OCR。

99 项本地测试通过，包括暂时失败恢复、重试上限、非重试类别、完整保存超 4 MB PDF、配置传递和原有证据/人工确认门槛。一次真实下载复测读取了上一批失败 M005 的 15,808,425 字节 PDF，转出 462,746 字符，超过当前 90,000 字符上限；结果仅为下载恢复，未抽取、未人工确认，没有运行新模型收集批次。复测元数据见 `results/fetch-dec20/live_check.json`。

### v0.6.4：Main 分段长文读取（仍需跨段核对）

`examples/long-document.config.json` 显式启用每来源最多8段、每段90000字符、重叠1000字符。默认 `max_source_chunks=1` 保持旧上限行为；最大允许32段，超过配置段数会拒绝整个来源，不截断。仅 Main 控制器支持；rule-based/direct 和独立 origin 文献仍保留原有限制。

抽取、Checker、独立 Auditor 逐段调用，均计入既有调用/token/时间预算，不增加来源名额。保存 `document_coverage/<source_id>.json`：原文哈希、零起始字符范围 `[start,end)`、按换页符计的一起始文本页码（不是印刷页码）、各阶段实际完成的段号。每段引用必须来自该段；完全相同的记录去重，其他记录不推断为同一事件。候选 `evidence_chunks` 可追溯到抽取窗口。重做仅传该段此前记录；审计不接收候选。

全部窗口处理完不等于跨段上下文已核对。分段记录固定保留 `needs_review`，导出为 leads（明确排除项仍在 excluded），不自动归并或做跨段湖泊身份补证；`document_context` 缺口使 run.complete 保持 false。预算或某段失败会保留实际完成窗口，不发布该次部分抽取为完整结果。覆盖文件中的 complete 仅指该角色是否完成全部窗口，不代表语义完整性。

验证：106项本地测试；覆盖空窗口、窗口外引用、中途调用预算耗尽、重做、审计分歧、逐段来源名额及未核验导出。对之前46万余字符 PDF 的原文快照进行了无损分段复测，见 `results/long-document-dec21/partition-check.json`。没有进行新的真实模型抽取或新增累计 Excel 记录；跨段语义核对和真实模型效果评估仍未完成。

### v0.6.5：Main 跨段候选证据核对

此节替代 v0.6.4 的“跨段核对尚未实现”限制。Main 新增 `review_context:<source_id>` 动作，必须在逐段检查和独立盲审均通过后选择；长文现在必做独立审计，不再仅抽样。每条现有候选与所有原文窗口逐一比较，记录支持、无关、冲突或不确定，再把各段原文引用汇总交给 Checker 检查所有候选字段的关联。引用必须出自当前窗口，保存全文字符起止位置；汇总不能覆盖已有冲突、不确定或完全缺乏支持的结果。引用的字符位置只是文本定位，不是对 PDF 表格结构的验证。

只有该来源全部候选通过才解除跨段缺口，候选仍为 `human_verified=false`；自然湖泊属性等原有导出条件继续生效。存在冲突或歧义交回 Main 重做或升级人工处理。重做会使旧核对失效。中途预算耗尽、格式或引用错误均保留已处理范围，整个来源继续待核对。空候选仅表示当前抽取与独立审计一致地没有候选，不证明来源无相关事件。

`max_context_review_chars` 默认90000，允许1000–90000，限制汇总输入的 JSON 字符数；超限保留待人工检查，不截断。每段最多8条引用、共8000字符。对 N 段、R 条候选，最多增加 R×(N+1) 次 Checker 调用，共用原有调用/时间/token预算，不自动增加预算。该版本采用逐候选全段扫描，成本可能较高；尚不支持跨次运行续传。

范围：核对已抽取候选的跨段上下文，不自动把跨段碎片拼接成新记录、不证明抽取穷尽、也不启用分段来源的自动事件归并。`run.complete` 仍只是本次配置工作流完成且没有未解决运行缺口，不代表全球覆盖、科学正确性或人工核验。

验证：114项本地测试通过，涵盖冲突不能被汇总放行、引用越界、实际调用预算中断、重做失效、盲审前置和汇总超限。本次未运行真实模型，未更新累计 Excel；真实长文的语义准确率、漏检率和调用成本仍待实测。
