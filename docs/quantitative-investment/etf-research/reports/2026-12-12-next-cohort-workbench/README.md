# 第二批 ETF 候选工作台运行验收

北京时间 2026 年 12 月 12 日 17:48:24，原 Ubuntu 工作台完成上线验收。打开「ETF 扩容与持仓穿透」，点击「看次批候选续接」，可对照恒生科技、30 年国债、黄金和纳指 ETF 的同窗结果。七个新增满期窗口均有候选和基准两条路径。纳指缺口后的两年窗口仍未成熟。[打开工作台](http://10.1.1.120:18766/workbench/#/etf-expansion) · [研究口径及原件](../2026-12-12-next-cohort-dec11/README.md)

| 北京时间 | 验收 |
| --- | --- |
| 16:54:10 | 公告核对完毕，确定本批研究输入截止时点。 |
| 17:02:04 | 隔离 Ubuntu 独立复算研究结果并逐字节匹配。 |
| 17:38:38 | GitHub 读回 52 份研究原件和清单后取得可用时间，Agent 按这个时点展示数据。 |
| 17:41:19 | 最终发布提交的 90 个运行文件已从公共 GitHub 再取回，Ubuntu 在隔离目录验证 16 个 Agent 请求。 |
| 17:45:00–17:47:20 | 原定时器封存上线前的工作台，并完成主盘、镜像及指定证据恢复。 |
| 17:47:53–17:48:24 | 原网址切换并复验；17 个原有入口及 15 个定时器逐项一致，36 个前端路由取得对应字节。 |
| 17:48:32 | 再次读取真实归档库存，90 个运行文件均被列入，文件字节与 GitHub 相同。 |
| 17:48:51 | 使用原网址，在 1440、390 和 320 像素三种宽度实际点击并复核回放、开盘临停和准入状态。 |

研究原件和后端版本为 [b488dd65](https://github.com/weiaijie/blog/commit/b488dd654cdcc0be8ac09ab5da9773ebf0d9b24b)，运行版为 [3c80583d](https://github.com/weiaijie/blog/commit/3c80583d572a15a9a35953f710d61209b4a9b96a)。上线后的库存新增 72 个路径，共 29,427 个。17:45 快照仅有本版的 17 个同路径同字节成员；其余成员需以后续定时归档回执确认。[公共文件逐件读回](deployment-github-readback.json) · [隔离预演](deployment-preflight.json) · [服务切换与回归](deployment.json) · [归档库存读回](inventory-postflight.json) · [17:45 封存与镜像恢复](../2026-12-12-1745-archive/README.md)

## 查看实际界面与测试

桌面截图打开黄金两年期回放，手机截图打开纳指和标普 ETF 的临停对照。截图取自原内网工作台。隔离 Ubuntu 的扩容专项通过 135 项，前端单元测试通过 25 项。[桌面截图](browser-live-1440.jpg) · [手机截图](browser-live-390.jpg) · [浏览器逐项回执](browser-live.json) · [测试范围、早期失败与复验命令](REGRESSION.md)

## 用 Agent 查同一组结果

- [查询四组结果和开盘临停分析](http://10.1.1.120:18766/api/v1/research/etf-expansion/next-pairs)。开盘临停条件试算可查看两组的份额、收盘权益、价格、滑点与佣金。
- [查询纳指最近满一年的同窗回放](http://10.1.1.120:18766/api/v1/research/etf-expansion/next-pair-window?case=nasdaq_100&years=1)。同一入口支持 `hang_seng_tech`、`long_government`、`gold` 和 `nasdaq_100`。期限取 `1` 或 `2`。
- 研究日期 `asOf` 和含时区的观察时点 `observedAt` 都参与准入。在公开时点前一微秒，汇总和窗口只返回当时的可用状态。[含原请求和预期结果的验收表](agent-contract.json)

## 只读复验

从项目目录运行。默认检查当前检出的 90 份运行文件。选择 `--github` 可在之后的版本按运行提交重新取公共原件。提供原网址时，还可逐项重查 16 个固定时点的 Agent 应答正文。

```sh
python reports/2026-12-12-next-cohort-workbench/verify_release.py --github --base-url http://10.1.1.120:18766
```

17:50 在两个手机宽度用真实触摸滑到表格右侧，均能看全两笔条件权益差额；同时核对首批候选的最新窗和最差期。[手机费用列实拍](browser-live-390-fees.jpg) · [首批与触摸复验](browser-regression.json)
