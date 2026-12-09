# 12 月 9 日盘前与开盘证据复验

从 Ubuntu 的正式归档复算 12 月 9 日盘前输入和两次开盘取证，并在独立环境从 GitHub 的公开证据链复查同一天的可见性。以下时间均为北京时间。精确时点和归档哈希见[核验记录](verification.json)。

| 时间 | 核验结果 |
| --- | --- |
| 12 月 8 日 19:40:03.802988 | 12 月 8 日首次采集仅部分合格。按原时点读回仍选中该版本。 |
| 12 月 9 日 08:25:04.915770 | 次晨补采通过核验，12 月 8 日成为第 8 个合格采集日。补采版从此时起可见。 |
| 08:52:15.311051 | 用原证据截止 08:52:00.861704 重算 11 项输入，逐字段一致。量价基线与政策、ETF、两融及组合的输入均齐备。政策特征为已核零事件。 |
| 08:53:00.837663 | 正式预测服务回执为 `training_accumulation`，仍在积累训练样本。 |
| 09:26:00.946438 | 第一份开盘归档通过。 |
| 09:28:00.931393 | 第二份开盘归档通过。 |
| 15:45:00 | 两份开盘报价等待与当日准入日线交叉核对。 |

从各自归档前一微秒与实际归档时点读回，盘前状态由 `pending_archive` 变为 `eligible_inputs`，合格开盘回执依次由 0 变为 1、由 1 变为 2。两份上交所快照均显示 510300 开盘 4.0710 元、前收 4.0880 元，511010 开盘与前收均为 141.7110 元。两融买入占比使用已核实的同范围数据，融资余额对账差 15 元继续保留。

## 公开证据复算

从 `redesign-pc` 的原字节副本 `4a77472902b515c8913513035489ce0f2f170959` 创建独立 Ubuntu Python 3.12.16 环境。两份锁文件离线安装 19 个包，依赖检查与 639 项 Python 测试全部通过。项目完整性核验覆盖 506 份来源清单、8,294 个来源文件、23,233 项历史清单条目。12 月 8 日的 18 户冻结检查点通过。

公开链恢复了 12 个批次、94 份归档和 2,536 个归档文件。公开截止为 12 月 8 日 22:20:00.656876，因此 12 月 9 日查询返回 `after_publication_cutoff`。同一公开水位的结题复算返回 `observation_in_progress`，结题目录尚未生成。四组样本外成对预测均为 0，后续继续以夜间批次的实际封存为准。

```bash
python -m pip install -r requirements-lock.txt -r requirements-evidence.txt
python scripts/verify_project.py
PYTHONPATH=src:scripts python scripts/audit_observation_repository.py --decision-day 2026-12-09
PYTHONPATH=src:scripts python scripts/build_observation_closeout.py \
  --publication-manifest 97eb644e8ce2c6b6d6e847f3fbb5505b718d72e8a2d2192d6e4f1de2705055b6 \
  --output "$ETF_CLOSEOUT_NEW_DIRECTORY"
```

已封存的盘前输入和开盘原件分别使用 `seal_observation_decision.py --reproduce` 与 `observe_opening_quotes.py --verify` 复验。夜间公开后，可用[公开证据逐日复验](../2026-11-30-public-session-audit/README.md)恢复同一日期的实际回执。
