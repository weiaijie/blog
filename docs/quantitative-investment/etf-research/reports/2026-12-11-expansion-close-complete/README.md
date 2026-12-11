# 12 月 11 日扩容三源价格补齐

北京时间 18:25，独立 Ubuntu 向搜狐重取恒生科技 ETF 513180 的未复权行情。查询起日 2026-11-30、终日 2026-12-11 的窗口返回目标交易日。与 17:30 定时回执中的上交所和新浪逐值一致。

| 开盘（元） | 最高（元） | 最低（元） | 收盘（元） |
| ---: | ---: | ---: | ---: |
| 0.434 | 0.444 | 0.430 | 0.442 |

同批另一条日线请求返回 HTTP 503。三个网页入口保留诊断原件，三源比较直接读取已经核验标的、日期和价格的日线原始响应。[原始请求和响应](../../data/snapshots/20261211T102506Z-sohu-513180-source-diagnostic/) · [本次全部对账](complete.json)

按实际时点复核，17:30 定时回执三源合格 7/12，17:47 汇总补至 11/12，18:26:34 复算补至 **12/12**。两个 Agent 历史时点的底层定时回执一致。交易日验收继续等待次晨停复牌登记。价格补齐属于行情证据，实际运行配对和回测发布各自验收。[定时原件](../2026-12-11-expansion-first-scheduled-close/README.md) · [早批补证](../2026-12-11-expansion-close-sohu-followup/README.md)

```bash
PYTHONPATH=scripts:src python reports/2026-12-11-expansion-close-complete/verify.py \
  --output /tmp/etf-20261211-close-reproduced.json
```

隔离 Ubuntu 从两轮实收原件重新计算，输出字节一致。
