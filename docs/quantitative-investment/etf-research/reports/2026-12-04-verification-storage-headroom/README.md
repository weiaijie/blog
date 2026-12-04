# 夜间验收的临时恢复空间

12 月 4 日 19:12 实测。主盘可用 **8.22 GiB**，第二盘可用 **25.39 GiB**。五个正式 ETF 运行及归档目录合计 **2.16 GiB**。同一主盘的 122 个 ETF 验收目录占约 **9.87 GiB**，已排除与五个正式目录共享的硬链接。12 月 4 日创建的 60 个验收目录在本次检查时共占 **5.62 GiB**。按目录创建日汇总的是当前占用，无法由此反推过去每天的整盘净增长。[逐项字节与核验结果](verification.json) · [此前主盘基线](../2026-12-04-volume-headroom/README.md)

正式目录和验收目录在同一次 `du -x -B1 -s` 中按此顺序扫描。同一 inode 只计一次，也不跨挂载。共用主盘还承载其他目录，整盘余量与 ETF 的目录占用分别取数。

## 第二盘验收实测

把本次发布验收的 `TMPDIR` 指向第二盘上新建的验收目录。实际恢复目录和第二盘设备一致。复核 12 月 4 日 18 户候选的 264 个文件，从截至 12 月 3 日 22:20 的七批公开证据恢复 57 份归档及 1,775 个归档文件。验收正常退出，临时恢复目录由程序清理，留下这一轮的验收 JSON。正式定时任务和归档路径继续按原配置运行。[发布验收流程](../2026-12-04-release-preseal-accounting/README.md)

在已核对设备的验收目录下，给单次命令设置临时目录。

```bash
ETF_VERIFY_TMP="$(mktemp -d "$ETF_SECONDARY_WORK_ROOT/etf-release-verify.XXXXXXXX")"
findmnt -T "$ETF_VERIFY_TMP" -o SOURCE,FSTYPE,TARGET
TMPDIR="$ETF_VERIFY_TMP" PYTHONPATH=src:scripts \
  python scripts/prepare_research_release.py --project "$ETF_CANDIDATE" \
  --verify-prepared "$ETF_DELTA/preparation.json" --spool "$ETF_EXPORT_SPOOL" \
  > "$ETF_VERIFY_TMP/verification.json"
```
