# 采集窗口与过期缺口

工作台「政策研究」和 Agent 观察覆盖接口共用同一次核验的归档、独立交易日历和采集时钟。没有找到归档时，区分等待当天 19:40 首次定时采集、仍在补采窗口、过下一交易日 08:55 仍无归档、下一交易日待核验。已有不完整归档或归档核验失败时，继续展示原归档状态。

总览新增 `missingCollectionCounts`，逐日详情新增 `missingCollectionWindow`。旧 `counts.missing` 仍为既无归档也无归档问题记录的日期数。新的计数只拆分这一批日期。交易日未核实时，截止时间留空，待核验的窗口单列。

以北京时间 2026 年 11 月 30 日首次定时采集前的真实台账验收。总览为 1 日处于采集窗口、0 日过截止。点击 11 月 30 日可查看 19:40 首次采集与次日 08:55 截止，详情和 Agent 接口逐项一致。桌面 1440 像素、手机 390 像素均已验证。旧有连续性核验、准入和模拟账户口径继续沿用。[浏览器结果](browser-checks.json)

```bash
PYTHONPATH=src:scripts python -m unittest discover -s tests -p test_observation_status.py -v
cd frontend
npm ci
npm test
npm run build
```
