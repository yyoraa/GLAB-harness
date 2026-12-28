# GLAB v0.2 实际运行记录（2026-12-19）

使用 `gpt-5.6-sol`、`medium`，通过已有 Codex CLI 登录调用。两地区、小预算流程可运行，不是全球检索质量评测。

## 实测

成功主流程运行 4 分 24 秒：37 次模型调用，22 次 Main 决策，9 条可见搜索查询，读取 2 篇来源，形成 4 条候选记录。Main 22 次、Retrieval 3 次、Extractor 3 次、Checker 6 次、Auditor 2 次、Linker 1 次。调用次数不等于 agent 角色数量。六个运行角色之外，Evolution 单独运行候选建议。

模型报告累计输入与输出 token 为 572,277；包含重复上下文，不能据此推算实际账单。所有记录均未人工确认；运行结束只表示调度流程完成。

| 来源 | 候选结果 | 尚需核实 |
|---|---|---|
| [巴西新闻回顾](https://revistaamazonia.com.br/dois-lagos-amazonicos-chegaram-a-38-c-durante-a-seca-e-ficaram-tomados-por-uma-floracao-toxica-nunca-documentada-na-regiao/) | Tefé、Coari 各一条 2023 年水华；Tefé 一条特定蓝藻未形成水华的观察 | 文章发表于 2026 年，不能充当 2023 年的实时来源；日期解释存在审计分歧，需回溯研究原文 |
| [AFBI 原始报道](https://www.afbini.gov.uk/news/why-has-lough-neagh-been-going-green-sun) | Lough Neagh 水华一条 | 2023-06-28 是发表日；事件仅称近期发生，不能据此填入起止日期 |

巴西第三条只涉及 Dolichospermum、Planktothrix 未形成水华；同湖发生了其他藻类水华，**不能将其作为整个湖泊无水华的负样本**。现有 `non_bloom` 类别偏粗，描述保留了分类群限制。来源未明确国家时字段留空，检索地区不能替代证据。

## 实际发生的反馈闭环

1. 巴西政府来源检索未找到结果。Checker 指出查询过窄，Main 将任务调整为葡语新闻，并扩展水体用词，之后找到了来源。原失败和修订历史均保留。
2. Extractor 将葡语“2023 年的一个快照”误解为采样日期。Checker 指出隐喻问题，Main 派发返工；修订后相应日期角色保留为不确定。
3. Auditor 独立读取原文，仍将上述隐喻视为采样时间，并与提取结果存在年份边界差异。系统保留三条记录待复核，没有用多数意见自动确认。独立审计也可能犯错。
4. Linker 没有提出合并组；没有为了展示流程而强行合并不同事件。

## 失败尝试与限制

成功运行之前保留了两次尝试：第一次 Main 输出非法来源类型，1 次调用后停止；修复枚举说明和有界重试后，第二次运行 18 次调用、约 1 分 50 秒，但巴西无结果且缺少任务修订动作，流程未完成。补齐修订动作后才进行本次成功运行。以上时间不包括开发联调，不将失败试验藏入成功运行统计。

46 项单元与回归测试通过，见 `test-results.txt`。尚未实现 Auditor 独立地区重搜，也没有独立人工标注评估集。Evolution 只提出版本候选，不能自行修改活动版本或宣布有效；不能声称改善召回率、地域偏差或全局覆盖。查询预算由提示及返回列表检查约束，并记录实际工具操作；不是调用内部实时硬停止。

## 复现与审阅

配置：`examples/codex-live.config.json`；目标：`examples/live-pilot.manifest.json`；每个角色的完整提示：`prompt_catalog.json`。运行方法见 README。试验概要见 `results/pilot-summary.json`；Evolution 候选见 `results/evolution-proposal.json`。

本机保留 `runs/live-pilot-dec19*` 的原文、模型最终结构化输出、工具元数据、Main 决策及失败历史。分享包不包含完整转载原文、请求上下文、登录凭证或模型私有推理。

Evolution 已实际调用同一模型一次，建议 Main 预检地区范围、Retrieval 扩展当地水体词汇。候选尚未应用。其“重跑同一试验”建议只能用于回归检查；正式接受仍必须通过独立人工标注开发集，不能用同一试验充当独立验证。来源类型放宽也必须服从 Main 明确任务约束。
