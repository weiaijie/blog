# 账户与独立证据的统一发布验收

先按原流程准备增量，并把原字节覆盖到隔离的待发布检出目录。再用同一份 `preparation.json` 验收该候选目录。

```bash
export PYTHONPATH=src:scripts
python scripts/prepare_research_release.py --project "$ETF_CANDIDATE" --verify-prepared "$ETF_DELTA/preparation.json" --spool "$ETF_EXPORT_SPOOL"
```

验收先核对候选中的逐文件哈希。原 18 户按每个正式日的收盘取证和真实定时回执重放，待发布检查点须逐日接续至准备时记录的终点。失败回执和各自的原件清单逐份核对。独立证据恢复一次，按增量所含批次逐份复算五日标签，保留实际定时来源和当时可见的结果。提供 `--spool` 时也核对候选目录是 Ubuntu 已封存批次的原字节前缀。通过后输出 `status=verified` 和逐项回执，供 GitHub 发布时保留。

用 12 月 1–3 日的真实发布增量重跑，通过 **2,318 个文件、3 个交易日的 18 户检查点、18 次失败回执及 4 批夜间证据**，恢复 57 份独立归档。该段正式批次没有已到期的标签。另在隔离副本改动一份已保存的 510300 来源响应，验收失败并指出具体文件，原件哈希仍一致。

另用已公开原件演练独立证据单独发布。第五天收盘缺证仍可保留该批回执，统一验收复算出 1 份缺证标签，收益保持为空。试验批次独立存放。

当前 GitHub 和 Ubuntu 截至 12 月 3 日的证据已对齐。下一次候选发布按 12 月 4 日收盘、标签及 22:20 归档的实际就绪时点准备和验收。

[核验明细](verification.json) · [准备命令](../2026-12-03-combined-release-preparation/README.md) · [标签批次与证据时间](../2026-12-04-label-batch-audit/README.md)
