# 2027 年交易日历巡检与晚间预扫描

截至北京时间 **2026 年 12 月 11 日 21:35:00.997032**，上海证券交易所休市公告列表与深圳证券交易所官方标题检索都返回 HTTP 200，均未检出 2027 年年度休市安排。当前核验覆盖仍截至 **2026 年 12 月 31 日**。[上交所休市公告](https://www.sse.com.cn/disclosure/dealinstruc/closed/list/) · [深交所通知公告](https://www.szse.cn/disclosure/notice/general/index.html) · [定时收报结果](scheduled-2135/records/result.json)

| 取证 | 北京时间 | 结果及凭据 |
| --- | --- | --- |
| Ubuntu 例行巡检 | 08:05:01.324052 | 实际服务退出成功。两所均未检出，已从独立归档复核回执绑定。 [结果](scheduled-0805-result.json) · [归档回执](scheduled-0805-receipt.json) |
| 下午单独预扫描 | 17:41:00.296072 | 两所均未检出。 [先前收报](../2026-12-11-expansion-register-v2/calendar-2027/result.json) |
| 晚间单独预扫描 | 19:35:23.319464 | 两所均未检出。保留请求、原始响应、传输配置与 SHA256 清单。 [请求](records/requests.json) · [清单](records/manifest.json) |
| Ubuntu 例行巡检 | 21:35:00.997032 | 原定时器自动触发，服务于 21:35:01 正常结束。两所均未检出，原始响应与 19:35 预扫描字节一致。已按本轮请求时间核验独立归档。 [新请求](scheduled-2135/records/requests.json) · [清单](scheduled-2135/records/manifest.json) · [归档回执](scheduled-2135/receipt.json) |

晚间上交所原件实收于 19:35:23.086439，SHA256 `36d8dd35dcf1379c504473a14666868e9452caaa165971ff04d96af4b69d74ac`。深交所原件实收于 19:35:23.300023，SHA256 `f5abb12ea220c4226853409dc38b6ee9f335d8a77ae2e168095273e562b0d457`。两份原件均与下午预扫描的响应字节一致。晚间清单 SHA256 为 `ea1a0131d63ca8cee2e1eb4fb1221db319e803348d21e0585084fdb7c76f8fbb`。 [上交所原件](records/sse.body) · [深交所原件](records/szse.body)

如 12 月 11 日的收盘和跨日登记形成首对定时回执，按当前核验日历从该日到年底可排 **15 个交易日**。前三期最后一个交易日分别为 12 月 17 日、24 日和 31 日，对应下一天的 08:15 登记。后 15 个交易日等待正式日历，实际起算和定时配对以各批回执为准。两所年度证据经原件校验并正式登记后才扩展日历覆盖。登记未就绪时，进入未覆盖年份的采集将因缺少独立交易日历而停止。 [运行口径](../../docs/ETF_EXPANSION_RESEARCH.md)

在项目目录运行下方命令可复算晚间预扫描。

    PYTHONPATH=src:scripts python -B scripts/discover_exchange_calendar.py --verify reports/2026-12-11-calendar-precheck-evening/records

定时运行另用本次封存原件复算。

    PYTHONPATH=src:scripts python -B scripts/discover_exchange_calendar.py --verify reports/2026-12-11-calendar-precheck-evening/scheduled-2135/records
