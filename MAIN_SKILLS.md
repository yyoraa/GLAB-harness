# Main的技能库

Main负责判断当前问题、调用技能、分派子任务和查看反馈。技能是可复用的工作流程，不是另一个agent。

```mermaid
flowchart TD
    U[用户目标与固定收集协议] --> M[Main agent]
    M --> K[读取技能库 / 创建新skill / 选择skill]
    K --> M
    M --> R[Retrieval：搜索或查湖泊属性]
    M --> E[Extractor：原文抽取]
    M --> C[Checker：核对字段、来源及归并]
    M --> A[Auditor：独立抽取或独立补漏]
    M --> L[Linker：同事件归并建议]
    R --> F[结果、错误、缺口、原文证据]
    E --> F
    C --> F
    A --> F
    L --> F
    F --> M
    M --> N[必要时新增skill并立即调用]
    N --> K
    M --> H[待人工核验的候选与未解决问题]
```

程序负责工具执行、预算、证据字符串校验、来源快照和不可跳过的检查。Main不能通过一段skill文字获得shell、改代码、提高预算或把候选设成人工确认。

| 初始skill | 适用情况 | 实际工具步骤 |
|---|---|---|
| recover-source-leads | 有用URL被检索检查拒绝或尚未处理 | inspect_lead → fetch → extract → check → audit |
| verify-natural-lake | 自然湖泊属性或同名湖泊身份不清 | find_origin → verify_origin |
| independent-coverage-search | 地区/语言覆盖存在缺口 | coverage_audit → inspect_lead → fetch → extract → check |

Main通过`add_skill`返回结构化定义：name、purpose、trigger、steps、guidance、evidence。程序验证名称、长度、已存在的工具和角色；通过后保存到配置的技能库，并把它加入Main当前可选项。`use_skill`启用其指导，后续相应子agent调用会收到skill名称和具体指导。Main每一步仍依据当前状态决定动作；流程中暂不可用的动作不能越过前置检查。

一个实际生成的例子是`distinguish-exception-years`：面对历史叙述，把发生水华、未发生水华、比较年份和含混年份分开，不把1984/2014这样的例外年份转成正例。定义见`skill_library/distinguish-exception-years/`；它由真实模型在试运行中创建，不是手写的固定测试响应。

技能可以跨轮复用，但当前不自动做新旧版本的因果效果评估。记录调用后出现了多少候选、错误和核对问题，不能据此直接声称“性能提升”。有效性仍需要独立标注和同预算对照；模型自评不等于人工确认。

一个活动skill的指导与本轮adapt_strategy同时存在时，都只能作为固定协议之下的建议。Main可以切换skill；当前每次只激活一个skill，不能声称实现了任意多个技能的自动组合。技能不执行任意脚本，也不自动改写原来的agent系统提示。
