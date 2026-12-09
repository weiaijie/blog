# 原 18 户 GitHub 读回登记

日更账户的正式操作通过验收并推送后，可用 `forward_public_readback.py record` 核对该提交确实位于 GitHub `redesign-pc`，再逐文件校验原始 Git 字节。每份回执绑定账户检查点、正式操作回执、原始行情和冻结协议，单独存放于 [读回目录](../forward-account-publication/readbacks/)。操作回执和账户文件继续按原规则封存。

| 检查点估值日 | 本次 GitHub 读回时间（北京时间） | 逐文件核对数 |
| --- | --- | ---: |
| 12 月 9 日 | 12 月 10 日 00:26:02.168744 | 42 |
| 12 月 8 日 | 12 月 10 日 00:26:28.276681 | 42 |
| 11 月 24 日 | 12 月 10 日 00:26:31.332241 | 42 |

查询先按实际登记时点筛选，再取已核验的最新估值日。12 月 9 日回执登记前一微秒没有标准回执可用，登记当刻显示 12 月 9 日。后来补登记的两份旧检查点保留各自读回时刻，查询仍显示 12 月 9 日。同一操作重复登记返回原回执。以上时点记录此轮逐文件读回成功的时间。[逐时点与归档恢复](verification.json)

从隔离归档恢复三份实际回执及其绑定文件，共 127 个文件，哈希一致。指定未获 GitHub 分支验证的提交时登记失败，回执目录无新增。自动采集和本机封存沿原排程执行。GitHub 的发布与读回登记在现有已授权发布步骤后执行。[日更发布接续](../../docs/DAILY_PIPELINE.md)

```bash
export PYTHONPATH=src:scripts
python scripts/forward_public_readback.py record \
  --operation reports/operations/20261209T091000Z-80e3068f \
  --commit e2b0744c8e4f2dc242efe5ff372f28f0e433a2fe
python scripts/forward_public_readback.py status \
  --as-of 2026-12-10T00:26:02.168744+08:00
python reports/2026-12-10-forward-readback-registration/reproduce.py
```
