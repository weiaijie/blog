# 跨年五日标签的日历一致性核验

北京时间 12 月 4 日 06:24，沪深交易所两个官方查询均返回 HTTP 200，均未找到 2027 年年度休市公告。原始响应、时间和哈希已封存。生产的行情工作副本和独立研究工作副本在 06:26 读取到同一份 2018–2026 年日历，2027 年仍待双源原文及正式登记。[原始请求](../../data/snapshots/20261203T222406Z-exchange-calendar-discovery-2027/requests.json) · [发现结果](../../data/snapshots/20261203T222406Z-exchange-calendar-discovery-2027/result.json) · [两份工作副本核验](verification.json)

五日标签服务从行情工作副本计算交易窗口，从独立研究工作副本封存证据。如果跨年日历只部署到其中一处，计算窗口可能无法从封存原件复现。标签服务开始处理前比对两处按时点读取的日历指纹，写归档前按标签原始截止再次比对。成功匹配时，归档同时保存登记文件和年度原件哈希。版本分歧会在运行错误中明确记录。

隔离演练覆盖登记前一微秒、只更新任一工作副本、两处同步后封存三个阶段。只更新一处时无法建立归档或标签就绪时点。两处同步后，12 月 31 日起的示例窗口可以按登记版本封存，逐文件哈希匹配。演练使用测试日历，缺失行情保留为缺证，测试日期不进入研究台账。Ubuntu Python 3.12 的 32 项日历、标签及公开复算测试通过。[回归用例](../../tests/test_exchange_calendar.py)

按现有正式日历，12 月 28 至 31 日起的四个窗口及 12 月月报封存时间继续等待 2027 年日历。11 月 30 日起的首个窗口在 2026 年内，仍按 12 月 4 日真实收盘和晚间标签回执核对。[跨年影响](../2026-11-30-calendar-cross-year-gates/README.md) · [首次标签验收](../2026-12-04-label-release-accounting/README.md)

```bash
export PYTHONPATH=src:scripts:tests
python scripts/discover_exchange_calendar.py --verify data/snapshots/20261203T222406Z-exchange-calendar-discovery-2027
python -m unittest test_exchange_calendar test_exchange_calendar_discovery test_observation_labels test_observation_label_status test_observation_label_readiness test_observation_repository
```
