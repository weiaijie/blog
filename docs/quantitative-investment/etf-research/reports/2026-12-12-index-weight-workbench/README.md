# 按当时可见资料查 ETF 与指数权重

在扩围工作台点 **查指数权重与重叠**。选“仅看当时已知”可还原所选日期的可用证据。选“按现在已核资料回看”可对照后来取得的原件。两种模式都显示查询所用北京时间，点 **Agent 同期证据 JSON** 可复现当前画面。这是候选版的 Ubuntu 隔离验收，生产原址仍按[已排定的发布顺序](../2026-12-12-next-worst-workbench/README.md)切换。

[桌面实拍](browser-1440.jpg) · [手机实拍](browser-390.jpg) · [13 个 HTTP 场景和三宽浏览器回执](isolated-browser-receipt.json)

| 在页面查什么 | 实例 |
| --- | --- |
| 两个港股指数买到多少相同股票 | 12 月 11 日共有 21 只相同证券。两个指数各配整个组合的 25% 时，这些证券合计贡献 29.145%，其中腾讯为 4.045%。这里计算指数配比，同日 ETF 实际持仓待基金披露。[收盘原件及三个日期](../2026-12-12-hk-index-daily-weights/README.md) |
| 同一批股票的权重为何有不同数字 | 9 月 30 日，纳指 100 的十只证券合计占指数 46.86%。同一批证券占 513100 基金净值 42.31452547%，占基金直接持有的股票市值 46.86827594%。三只基金各可展开 10 行。[按基金核对](../2026-12-12-etf-index-weight-gaps/README.md) |
| AMD 的指数权重与基金持仓能否分别确认 | 两份报表的标普 500 基准列均为 1.51%。季末的发行人排序、513500 实际持有 AMD 的完整权重仍未知。[来源及适用边界](../2026-12-12-spx-amd-index-weight/README.md) |

### 用同一参数复核

接口路径为 `/api/v1/research/etf-expansion/index-weight-evidence`。HTTP 客户端应对查询参数使用 URL 编码。以下两次查询选择同一个权重日，使用不同的资料可见时点。

| 查询参数 | 预期结果 |
| --- | --- |
| `asOf=2026-12-07` | 用北京时间当日日终查询，返回 `not_yet_available` 和空的 `studies`。 |
| `asOf=2026-12-07&observedAt=2026-12-12T13:17:56.162902Z` | 恒指及恒生科技只列 12 月 4 日和 7 日。7 日重叠合计 29.1100%。 |
| `asOf=2026-09-30&observedAt=2026-12-12T13:17:56.162902Z` | 纳入季末基金和 AMD 研究，无 12 月港股数据。 |
| `asOf=2026-12-11&observedAt=2026-12-12T13:17:56.162901Z` | 比公开读回早一微秒，三个研究均不可用。 |

每项研究带原报告路径、提交、原件 SHA256 及按日期裁切的结果。`sha256` 用于核对完整报告。首次可查询取三份报告完成公开读回的保守时间，实际首次公开时刻未知。[源报告读回](public-readback.json)

### 验收与发布顺序

Vite 构建、25 项前端测试和 Agent 的 5 项专项测试已通过。Ubuntu 隔离预览通过 1440、390 和 320 像素三宽的真实浏览器交互，覆盖历史当时查询、事后查询、相同参数的 Agent 读回及未来日期拒绝。Windows 原 44 项扩围接口回归通过，真实 12 月 11 日 Ubuntu 归档的 78 个成员均核对到原 SHA256。[Ubuntu 浏览器、服务和构建核验](isolated-runtime.json)

Windows 端可以核验扩围日归档。完整项目核验请在独立 Ubuntu 运行。Windows 上历史观察包路径检查仍报 `Bundle file set changed`。曾改动的发布模块已逐字节恢复为 12 月 4 日清单所钉的内容，Windows 兼容处理仅接入只读路径。[纠正提交](https://github.com/weiaijie/blog/commit/58d57e97ef8d4fa6c7204a9e7300e8a235bc98a5)

从项目目录可复跑下列验收。浏览器命令需要已启动的隔离工作台、Playwright 和一个新的空输出目录。GitHub 文件核验使用已推送候选提交的完整 SHA；Git 检出应含该提交及远端分支历史。

~~~sh
PYTHONPATH=src:scripts python -B -m unittest discover -s tests -p 'test_etf_index_weight_evidence.py'
node reports/2026-12-12-index-weight-workbench/verify-browser.mjs "$PREVIEW_URL" "$OUTPUT_DIR"
python -B reports/2026-12-12-index-weight-workbench/verify_candidate.py --commit "$CANDIDATE" --out "$OUTPUT_DIR/github.json"
~~~

候选代码已按 [603d2589](https://github.com/weiaijie/blog/commit/603d2589f5b1d580c13eb560b74acc076b5ca907) 推送。39 个变更文件已逐件从 GitHub 读回；另按实际运行依赖核对 44 件，包括完整 Vite 构建、隔离回执、服务和研究输入。[候选逐件 SHA256](github-candidate.json)

独立 Ubuntu 以候选提交的 32,177 个 Git 文件逐字节复核后，完整校验通过 609 个来源清单、9,910 个来源文件和 23,181 条不可变记录。另有 61 项相关回归通过。首次搬运曾改变部分换行，原 SHA 校验拦下该批，改以 Git 对象重取后再验。[完整校验回执](ubuntu-full-integrity.json)

12 月 13 日原定 17:45 双盘封存完成、两盘各恢复上版 90 件且校验通过后，先启用已指定的 f8774588 版本。本批指数查询需要以该版实际运行状态另做切换和原址验收；旧定时任务、18 户检查点和前瞻日计数沿用原有流程。
