# GitHub 干净检出的全量回归

从 `redesign-pc` 读回 `4653a73bef8a03930cdb21a1f6de80f1829e36b8`，按 Git 原始字节导出，在 Ubuntu 隔离目录核验。使用 Python 3.12.16，19 项锁定依赖均与项目清单一致。结果见 [验证回执](verification.json)。

| 验收范围 | 核验内容 |
| --- | --- |
| 归档完整性 | 548 份来源清单、8,880 个来源文件、23,195 个不可变条目及 12 月 9 日账户检查点 |
| 全量回归 | 修正样例后 699 项 Python 测试通过，单独复验封存及完整性 13 项通过 |
| 冻结历史复算 | 三个历史样本、早期前瞻检查点、公告审阅、首次成交和风控页面 |
| 前瞻研究复算 | 从第 13 批恢复逐日台账、评估、中期状态和结题就绪状态 |

第 13 批证据截止为 12 月 9 日 22:20。中期复盘待 2027 年 5 月 28 日，结题状态为观察进行中。各组样本外配对仍为 0，原 18 户按原冻结账本继续积累。

基线全量回归发现前瞻预测集成测试的合成输入缺少决策截止时间，封存样例也尚未纳入冻结实验源码哈希。已补齐两项，复用正式的时点与哈希校验。历史发布的测试文件按提交 `d95d1222c84ce36c2569eb4091109500b648d63f` 核对 SHA256，该旧版本仍由原清单固定。

历史复算的系统调用跟踪未发现 IP 套接字或地址调用。工作台 6 项测试通过，重新构建的 23 个文件与基线 Git 对象逐字节一致。内网提供的入口与 21 个静态资源也逐字节一致。

```bash
python verify_snapshot.py
python scripts/verify_project.py
PYTHONPATH=src:scripts:tests python -m unittest discover -s tests -v
python scripts/reproduce.py
```

工作台按 `frontend/package-lock.json` 构建。`verify_workbench_build.py` 可核对临时构建目录与该 Git 提交的已发布文件。
