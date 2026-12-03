# 同一数据日期的来源版本核验

公开证据复算可按估值日、字段、证券对照历次原件。覆盖两只 ETF 的清算份额和单位净值、沪市同范围成交额，以及已通过整批核验的融资余额、买入额和偿还额。各条版本保留采集目标日、收报和归档时间、原始响应及归档 SHA256。数值相同但响应字节变化时单独标记。数值变化保留两版和各自时点，后续复算仍按对应盘前证据截止查询。缺字段继续使用现有逐日覆盖及失败回执核对。[版本审计入口](../../scripts/observation_source_versions.py) · [上交所 ETF 规模](https://www.sse.com.cn/market/funddata/volumn/etfvolumn/) · [上交所融资融券汇总](https://www.sse.com.cn/market/othersdata/margin/sum/)

从 GitHub 恢复截至 12 月 3 日 22:20 的七个批次。25 次已核验采集给出 48 个按日期拆分的序列和 226 条数值记录，其中 23 条响应字节变化而数值相同。已比较的记录中没有数值变动。12 月 2 日 510300 净值 4.1529 元在两次响应中一致，返回的原件字节不同。两只 ETF 的 12 月 2 日清算份额在次日重新取得时保持一致。[实际版本与哈希](verification.json)

按 12 月 3 日北京时间 08:25:04.823721 回放。归档前一微秒已有 510300 的 12 月 2 日管理人净值。该时点起才在恢复的证据中见到该日两只 ETF 的清算份额、511010 单位净值和对应沪市融资买入额。当天实际盘前封存中的两只 ETF 份额净值输入仍分别复算一致。另以合成数值变动验证，后出的版本在旧截止时不可见。[盘前封存和时点凭证](verification.json) · [份额净值复算口径](../2026-12-04-fund-flow-audit/README.md)

```bash
export PYTHONPATH=src:scripts:tests
python -m unittest test_observation_source_versions test_observation_repository test_observation_status test_observation_inputs test_collect_sse_research_day test_research_day_coverage
python scripts/audit_observation_repository.py --source-versions --as-of 2026-12-03T22:20:00.673760+08:00
```
