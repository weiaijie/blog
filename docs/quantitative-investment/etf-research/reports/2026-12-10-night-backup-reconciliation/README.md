# 夜间备份与 GitHub 发布的逐项对账

核验先按指定时点选取已从 GitHub 读回的夜间批次，再用原 systemd 日志确认导出和备份属于同一调用链。恢复时直接使用备份日志报告的快照 ID。在隔离目录展开第二盘备份和 GitHub 证据链，逐项比较恢复原件、回执、台账和归档对象。

以 12 月 9 日夜间第 13 批实测。Ubuntu 日志与已发布日志一致，报告的原快照包含 3,797 个文件。恢复后逐字节对上 **2,804 个台账文件、1,044 个归档文件和 106 份回执**。其中，独立采集记录有 16 次完整和 21 次部分归档，另有 4 个已核验的五日标签。12 月 9 日的部分采集原件可从第二盘恢复。[运行和归档对账](verification.json) · [原导出与备份日志](../2026-12-09-night-publication/README.md)

若第二盘有未收入公开批次的回执，分别按「截止时已就绪却未导出」和「截止后才就绪」列出。前一种情况保留原回执并返回退出码 2。本次两类均为空。指定第 13 批，在其 GitHub 读回前一微秒调用会拒绝使用该批。

13 项恢复、导出与时点测试通过，包含恰好在截止时就绪但未导出、后一微秒就绪、公开回执被改写三种情况。项目完整性复核通过。

```bash
export PYTHONPATH=src:scripts
python scripts/audit_night_backup.py \
  --backup-store "$ETF_INDEPENDENT_RECOVERY_STORE" \
  --export-journal reports/2026-12-09-night-publication/export-journal.jsonl \
  --backup-journal reports/2026-12-09-night-publication/backup-journal.jsonl \
  --as-of 2026-12-09T14:26:16.488898+00:00 \
  --manifest 138ac32bc9d68581020d13ee683d03e140c3708b63060960504f2c134279ff08
```

后续夜间批次使用对应的两段原始调用日志和该批实际 GitHub 读回时点。每段日志仅包含需要核对的那次调用。
