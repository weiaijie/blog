# 独立研究备份和台账恢复的容量预检

使用 12 月 4 日第二盘的正式按需快照复核。恢复要先还原原始证据包，再展开可查询的独立台账。现有整库预检只覆盖第一步。新增 `backup_independent_observations.py restore-preflight` 会按已核验的归档索引计算两步所需空间和 inode。正式恢复使用同一容量检查，只有备份包能放下时会在创建目标目录前报错。

| 恢复范围 | 文件数 | 逻辑字节 | 所需 inode |
| --- | ---: | ---: | ---: |
| 独立备份原始证据包 | 2,334 | 54,130,055 | 3,804 |
| 展开的台账 | 1,938 | 81,364,574 | 2,164 |
| 合计 | 4,272 | 135,494,629 | 5,968 |

本次主盘预检估算约 145.33 MiB，包括按每个目录一个块计算的分配量。实际约 145.34 MiB，其中逻辑字节和 inode 数均与预检一致。目录估算会随文件系统变化。真实恢复包含 62 份证据快照、七个夜间批次，60 条夜间回执逐条一致，并保留 5 条较晚的实时回执。预检本身没有写入目标。[逐项实测](verification.json) · [第二盘原快照](../2026-12-04-backup-night-receipt-coverage/README.md)

```bash
export PYTHONPATH=src:scripts
python scripts/backup_independent_observations.py restore-preflight \
  --store "$ETF_INDEPENDENT_RECOVERY_STORE" --snapshot "$ETF_SNAPSHOT_ID" \
  --destination "$ETF_RESTORE_NEW_DIRECTORY"
```
