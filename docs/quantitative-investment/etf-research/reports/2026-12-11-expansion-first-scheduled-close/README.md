# 12 月 11 日首个扩容定时收盘回执

Ubuntu 的扩容定时器北京时间 17:30:00 触发，收盘证据于 17:30:03.209044 封存。实际服务退出码为 0。共取得 72 个原始响应，包含 24 个同源补采请求和 29 个 HTTP 503 响应。独立副本复算了同一份回执，原件及外层清单共 79 个文件逐项校验一致。

| 核验项目 | 合格基金 |
| --- | ---: |
| 三源未复权价格 | 7 / 12 |
| 上交所与新浪成交量及交易所成交额 | 12 / 12 |
| 官方公告目录 | 12 / 12 |
| 同时满足这三项 | 7 / 12 |

本批 511010、512100、513180、511160 和 518880 的搜狐请求全为 503，量额证据与目录仍有各自的实收记录。17:10 原 18 户的正式回执已取得 511010 的合格三源，17:30 扩容回执继续照原件记录当前五个搜狐请求的失败。[原 18 户正式回执](../2026-12-11-forward-after-close/README.md)

12 个目录与隔离取证核对一致，共 4 份公告。标普500 和纳指100 ETF 的 12 月 11 日开盘临停已由官方正文确认，未发现额外公告变化。12 月 14 日的交易状态由后续公告与登记核验。[公告原件和目录差异复算](../2026-12-11-expansion-close-official-notices/README.md)

桌面及手机可从工作台展开逐基金收盘证据，Agent 返回同一份回执。登记计划为北京时间 12 月 12 日 08:15。当前扩容计数为 0 / 30，正式每日研究准入须继续核查。[工作台](http://10.1.1.120:18766/workbench/#/etf-expansion) · [运行及行情明细](runtime-verification.json) · [可恢复封存文件](preparation.json)

## 复算

```bash
PYTHONPATH=src:scripts python scripts/verify_etf_expansion_close.py \
  --bundle data/snapshots/etf-expansion-2026-12-11-close-20261211T093000Z-7a1d7603 \
  --require-scheduled
PYTHONPATH=src:scripts python scripts/prepare_etf_expansion_receipts.py \
  --day 2026-12-11 --output /tmp/etf-expansion-first-close-rebuilt
```

跨日登记归档产生后，可用 `--phase register` 单独复算登记，或用 `--require-pair` 打包同一日的两份定时回执。配置信息及独立日历校验值随封存报告保留。本轮完整后端 770 项测试通过，浏览器使用原网址的实际回执验收。

[桌面实测截图](live-close-1440.png) · [手机实测截图](live-close-390.png) · [浏览器与 Agent 验收](browser-live.json)
