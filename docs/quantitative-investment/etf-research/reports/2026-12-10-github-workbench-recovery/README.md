# 仅用 GitHub 证据恢复工作台

从 GitHub `redesign-pc` 读回 `04f31aa8f8d7b89ad8656ffa0583103fccd95caa`，按 Git 对象原字节导出项目。在独立目录恢复第 13 批前瞻证据，并用已核验账户检查点启动仅监听回环地址的工作台。恢复过程使用该提交内的公开材料与锁定依赖。

- **工作台**　25 条静态路由与经过验证的部署文件逐字节一致。采集区复算为 8 日在实际决定时已齐、1 日决定待核验。
- **公开批次**　12 月 9 日 22:26:16.488897 只能查询第 12 批，后一微秒进入第 13 批。22:20 是证据截止，22:26 才是该批 GitHub 已读回的时点。
- **五日标签与账户**　第四窗在归档前一微秒仍无结果，原就绪时点才出现。18 户恢复至 12 月 9 日，每户 25 次估值，与 GitHub 账户读回回执绑定。[实际恢复验收](verification.json)

干净检出发现 `.gitattributes`、`docs/LONG_TERM_RESEARCH.md` 和 `frontend/src/views/ForwardMilestones.vue` 已演进。已逐个核对首份正式五日标签发布提交 `d95d1222` 的原始 Git 对象，三件均与当时的历史清单一致，现按源码和文档的版本路径登记。该历史清单保留原始哈希。

在含该工作台版本的 Git 检出上，先安装锁定依赖，再从其项目目录运行下面的命令。`ETF_RECOVERY_RUNNER` 指向本报告的 `reproduce.py`。

```bash
PYTHONPATH=src:scripts python "$ETF_RECOVERY_RUNNER" --project .
```
