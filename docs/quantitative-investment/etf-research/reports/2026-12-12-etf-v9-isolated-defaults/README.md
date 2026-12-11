# v9 默认报告的隔离准备

北京时间 2026 年 12 月 12 日 02:59，隔离入口返回 `awaiting_scheduled_registration`，12 月 11 日目标仍待当日上午 08:15 的真实跨日登记。检查未创建默认报告、输出目录或锁文件。 [登记前置验收](../2026-12-12-expansion-register-readiness/README.md) · [机器回执](verification.json)

## v8 完整报告复算

在独立 Ubuntu 用正式 v8 的原始沪深行情、成交量、分红和停复牌证据，运行既有 `build_recent_results.py` 重做两份默认报告。复算的四个确定性文件与 GitHub 上的原始文件逐字节一致。本轮实取的两个 v8 默认接口也与对应归档一致，原 options 响应的 SHA256 可从当前版本登记复算。运行耗时另记录在同次机器回执。

| 默认归档 | 实际核验 |
| --- | --- |
| `admission.json` | 四 ETF 数据准入与范围 |
| `volume.json` | 技术因子所需的原成交量核验 |
| `default-methods.json` | 一次建仓、按月分批、120 日趋势及多因子的方法窗口 |
| `default-technical.json` | 已登记的技术因子模型窗口、执行费用和纯债参照 |

另用真实 v8 的短窗口检查两个标准计算入口在私有上下文中取得同一数据，以及缓存所用的数据版本。测试夹具覆盖了候选封存及重复执行拒绝覆盖。 [已发布 v8](../2026-12-11-dec10-replay/README.md) · [v8 发布回执](../2026-12-11-expansion-admission-ledger/live-v8.json)

## 正式登记就绪后的隔离命令

按登记说明先取得实际定时原件，将来源与摘要核清后导入独立 Git 副本。工具验证封存候选的日期、范围及真实回执。随后通过既有 builder 完整计算两个默认结果。输出在文件齐全、数据范围与候选一致且整组通过 SHA256 校验后才封存到新目录。重复目标目录会报错。

```bash
export PYTHONPATH=src:scripts
python -B scripts/build_recent_results.py --profile verified-2026-12-10 --output "$NEW_V8_BUILD"
python -B scripts/prepare_etf_v9_defaults.py --verify-v8 "$NEW_V8_BUILD"
python -B scripts/prepare_etf_v9_defaults.py --output "$NEW_DEFAULTS_DIRECTORY"
python -B scripts/prepare_etf_v9_defaults.py --candidate "$SEALED_CANDIDATE" --output "$NEW_DEFAULTS_DIRECTORY"
```

第三条用于只读确认登记前置。第四条才使用已封存候选计算，目录需要是新的。隔离默认报表保留私有版本标识、候选及登记 SHA256，研究准入与发布标志均为否。正式上架仍需接入 v9 的标准版本映射和准入证明，运行默认操作并从真实 HTTP 与 GitHub 读回完整结果。 [账户、资金与逐步回放验收](../2026-12-12-etf-v9-isolated-calculation/README.md)
