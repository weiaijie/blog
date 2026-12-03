# 沪市市场广度取证试点

12 月 3 日闭市截面中，主板 A 股与科创板共有 2,314 只有成交且可比的股票，其中上涨 1,533 只、下跌 707 只、平盘 74 只。上涨占比为 **66.25%**。交易所行情时间为北京时间 12 月 3 日 16:29:03，完整回执在 12 月 4 日 04:28:24 完成核验。Pandas 从全量报价独立计数，与逐只复算一致。[逐源回执与恢复验收](verification.json)

| 范围 | 上涨 | 下跌 | 平盘 | 分母 |
| --- | ---: | ---: | ---: | ---: |
| 主板 A 股 | 1,139 | 490 | 69 | 1,698 |
| 科创板股票 | 394 | 217 | 5 | 616 |
| 合计 | 1,533 | 707 | 74 | 2,314 |

## 分母与例外

上交所当天股票统计为 2,361 只证券。行情分板块去重后为主板 A 股 1,700 只、科创板 620 只、主板 B 股 41 只，数量一致。分母剔除 41 只 B 股、九号公司一只存托凭证和 5 只全日停牌股票。5 只停牌股票的报价状态及零成交数量都与停复牌记录对上。按上市日期和前收口径检查，当天没有因首日挂牌或缺有效前收而剔除的股票。[行情报表](https://www.sse.com.cn/market/price/report/) · [股票统计](https://www.sse.com.cn/market/stockdata/statistic/) · [九号公司存托凭证公告](https://www.sse.com.cn/disclosure/announcement/listing/c/c_20201027_5242851.shtml)

初次核对时，科创板当时的股票名录为 619 行，比闭市行情少一行。逐只匹配发现九号公司在两边都有记录，缺行是 *ST 卓然。它仍在 12 月 3 日闭市行情和全日停牌记录里，终止上市名录的摘牌日期为 12 月 4 日。按当日身份补回并纳入停牌剔除，才通过分母对账。[终止上市公告](https://www.sse.com.cn/disclosure/announcement/listing/stock/c/c_20261127_10839297.shtml) · [股票和终止上市名录](https://www.sse.com.cn/assortment/stock/list/share/) · [停复牌信息](https://www.sse.com.cn/disclosure/dealinstruc/suspension/)

另用上交所逐只日线复查六只证券。四只当日成交证券的收盘、成交量和此前收盘全部一致，两只停牌股票的日线仍带收盘值但成交量为零，若把它们当作平盘会抬高分母。对截面接口主动请求 12 月 2 日，服务器仍返回 12 月 3 日，旧日期须有当时封存的截面证据。[逐只核对与历史日期探测](verification.json)

## 复算与边界

本次为单个交易日的数据取证。后续用于模型时，须另行登记输入口径和连续覆盖要求。公开仓库存放统计、工具、来源与原件校验值。全市场原报文、首轮失败和补齐结果共 205 个文件，已按上交所的数据传播条款留存于研究主机，两盘封存，并从第二盘完整恢复复算。[上交所交易规则第 5.1.3 条](https://www.sse.com.cn/lawandrules/sselawsrules2025/stocks/exchange/c/c_20260424_10816482.shtml)

在具有本研究归档访问权限的 Ubuntu 检出本提交，安装锁定依赖。将归档目录设置到变量后，按快照 ID 恢复到新目录，再复算合格样本并读取首轮阻断回执。

```bash
export PYTHONPATH=src:scripts
pilot="$(mktemp -d)"
python scripts/archive_evidence.py restore --store "$ETF_EVIDENCE_ARCHIVE" \
  --snapshot 8fafbc9288de01d2f565e870196c3cc90ba18c4a3d5fe0023d8bbf109fbb3c52 \
  --destination "$pilot/evidence"
python scripts/audit_sse_market_breadth.py --replay "$pilot/evidence/reconciled-capture"
python scripts/audit_sse_market_breadth.py --replay "$pilot/evidence/initial-capture"
```
