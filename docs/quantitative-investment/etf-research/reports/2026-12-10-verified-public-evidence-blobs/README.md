# 完整公开证据链的 GitHub 读回

新读回逐件核对基础包与所有批次清单声明的内容。先从 `redesign-pc` 取回 Git 对象，确认目标提交在分支历史中，再流式计算每个文件的 SHA256。原始数据对象、归档快照、阶段回执和目录都纳入。

| 第 13 批验收 | 结果 |
| --- | --- |
| 原登记 | 2026 年 12 月 9 日北京时间 22:26:16.488898，42 个目录、索引、清单和批次回执 |
| 完整补验 | 2026 年 12 月 10 日北京时间 01:25:10.062781，2,615 个文件，全部匹配原公开提交 |
| Ubuntu 正式链 | 基础包及 13 个正式批次核验通过，导出目录没有待发布批次 |
| 隔离对象缺失及内容不符 | 均拒绝读回，历史目录及回执原件仍可按旧时点查询 |

完整补验使用原批次提交。旧登记文件和旧时间保留，补验记录采用本次实际时间。以后目录被新批次替换时，旧目录原始字节会随新发布保存。旧目录还没登记读回时也可恢复，后续读回仍以实际时间记录。

[完整补验回执](github-readback.json) · [Ubuntu 正式链对账](ubuntu-chain.json) · [原公开提交](https://github.com/weiaijie/blog/commit/ae99b464b7cefdf89c52e419f23ffe3827500fe0)

在目录仍为第 13 批的 Git 工作区复核时，可运行以下命令，`--recheck` 只输出结果。

```sh
PYTHONPATH=src:scripts python scripts/observation_public_readback.py \
  --commit ae99b464b7cefdf89c52e419f23ffe3827500fe0 --git-remote origin --recheck
```
