# 收盘后数据何时齐备，怎样影响盘前模型准入

截至北京时间 2026 年 12 月 4 日 08:55，取首 5 个应采交易日和紧随其后的 5 次盘前决定。对照当日 22:20 可用的证据与实际决定读取证据的时点。用同一套冻结输入规则复算晚间情景，并逐次重建已封存的真实决定。[逐日核验数据](verification.json)

| 行情日 | 19:40 采集时点 | 两只 ETF 份额净值和沪市两融首次核验 | 使用数据的决定日 |
| --- | --- | --- | --- |
| 11 月 27 日 | 已归档，定时器时点缺证明 | 11 月 28 日 08:25，周六 | 11 月 30 日 |
| 11 月 30 日 | 定时器时点已核验 | 12 月 1 日 08:25 | 12 月 1 日 |
| 12 月 1 日 | 定时器时点已核验 | 12 月 2 日 08:25 | 12 月 2 日 |
| 12 月 2 日 | 定时器时点已核验 | 12 月 3 日 08:25 | 12 月 3 日 |
| 12 月 3 日 | 定时器时点已核验 | 12 月 4 日 08:25 | 12 月 4 日 |

政策候选抓取和沪市成交额有 4 日在当晚取得已核验的定时器证明。11 月 27 日当晚原件仍保留，首份带可核对定时器时点的归档出现在周六。表内首次核验以 systemd 时点、归档可用时间和已有来源校验为准。分钟以下时点和归档哈希见逐日数据。

| 模型输入 | 只用行情日 22:20 前的证据 | 实际盘前决定 |
| --- | ---: | ---: |
| 基准量价 | 5 / 5 | 5 / 5 |
| ETF 份额净值 | 0 / 5 | 5 / 5 |
| 沪市两融 | 0 / 5 | 5 / 5 |
| 政策事件 | 0 / 5 | 0 / 5 |
| 综合 | 0 / 5 | 0 / 5 |

三项晚间缺失的输入分别是沪深 300 ETF 份额变化强度、国债 ETF 份额变化强度、融资买入占比。次晨证据赶上了 5 次实际盘前决定。政策输入仍缺完整五个决定区间的核验，政策模型和综合模型均未准入。此表衡量输入资格，收益评估还要等待前瞻窗口和五日标签。

## 复核方法

公开的 7 个正式批次与 12 月 4 日的两份盘前证据合并后，恢复了 60 个归档。复算报告与 Ubuntu 当期台账逐字段一致。以下命令在项目目录运行，全部在新目录恢复。22:20 是统一的晚间比较时点，实际决定用各自回执记录的读取时点。

```bash
export PYTHONPATH=src:scripts
work=$(mktemp -d)
python scripts/audit_observation_repository.py --restore-to "$work/public"
python scripts/pack_observation_evidence.py merge --pack "$work/public/pack" \
  --pack reports/2026-12-04-scheduled-preopen-recapture/pack \
  --pack reports/2026-12-04-scheduled-decision/pack --output "$work/combined"
python scripts/pack_observation_evidence.py restore-ledger --pack "$work/combined" --destination "$work/ledger"
python scripts/observation_source_timing.py --observation-root "$work/ledger" \
  --archive-store "$work/combined/archive" --as-of 2026-12-04T08:55:00+08:00
```
