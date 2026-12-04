# 干净副本复验与跨主机构建一致性

从 GitHub `redesign-pc` 提交 `ccca085f8325ad1f7b6a91225870e3480f0b7ba8` 的原字节导出项目，在 Ubuntu 新目录复算。Python 依赖与两份锁文件的 19 个版本逐项核对。618 项全量测试通过。[复验回执](verification.json)

## 前瞻与冻结结果

- 恢复截至 12 月 3 日 22:20 的七个正式批次。并入 GitHub 上三份已封存的 12 月 4 日盘前补采、盘前决定和开盘证据，复算五次决定的 50 项实际输入，并逐份核验十份开盘回执。
- 原 18 户模拟账户核对至 12 月 3 日，共 378 条估值。逐日审计保留 8 笔历史模拟成交价超出日内区间的标记。
- 首窗可独立复算前四个收盘日的权益。正式五日标签仍待第五日行情与实际封存。结题工具在当前公开证据下仍返回观察中。
- 冻结回测的 640、1,167 和 1,967 个交易日结果逐字节一致，复算还核对了 54 项风险指标。冻结复现进程未观察到网络系统调用。

## 工作台源文件换行

两份 Vue 源文件在 Windows 工作副本使用 CRLF。组件样式标识随原字节变化，带动 17 个构建产物与 LF 副本不一致。用同一 Ubuntu Node 环境仅改动这两份文件的换行，再次构建可逐字节复现旧版本的 22 个产物。

Git 现在为前端文本指定 LF。Windows 与 Ubuntu 从同一源码构建得到的 22 个产物逐字节一致，已部署并核对桌面、手机和 Agent。两端各 6 项前端测试及新产物的 3 项资源注册测试通过。离线校验命令在指定资源的内容发生变化时会明确报错。旧资源仍可用对应 Git 提交复查。

```bash
export PYTHONPATH=src:scripts
build=$(mktemp -d)
(cd frontend && npm ci && npm run build -- --outDir "$build")
python scripts/verify_workbench_build.py --build-dir "$build"
python scripts/audit_observation_repository.py --evaluation
```
