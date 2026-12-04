# 五交易日窗口与季度边界核验

从 GitHub 已公开的独立台账复算现有研究日历，并与正式评估归档的三个样本外区间逐段核对。每段只纳入五个持有日都落在区间内的起点。日历齐全时逐日列出因越过边界被排除的起点；跨年日历缺证时保留待核定日。[逐日证据与等式](verification.json)

| 区间 | 已有证据 |
| --- | --- |
| 初始训练，2026-11-28 至 2027-02-28 前 | 官方日历覆盖至 2026-12-31，共 24 个已知交易日。20 个起点可在已知日期内凑齐五日。12 月 28–31 日的四个起点仍等 2027 年日历。 |
| 样本外一，2027-02-28 至 2027-05-28 前 | 2027 年交易日历待登记，可配对上限留空。 |
| 样本外二，2027-05-28 至 2027-08-28 前 | 同一缺口。 |
| 样本外三，2027-08-28 至 2027-11-28 前 | 同一缺口。 |

用已核验的 2026 年日历作为边界算法对照，三个完整示例区间分别有 60、64、60 个交易日，各排除最后四个起点，余下 56、60、56 个区间内窗口。本次研究的实际样本仍须有原时点预测和正式五日标签。

上交所 2023 年年度通知曾使用「全年休市安排」，并在元旦段列出上年周末。新旧两种格式用同一条核对链。沪深两份 2023 原文复算得到相同的六段休市安排和 242 个交易日，逐日与既有日历一致。若公告涉及上一年度工作日，仍需核验前一年的变更依据。15:23 再查 2027 年，沪深两所检索均为 HTTP 200，当前查询范围内均未发现年度通知。[2023 双源原件](../../data/snapshots/20261204T072313Z-calendar-annual-format-2023/requests.json) · [2027 查询回执](../../data/snapshots/20261204T072314Z-calendar-title-discovery-2027/result.json)

公告识别和解析已同步到 Ubuntu 两份运行副本。两端读回日历哈希一致，固定时点的 Agent 日历结果一致。24 项相关测试通过，8 个相关定时器、账户检查点和正式标签实现核验一致。

```bash
export PYTHONPATH=src:scripts
python scripts/capture_exchange_calendar.py --verify data/snapshots/20261204T072313Z-calendar-annual-format-2023
python scripts/discover_exchange_calendar.py --verify data/snapshots/20261204T072314Z-calendar-title-discovery-2027
python scripts/audit_observation_repository.py --calendar-window-audit --as-of 2026-12-03T22:20:00.673760+08:00
```
