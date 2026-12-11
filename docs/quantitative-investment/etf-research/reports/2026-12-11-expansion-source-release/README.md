# ETF 同期指数与盘后净值发布

12 月 11 日北京时间 18:16，原 Ubuntu 工作台接入沪深300的 2026 年 9 月 30 日十个指数权重。同期指数证据由 1/8 增至 2/8。Agent 按实际核验时点区分旧记录与补证，基金季报净资产口径独立并列。恒生指数和恒生科技仍保留未知。[工作台](http://10.1.1.120:18766/workbench/#/etf-expansion) · [Agent 指数 JSON](http://10.1.1.120:18766/api/v1/research/etf-expansion/index) · [沪深300取证](../2026-12-11-csi-q3-weight-evidence/README.md) · [恒生错期证据](../2026-12-11-etf-hk-index-archives/README.md)

同估值日的盘后净值、申赎清单日期、境内参考汇率和未知项可在 Agent 读回。结果附实际收报时点，境内收盘时能否看到对应净值仍未知。[Agent 跨境证据 JSON](http://10.1.1.120:18766/api/v1/research/etf-expansion/cross-border-close) · [跨境原件与离线复算](../2026-12-11-us-etf-nav-after-close/README.md)

四 ETF 历史版本继续使用已准入至 12 月 10 日的输入。12 月 11 日四 ETF 三源价格、量额和公告检查已完成，下一步读取 12 月 12 日 08:15 的真实跨日停复牌登记。现有 15 个定时器通过状态对账。18 个模拟账户仍为 27 个前瞻交易日，扩容 30 日计数为 0。[实际部署](deployment.json) · [回测输入复核](../2026-12-11-replay-input-check/README.md)

五交易日复盘可以按实际可用时点读回共同窗口汇总和净资产覆盖，归档含对应摘要。隔离 Ubuntu 42 项扩容测试及 2 项四 ETF 输入核验测试通过；沪深300、恒生错期和跨境净值三个复算入口分别从封存原件核验。

正式工作台已用 1440、390 和 320 像素三种宽度复查十行指数与基金对照、历史时点和跨境 Agent 回包。[浏览器核验](index-browser-live.json) · [桌面截图](csi300-index-comparison-desktop.png)
