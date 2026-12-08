# 12 月 8 日正式夜间备份的第二盘恢复

Ubuntu 于北京时间 12 月 8 日 **22:20:37** 完成定时备份。快照 `bc781e208c7b35dd6f5a7f96c10da093d63be9a487c10362c2fcd4757ce23207` 绑定当晚导出调用，夜间证据截止 **22:20:00.656876**，备份截止 **22:20:07.923632**。从第二盘恢复到隔离目录后，用发布端的同一套核验重新读取。[实际恢复和对账回执](verification.json)

| 核验项目 | 结果 |
| --- | ---: |
| 快照文件 | 3,524 |
| 夜间增量批次 | 12 |
| 夜间原始回执 | 97 |
| 备份中额外的实时回执 | 0 |
| 与 GitHub 恢复结果逐字节相同的台账文件 | 2,637 |
| 与 GitHub 恢复结果逐字节相同的归档文件 | 975 |

恢复预检覆盖原样展开的备份及台账，估计需约 212 MiB 空间（含目录块）及 8,737 个 inode。恢复流程未启动服务。[公开批次目录](../research-observation-publication/catalog.json)

35 次独立采集中，15 次来源齐全、20 次部分缺证。8 个应观察交易日有 7 个合格，12 月 8 日仍为部分缺证。复算核对 12 月 8 日盘前决策的 11 项特征和两次开盘取证，三个到期标签均与各自原封存回执一致。12 月 8 日 **20:45:00.927510** 的例行评估在恢复后通过复算，四组比较的样本外成对预测仍均为 0。

## 复现

在本报告所在的 Git 提交运行以下命令，以固定 12 批公开目录。第二盘快照恢复需能读取原备份库。公开分支本身可独立核验并复算相同的封存评估。

```bash
export PYTHONPATH=src:scripts
snapshot=bc781e208c7b35dd6f5a7f96c10da093d63be9a487c10362c2fcd4757ce23207
python scripts/backup_independent_observations.py restore-preflight \
  --store "$ETF_INDEPENDENT_RECOVERY_STORE" --snapshot "$snapshot" \
  --destination "$ETF_RESTORE_NEW_DIRECTORY"
python scripts/backup_independent_observations.py restore \
  --store "$ETF_INDEPENDENT_RECOVERY_STORE" --snapshot "$snapshot" \
  --destination "$ETF_RESTORE_NEW_DIRECTORY"
python scripts/audit_observation_repository.py \
  --live-spool "$ETF_RESTORE_NEW_DIRECTORY/exports" \
  --evaluation-archive 9ee2d0b78568994e64c449bdabc09f1a164d9787e5a56f4f04981d50d553815c \
  --as-of 2026-12-08T22:20:00.656876+08:00
```

复算评估时可以省略 `--live-spool`，直接从公开目录恢复证据。
