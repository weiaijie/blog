# 前瞻证据发布核对 Git 原字节

统一发布检查可以核对准备回执里的每个文件及其 Git 对象。提交前加 `--git-index`，检查实际暂存的普通文件。推送并获取远端分支后，改用 `--git-commit FETCH_HEAD`，在读取前固定该提交 ID。两种方式都会先核对候选目录与 Git 中对应的字节，再运行账户接续、失败回执、夜间链和标签复算。路径缺失或字节不符会指出对应文件。

```bash
export PYTHONPATH=src:scripts
python scripts/prepare_research_release.py --project "$ETF_CANDIDATE" --verify-prepared "$ETF_PREPARATION" --spool "$ETF_EXPORT_SPOOL" --git-index
```

Ubuntu 隔离演练使用此前记录的 **283 个真实文件**。重放 11 月 30 日至 12 月 3 日四个交易日的 18 户、7 份失败回执和 4 批夜间证据，暂存区验收和隔离提交验收结果一致。单独把一份失败回执的 Git 暂存对象换成 CRLF 版本，候选文件字节保持正确，验收拒绝通过。11 项相关测试通过。[验收回执](verification.json)

12 月 4 日午间实跑当前发布准备，账户与夜间证据已对齐至 12 月 3 日，可提交增量为零。今晚仍按真实的第五日收盘、标签回执和夜间批次时间核验。[统一发布验收](../2026-12-04-combined-release-acceptance/README.md) · [五日权益核验](../2026-12-04-label-release-accounting/README.md)
