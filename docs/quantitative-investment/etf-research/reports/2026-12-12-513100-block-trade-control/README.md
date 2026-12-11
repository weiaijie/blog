# 513100 目标日大宗交易披露核对

上交所 2025 年 4 月 7 日的股票基金大宗交易披露共 **26 笔**，页码和总数核对完整，且没有 513100。该代码的同日定向查询也返回 0 笔。同类 ETF 正对照 513500 的定向结果与全表一致，当日公开一笔，成交价 1.71 元、成交量 1,600 万份、成交额 2,736 万元。三份实际请求于北京时间 2026 年 12 月 12 日 00:10:30 发起，均获 HTTP 200。 [上交所大宗交易披露](https://www.sse.com.cn/disclosure/diclosure/block/deal/dzjyxx/) · [实际收报回执](capture/requests.json) · [复算结果](verification.json)

本渠道仅证明公开大宗交易表的查询结果。513100 当日全日竞价的精确成交额仍未知，官方日线整数金额与量价推算的 0.40 元差额继续阻断该日准入。仍需取得该证券目标日的官方高精度日线文件或完整逐笔成交。 [此前的逐笔与金额核对](../2026-12-11-513100-official-turnover-proof/README.md) · [目标日分钟接口核对](../2026-12-11-513100-official-minute-readback/README.md)

在 ETF 项目根目录运行 `python -B reports/2026-12-12-513100-block-trade-control/reproduce.py`。输出与 [verification.json](verification.json) 逐字节一致。 [原件清单](capture/manifest.json)
