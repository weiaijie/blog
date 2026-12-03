# 整库历史快照跨盘镜像与容量预检

在原有 12 月 3 日的镜像之外，把 12 月 1 日和 2 日 17:45 的正式整库快照补到同一台 Ubuntu 的第二块文件系统。三天各自保留原快照 ID 和压缩清单。两个历史节点各新增 1 个 617 字节的内容对象，其余对象从已有镜像复用。三份 18 户检查点与仓库相应日期的原件逐字节一致。

镜像新增 `mirror-preflight`，只读核验可复用的内容对象，并估算增量字节、所需 inode 和实际余量。实际镜像在归档锁内重新检查，字节或 inode 不足时停止复制。恢复命令在创建新目录前自动执行容量预检。隔离回归覆盖字节用尽、inode 用尽、半途中断和重复镜像。

在第二块盘，用 12 月 2 日的镜像完成一次整库隔离恢复，对照源清单逐个核验 **20,410 个文件**，并读回当天的 18 户检查点。生产账户和定时归档未切换。第二块盘与生产盘共用主机，独立研究公开批次继续在 GitHub 保存。[校验明细](verification.json) · [第二盘原验收](../2026-12-04-cross-volume-recovery/README.md)

```bash
python scripts/archive_evidence.py mirror-preflight \
  --store "$ETF_PRIMARY_ARCHIVE" --snapshot "$ETF_SNAPSHOT_ID" \
  --destination "$ETF_RECOVERY_ARCHIVE"
```
