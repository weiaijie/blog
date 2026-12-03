# 整库归档跨盘镜像与恢复

12 月 3 日北京时间 17:45 的正式整库快照已复制到同一台 Ubuntu 的另一块文件系统。镜像保留原归档 ID 和压缩清单，沿用内容哈希复用已有对象，新对象逐个核验通过后才封存清单。首次复制 11,446 个独立内容对象，约 617 MiB。第二次核验相同快照，新增对象和写入内容均为 0。中途停止的复制可从已写好的完整对象继续。

镜像用自己的归档文件预检并恢复，逐文件核对 **21,101 个文件**。原 18 户活动检查点与生产一致，截至 12 月 3 日。另在同一恢复盘从七批 GitHub 独立证据恢复 **57 份归档和 1,775 个台账文件**，复算了 11 月 30 日盘前 10 项输入及两份开盘取证。

两类恢复副本在同一台主机的第二块文件系统。独立研究的公开证据继续在 GitHub 按实际核验时间发布。此次镜像与演练期间，核对了生产账户指针、整库归档回执和归档、独立导出的定时安排。

## 使用

在 Ubuntu 的项目检出目录中，给定已封存快照 ID 与单独的恢复存储目录。

```bash
python scripts/archive_evidence.py mirror \
  --store "$ETF_PRIMARY_ARCHIVE" --snapshot "$ETF_SNAPSHOT_ID" \
  --destination "$ETF_RECOVERY_ARCHIVE"

python scripts/archive_evidence.py verify \
  --store "$ETF_RECOVERY_ARCHIVE" --snapshot "$ETF_SNAPSHOT_ID"

python scripts/archive_evidence.py restore-preflight \
  --store "$ETF_RECOVERY_ARCHIVE" --snapshot "$ETF_SNAPSHOT_ID" \
  --destination "$ETF_NEW_RESTORE_DIR"
```

镜像命令按给定 ID 单独运行。空间不足或恢复盘已有对象校验失败时，当前镜像不写入新清单。恢复前另选新目录执行预检，预检通过后可用同一组参数运行 `restore`。

[核验明细](verification.json) · [原有容量与恢复记录](../2026-12-03-storage-and-restore-preflight/README.md)
