# 12 月 4 日午间官方政策正文核对

北京时间 12:07，复查政府网要闻、证监会首页和证监会要闻第一页，并重新获取预登记规则命中的 11 份正文。14 个请求均为 HTTP 200。政府网索引已出现 12 月 4 日内容。预登记规则仍筛出政府网 1 条、证监会 10 条，所有正文按 URL、哈希和实际收报时间与公开的审核原件逐份核验一致。证监会要闻第一页共 18 条，列表中最新仍为 11 月 27 日 18:53:52。[午间请求与原始响应](../../data/snapshots/20261204T040711Z-946dba4c-policy-midday/requests.json) · [逐份对照](verification.json)

复算工具逐条报告已审原版、同一 URL 的新版本、新 URL 和仅有目录未取正文。生产 Agent 截至 12:08 显示 11 个已审版本、0 个待审。本次手工取证未新增政策事件，正式输入继续按实际定时归档和审核时点计算。首次手工调用因未沿用已有来源列表，在发出网络请求前退出。使用既有官方来源配置重取后完成核验。

```bash
export PYTHONPATH=src:scripts
capture=data/snapshots/20261204T040711Z-946dba4c-policy-midday
python scripts/audit_policy_discovery.py "$capture" "$capture" "$capture" \
  --as-of 2026-12-03T22:20:00.673760+08:00
```
