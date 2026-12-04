# 政策目录复查与公布、生效日期核对

北京时间 12 月 4 日 09:36，复查中国政府网要闻、证监会首页和要闻分页。按已登记的标题与路径条件重新筛选，候选仍为政府网 1 条、证监会 10 条，与当天 08:25 定时采集的 11 条链接一致。11 份定时归档正文按 URL 与 SHA256 均能对应已审版本。[七项官方请求](../../data/snapshots/20261204T013607Z-c782e03a-policy-discovery-recheck/requests.json) · [逐项复核](verification.json)

本次政府网返回 400 条，最新索引日期为 12 月 3 日。证监会首页生成时间为 12 月 3 日 18:12，单独查询要闻第一页得到 18 条，列表中最新时刻为 11 月 27 日 18:53:52。上述时间描述各入口实际返回的内容，覆盖边界为本次访问的页面和冻结筛选规则。[中国政府网要闻](https://www.gov.cn/yaowen/liebiao/) · [证监会要闻](https://www.csrc.gov.cn/csrc/c100028/common_xq_list.shtml)

## 第 12 号证监会公告

公开原件的落款、公告网页公布、施行、实际收报四个时点已分别核对。发布通稿和答记者问均指向同一规则。规则正文涉及违规转让证券的认定和行政处罚裁量，本次归入监管背景资料。该规则作为人工核查材料保存，正式政策特征继续按已登记的来源、审阅及可用时点计算。[第 12 号公告](https://www.csrc.gov.cn/csrc/c101954/c7665433/content.shtml) · [发布通稿](https://www.csrc.gov.cn/csrc/c100028/c7665425/content.shtml) · [答记者问](https://www.csrc.gov.cn/csrc/c100028/c7665427/content.shtml)

| 时点 | 核对结果 |
| --- | --- |
| 公告落款 | 2026 年 10 月 16 日 |
| 公告正文元数据 | 2026 年 10 月 19 日 18:52:54，北京时间 |
| 第十八条施行日期 | 2026 年 12 月 1 日 |
| 本系统人工收到公告页 | 2026 年 12 月 4 日 09:36:08，北京时间 |

附件一的地址与公告页链接一致，已保存请求、PDF 及 SHA256。施行日期同时见公告正文及附件一最后一页。人工补证保留实际收报时间，登记为 `forwardEligible=false`。[附件原件及回执](../../data/snapshots/20261204T013607Z-c782e03a-policy-discovery-recheck/requests.json)

## 跨日复算

修复只读目录核验以 UTC 日期筛选北京时间凌晨列表的问题。回归样例以 UTC 12 月 3 日 17:05 收到北京时间 12 月 4 日的有效索引，确认按披露地日期处理。历史政策原件继续按各自收报时间复算。[只读核验](../../scripts/audit_policy_discovery.py) · [回归用例](../../tests/test_research_day_coverage.py)

```bash
export PYTHONPATH=src:scripts
capture=data/snapshots/20261204T013607Z-c782e03a-policy-discovery-recheck
python scripts/audit_policy_discovery.py "$capture" "$capture" "$capture" \
  --as-of 2026-12-03T22:20:00.673760+08:00
```
