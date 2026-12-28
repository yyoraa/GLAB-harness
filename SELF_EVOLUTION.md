# GLAB 可验证的自进化闭环

## 跨运行错误本（独立补丁）

在运行配置中设置 `"error_ledger": "../error_ledger.jsonl"`（相对配置文件目录）。没有这一项的旧运行仍按原方式执行。Main 每次启动时读取该 JSONL，只选择与当前任务的地区、湖名、来源类型或关键词匹配、且状态为 `confirmed_by_human` 的条目；最多 5 条、约 2200 字符。选中条目和哈希保存在该次运行的 `error_ledger_context.json`。Main 若据此生成临时 `adapt_strategy`，须在 `error_ids` 中引用所用条目；指导仍仅对本次运行有效。

每次运行的 Checker、Auditor、Main／程序发现的异常，自动整理到该次运行目录的 `error_candidates.json`。这些只是疑似错误，不会自动进入可信记忆。研究者可将其导入统一错误本，再核对原文并确认：

```bash
python -m glab error-import-run --run runs/previous --ledger error_ledger.jsonl
python -m glab error-confirm --ledger error_ledger.jsonl --error-id auto_1234567890abcdef \
  --reviewer "研究者姓名" --note "已对照原文" \
  --correction "人工确认的正确结论" --source-evidence "原文 URL、页码/段落与必要摘录"
```

也可用 `python -m glab error-add --ledger error_ledger.jsonl --entry entry.json` 手工添加候选。每条记录须有 `error_id`、`run_id`、`role`、`error_type`、`bad_output`、`gold_correction`、`source_evidence`、`status`、`candidate_fix`、`evaluation`、`promoted_version` 和 `scope`。`scope` 包含 `regions/lakes/source_types/terms` 四个字符串列表，至少一个非空。自动生成的候选以 `UNVERIFIED:` 标记待补内容；若未提供人工纠正和原文依据，确认命令会拒绝。确认操作另写 `error_ledger.jsonl.reviews.jsonl` 审阅记录。模型不能自确认。人仍需实际核对所填来源；程序只校验字段和状态，不可替代人工判断。

误报用 `python -m glab error-reject --ledger error_ledger.jsonl --error-id E001 --reviewer "研究者姓名" --note "驳回依据"` 记录为 `rejected_by_human`；它也不会进入 Main 的长期记忆。

Evolution 提案会读取该运行的 `error_ledger_context.json` 快照。旧／新版四次对照共享相同的错误本路径；评测开始保存快照，期间内容若变化就中止，晋升时再次核对哈希。这样“候选 prompt 的效果”不会被同时变化的长期记忆混淆。人工确认的新错误可进入后续运行，但已晋升版本的效果仍须按新样本持续监测。独立人工金标准、真实模型对照和正式研究者晋升目前尚未完成。

这套闭环从已有运行的错误、审计和人工反馈生成候选 prompt 改动，随后在固定来源和独立人工标注上成对重跑。系统只给出“可供人工审阅的晋升候选”；正式启用版本需要研究者执行晋升命令。原文证据、预算、人工审核门槛和评分代码均不由 Evolution 修改。

## 流程

`运行与人工纠错 → glab propose → 候选角色指导 → 开发集旧/新对照 → 隔离测试集旧/新对照 → 自动指标门 → 人工审阅与晋升 → 活动版本 → 必要时回退`

1. `propose` 仍最多提出两条针对角色的改动，并保存 `proposed_not_evaluated`。空提案不会进入评测。
2. `evolve-cycle` 对配置追加候选指导，不覆盖固定系统规则。开发集、隔离测试集各运行旧版和新版，共四次；每一对使用相同输入、模型及预算上限。人工标签只供评分器读取，不进入模型调用。
3. 评分包括“来源 + 湖名 + 国家 + 最早发生日期”的精确匹配 F1，以及已通过 Checker 的同事件归并对 F1。开发集抽取 F1 必须严格提高，隔离测试集抽取和归并 F1 不得下降；所有运行必须完成且是真实模型运行。fixture replay 只能验证软件流程，绝不通过晋升门。
4. 通过门后，研究者检查错误案例、原文证据、实际成本与来源覆盖，再执行 `evolve-promote`。活动配置与前一版本均存成快照。`evolve-rollback` 恢复前一版本。

这些指标只覆盖固定来源中的事件记录与归并。检索、Literature Scout、Main 的改动目前不能自动晋升，因为固定来源标签无法衡量全球检索召回；须另建有标注的检索覆盖基准。Linker 改动须在开发集和隔离测试集都包含至少一对同事件正例。精确匹配也不能替代人工核对复杂日期、湖泊身份和证据语义。

## 人工金标准格式

开发集与隔离测试集使用**不同来源**；`source_ids` 必须列出清单中全部来源，包括人工确认没有目标事件的来源。每一条正例给稳定的 `event_id`；同一次事件的不同报道共享此 ID。

```json
{
  "created_by": "human",
  "independent": true,
  "source_ids": ["S01", "S02"],
  "annotations": [
    {"source_id": "S01", "lake": "Example Lake", "country": "Exampleland", "date": "2025-06", "event_id": "E001"},
    {"source_id": "S02", "lake": "Example Lake", "country": "Exampleland", "date": "2025-06", "event_id": "E001"}
  ]
}
```

`date` 必须按原文证据表示发生时间；无可证实发生日期时用空字符串。不要把报道、采样或预警日期当作发生日期。金标准需由人工独立制作和复核；JSON 中的声明本身不能证明标注质量。

## 命令

```bash
python -m glab evolve-cycle \
  --run runs/previous --config examples/live.config.json \
  --dev-manifest evaluation/dev.manifest.json --dev-gold evaluation/dev.gold.json \
  --holdout-manifest evaluation/holdout.manifest.json --holdout-gold evaluation/holdout.gold.json \
  --out evolution/cycle-001

# 也可单独运行 glab propose，再用 glab evolve-evaluate 评测其 proposal.json。
# 仅当 evaluation.json 显示 eligible_for_human_review，且研究者审阅通过后：
python -m glab evolve-promote --evaluation evolution/cycle-001/evaluation \
  --registry evolution/registry --reviewer "姓名" --note "审阅依据"

# 后续运行使用 evolution/registry/active.json 指向的 config_path。
python -m glab evolve-rollback --registry evolution/registry \
  --reviewer "姓名" --note "回退原因"
```

运行以真实模型评测会产生四次调用成本，且当前代码包没有可用于正式晋升的独立人工金标准。因此本次交付验证的是闭环实现和安全门，**未声称出现了真实效果增益，也未晋升任何候选**。
