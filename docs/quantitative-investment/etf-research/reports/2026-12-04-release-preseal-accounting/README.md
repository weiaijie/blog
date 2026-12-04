# 夜间发布验收与首窗封存前对账

统一发布验收可附上封存前按原始行情独立复算的结果。验收先恢复候选的独立证据链，按该链的实际截止复跑正式标签，再读封存的协议和计算模块哈希。`presealComparison` 随验收返回，记录预期文件 SHA256、正式标签的归档 SHA256、证据版次差异及逐情景数值差异。若截止时还没有正式标签，匹配数保持为 0。

用 Ubuntu 的两份实际候选重跑。12 月 3 日候选新增 1 批封存证据。12 月 4 日账户候选包含 264 个文件，账户截至 12 月 4 日，两份候选的独立证据均截至北京时间 12 月 3 日 22:20:00.673760。两次发布验收均与单独的公开链命令返回相同结果。12 月 4 日 17:10:15.545438 才就绪的第五个收盘在该独立批次截止之外，两次均返回 `preseal_evidence_after_cutoff`。 [验证记录](verification.json) · [先前独立对账](../2026-12-04-first-label-preseal/README.md)

12 月 4 日的正式验收可把以下选项用于同一个候选目录。缺证、修改的输入版本或实际数值差异均保留在验收输出中。

```bash
export PYTHONPATH=src:scripts
python scripts/prepare_research_release.py --project "$ETF_CANDIDATE" \
  --verify-prepared "$ETF_DELTA/preparation.json" --spool "$ETF_EXPORT_SPOOL" \
  --label-journal "$ETF_LABEL_JOURNAL" \
  --preseal-expectation reports/2026-12-04-first-label-preseal/verification.json
```
