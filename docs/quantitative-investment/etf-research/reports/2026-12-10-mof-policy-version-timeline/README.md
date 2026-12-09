# 财政部政策候选的跨批次版本台账

12 月 10 日北京时间 03:26 重新请求财政部条法司、财政部主站的令目录及第 117 号令全文，三次请求均为 HTTP 200。两份目录分别包含 10 和 22 条，两份目录与正文均和 12 月 9 日的独立收报逐字节一致。新一轮正文实收为 03:26:16.559317，第二块盘于 03:29:19.367548 核验完成。12 个文件恢复并复算通过，证据于 03:29:19.503664 可按归档复核。[原始请求](../../data/snapshots/20261209T192615Z-17aefd90-mof-shadow-policy/requests.json) · [跨盘恢复回执](archive-receipt.json)

台账以官方链接和正文 SHA256 归并。两次归档各有实际收报与可核验时点，合计仍是同一份正文版本。已登记的原文审核按链接和正文哈希配对，列在对应版本下。目录或正文的失败和冲突按每次收报保留。归档核对完成前一微秒，只能看到第一批。可用时点一到才显示第二批。[逐次核对与时点对照](verification.json) · [原文及既有审核](../2026-12-09-policy-source-gap-review/README.md)

此台账记录财政部来源的独立政策候选。第 117 号令继续作为冻结 V1 来源范围之外的实施规则候选，正式政策事件及样本计数沿用冻结台账。目录检查范围是两个官方首页，待发公告及未覆盖目录的情况保留未知。[财政部原文](https://tfs.mof.gov.cn/caizhengbuling/202612/t20261207_4006050.htm)

35 项政策相关测试通过，新增覆盖两份实际归档的显示边界、重复归档和回执不符。项目完整性复核通过，共 549 份来源清单、8,891 个来源文件。

```bash
PYTHONPATH=src:scripts python scripts/audit_mof_policy_versions.py \
  --capture data/snapshots/20261209T110718Z-1d0c9c60-mof-shadow-policy reports/2026-12-09-mof-policy-shadow-collector/archive-receipt.json \
  --capture data/snapshots/20261209T192615Z-17aefd90-mof-shadow-policy reports/2026-12-10-mof-policy-version-timeline/archive-receipt.json \
  --as-of 2026-12-09T19:29:19.503664+00:00
```
