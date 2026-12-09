# 工作台盘前输入归档追查

在「政策与市场研究 → 前瞻数据覆盖」点交易日，展开「样本资格与前瞻证据」。盘前来源一栏显示对应行情日的最早合格归档。「盘前决策实际引用」逐项显示 510300、511010 和沪市融资买入占比实际采用的归档哈希和来源收报时间。存在传输补采时，另显示补采归档。缺证和引用证据待核验可分别识别。[打开工作台](http://10.1.1.120:18766/workbench/#/policy)

11 月 30 日的盘前行情来自 11 月 27 日。资料最早于 11 月 28 日周六 08:25 归档，11 月 30 日决策实际引用周一 08:25 的原件。12 月 7 日同样使用当天补采的 12 月 4 日行情。界面与 Agent 用同一个台账接口，查询时点沿用当前日详情的完整时间戳。[11 月 30 日 Agent 台账](http://10.1.1.120:18766/api/v1/research/observation/sample-ledger?day=2026-11-30&asOf=2026-12-09T22%3A20%3A00.661836%2B08%3A00)

使用第 13 批证据恢复 8 个决策日，对上 24 项原始引用。11 月 30 日决策归档前一微秒返回零项实际引用，归档时点返回三项。后端测试另外覆盖传输回退、缺证和未来归档。线上台账对上同一份离线重建。[公开证据复算](verification.json) · [线上 API 读回](live-api.json)

桌面和手机均用线上数据复核了 11 月 30 日和 12 月 7 日，四组页面与同一时点的 Agent 字段一致。[浏览器证据](browser.json) · [桌面截图](etf-anchor-live-2026-11-30-1440.png) · [手机截图](etf-anchor-live-2026-11-30-390.png)

工作台在 Ubuntu 发布并完成 25 个静态资源的逐文件读回。18 户检查点、三个活动指针和 14 个定时任务与发布前核对一致。[发布回执](deployment.json) · [发布内容 SHA256](deploy-hashes.json)

```bash
export PYTHONPATH=src:scripts
python reports/2026-12-10-anchor-input-provenance/verify.py
python reports/2026-12-10-anchor-input-provenance/verify.py --base "$ETF_WORKBENCH_URL"
```
