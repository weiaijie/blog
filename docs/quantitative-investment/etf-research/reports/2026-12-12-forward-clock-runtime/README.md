# 前瞻里程碑读回时钟的生产对账

北京时间 2026 年 12 月 12 日 02:14，工作台进程启用了 GitHub 中已归档的 `scripts/forward_public_readback.py`。固定截止对应 12 月 11 日账户的 Agent 返回 `githubReadback.clockSource = "ssh_ntp"`，HTTP 字节与隔离复算一致。此次替换了这一个模块，按绝对截止复验 8 个前瞻接口请求、53 个其他 HTTP 响应和 62 个既有文件。生产的 25 份回执和 15 个定时器逐项核对，四组持仓及九月新增持仓仍在各自的证据时点开放。[归档模块](https://github.com/weiaijie/blog/blob/61e0186f621d11a29057fa09f470ba066bd46ac0/docs/quantitative-investment/etf-research/scripts/forward_public_readback.py) · [生产回执](deployment.json)

隔离实验保留生产 HTTP 路由和旧版登记模块副本，分别重复校验同一组 GitHub 与生产字节完全一致的 25 份原回执。23 份旧回执没有时钟凭证，保留空缺。2 份有凭证的回执在各自就绪时点后返回来源字段。逐份查询就绪前一微秒、精确时点及后一微秒，75 个历史查询保持选中回执、状态和无效计数一致。缺时区和早于发布的请求仍返回原 HTTP 状态及响应。固定截止的差异来源见早期恢复回执。[隔离兼容回执](full-compatibility.json) · [原先生产差异](../2026-12-12-git-only-recovery-2cc380/README.md)

逐个核查活动 unit 和间接导入，只有工作台服务在运行路径加载该模块。此次验收仅使用公开读回接口和已有历史凭证。字段可由 Agent 查询，前端里程碑页面沿用原显示范围。[定时任务调用对账](timer-callers.json) · [前瞻里程碑接口](http://10.1.1.120:18766/api/v1/research/forward-milestones)
