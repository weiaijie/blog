# 证监会首页地区栏目变动与正文核对

12 月 4 日 13:25 北京时间，复查政府网要闻、证监会首页、证监会要闻第一页与预登记命中的 11 份正文，14 个请求均返回 HTTP 200。政府网、证监会要闻分页和 11 份正文与午间原件逐字节一致。证监会首页的两份原件哈希不同。首页全量链接对照识别出两条厦门辖区新增链接及两条退出首页的地方链接。预登记候选 URL 与标题均一致。[首页原件](../../data/snapshots/20261204T052527Z-policy-recheck/requests.json) · [核验明细](verification.json)

| 新增地方公开材料 | 证据核对 |
| --- | --- |
| 厦门辖区并购重组交流会 | 完整正文介绍对既有并购政策的讲解及辖区交流活动 |
| 厦门证监局经营机构行政许可公示 | 完整页面和 XLSX 附件已读回。附件是每周更新的许可审查过程表，当前为表头与填表说明 |

两个地方页面均于 13:27 实际取回。公示附件于 13:28 取回。两份材料作为地方公开信息留档。13:26 生产 Agent 显示 11 个已审正文版本、待审 0 条、独立事件 1 个。正式可用时点继续以独立采集与审核回执为准。[地区正文](../../data/snapshots/20261204T052721Z-csrc-regional/requests.json) · [许可附件](../../data/snapshots/20261204T052822Z-csrc-attachment/requests.json)

`--previous-index` 从两份原始首页单独重建链接变化和预登记候选变化，并记录各自收报时点和字节哈希。6 项相关测试通过。

```bash
export PYTHONPATH=src:scripts
capture=data/snapshots/20261204T052527Z-policy-recheck
python scripts/audit_policy_discovery.py "$capture" "$capture" "$capture" --previous-index data/snapshots/20261204T040711Z-946dba4c-policy-midday --as-of 2026-12-03T22:20:00.673760+08:00
```
