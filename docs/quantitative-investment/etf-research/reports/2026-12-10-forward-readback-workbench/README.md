# 工作台和 Agent 共用账户 GitHub 读回状态

打开工作台总览的「18 户前瞻模拟」，「GitHub 发布与读回」展示远端已核验的估值日、Ubuntu 发布时刻以及实际 GitHub 读回时刻。卡片可打开核验提交和原始回执。两边的日期不同，卡片会保留已核验的日期，并提示最新估值等待读回。[打开工作台](http://10.1.1.120:18766/workbench/#/)

账户复盘 API 在既有指标之外返回 `githubReadback`。使用带时区的 `asOf` 时，同一时点复算账户和可见的 GitHub 回执。12 月 9 日的账户检查点在当日 17:10:15.281450 于 Ubuntu 就绪，12 月 10 日 00:26:02.168744 起可见本次已登记的 GitHub 读回回执。补登记 12 月 8 日和 11 月 24 日的旧检查点后，已核验估值日仍为 12 月 9 日。[原回执与实际时钟](../2026-12-10-forward-readback-registration/README.md)

线上接口按六个时点与 Git 原件复算，并核对默认请求和首份本地发布前的 404。桌面和手机检查同源数据与回执链接。[接口验收](live-api.json) · [桌面截图](etf-forward-readback-live-1440.png) · [手机截图](etf-forward-readback-live-390.png)

首轮发布在接口读回时遇到旧工作台缺少 Git 登记辅助函数，自动回滚并恢复服务。将 Git 辅助函数改为只在登记命令中加载后，第二轮通过验收。

Ubuntu 的日更和整库归档与工作台共用一部分源码。发布在日更和整库归档空闲时完成，单独重启工作台。活动归档代码只增加回执目录的纳盘逻辑，沿用其现行恢复实现。账户指标、三份活动指针和 14 个定时器已核对，独立观察、模型和评估继续使用各自运行目录。[上线与读回](deployment.json)

```bash
export PYTHONPATH=src:scripts
python reports/2026-12-10-forward-readback-workbench/verify.py --base "$ETF_WORKBENCH_URL"
```
