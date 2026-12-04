# 统一发布验收核对标签服务日志

在待发布副本执行统一验收时，可附上 Ubuntu 同日标签服务的 JSON 日志。每个新增夜间批次均按自己的证据截止，对上服务调用 ID、归档哈希、状态和实际就绪时间。输出 `labelBatches[].labelRunAudit` 记录同一归档的两端匹配、仅见于日志或批次的记录，以及到期缺证的原因。缺少过程日志时，归档和样本继续按原规则核验。

用 12 月 3 日已封存的候选及 Ubuntu 原始服务日志复核。统一验收与单独批次核验结果一致。当晚标签任务正常返回，0 个到期窗口，4 个窗口尚未完成持有。12 月 4 日首个到期窗口接续核对正式回执。[逐项验收](verification.json)

```bash
export PYTHONPATH=src:scripts
python scripts/prepare_research_release.py --project "$ETF_CANDIDATE" \
  --verify-prepared "$ETF_DELTA/preparation.json" --spool "$ETF_EXPORT_SPOOL" \
  --label-journal "$ETF_LABEL_JOURNAL"
```

日志用 `journalctl --user -u etf-research-label.service -o json` 取回，保留目标日期 20:15 至夜间导出截止的过程记录。导出候选发布前仍须核对归档缺口和实际服务结果。
