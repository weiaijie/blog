# v9 运行包、接口和工作台预验收

运行包绑定同一次实际定时登记、四 ETF 候选、登记后公告正文、默认回测和同起点比较。隔离打包复核 11 组、两个持有期、22 个新增到期窗口和标普开盘拦单，并按原字节封存五份运行文件。准备阶段的准入与公开字段均为否。北京时间 03:35 实测正式登记还在等待，未生成隔离运行包。[前置对照](../2026-12-12-etf-v9-isolated-change/README.md)

工作台默认构建和显式 v9 预验收构建已分别编译。在 1440、390、320 像素检查两种构建的默认版、Agent 请求及历史版选择，原冻结版均可选，页面无横向溢出。浏览器隔离测试使用已发布 v8 的对照结果验证同一渲染组件。独立 Ubuntu 启动未装 v9 运行标记的新版服务，v9 为 HTTP 404，v7 和 v8 的 options 回应原字节与已登记哈希一致。[工作台预验收](browser.json) · [隔离 HTTP 复核](http-control.json)

## 正式登记后的接入顺序

1. 从原 Ubuntu 实收定时登记、独立复核四只 ETF，保存同次登记后的完整公告刷新。沿用既有入口封存候选、默认和同起点比较。[实际登记](../2026-12-12-expansion-register-readiness/README.md) · [公告刷新](../2026-12-12-etf-v9-notice-refresh/README.md)
2. 准备隔离运行包，并将它与同次官方公告刷新、安全归档原件一并放入可信 Git 副本。独立生成运行标记，重新从官方原始登记复算准入和量额，核对公告刷新、报告日期与全部摘要。只有完成该步骤的标记适合安装到 `config/etf_backtest_v9.json`。生产恢复前留存原服务和应用入口；未安装标记时仍使用原版本。
3. 用真实 v9 服务校验 options、市场行情、默认结果和同起点回放，生成可供现有登记工具比对的准入文件。独立读回生产 HTTP 原回包后，追加公开版本登记。随后以启用的前端构建验证桌面、手机和 Agent。原版本资料保留，工作台仍可选择旧版。[读回登记工具](../2026-12-12-etf-release-registry-preflight/README.md) · [浏览器验收](../2026-12-12-expansion-first-pair-browser-preflight/README.md)

```bash
export PYTHONPATH=src:scripts
python -B scripts/prepare_etf_v9_release.py --candidate "$SEALED_CANDIDATE" \
  --defaults "$SEALED_DEFAULTS" --notice-refresh "$SEALED_NOTICE_REFRESH" \
  --comparison "$SEALED_COMPARISON" --output "$NEW_RELEASE_PACKAGE"
python -B scripts/dec11_release_provider.py --stage-marker "$NEW_MARKER" \
  --release-directory "$ARCHIVED_RELEASE_RELATIVE" --notice-refresh-directory "$ARCHIVED_NOTICES_RELATIVE"
# 以下两条在完成实际服务切换后执行。
python -B scripts/dec11_release_provider.py --admission "$NEW_RUNTIME_ADMISSION"
python -B scripts/etf_expansion_release.py --profile verified-2026-12-11 \
  --admission "$NEW_RUNTIME_ADMISSION" --output "$NEW_PRODUCTION_READBACK"
```

前端目录下默认 `npm run build` 使用现行 v8。实际 v9 接口及登记通过后，以 `VITE_ETF_RESEARCH_RELEASE=verified-2026-12-11` 构建并验证新工作台。隔离验收可各用 `npm run build -- --outDir` 输出到两个单独目录的 `workbench/` 子目录，然后在 ETF 项目根运行 `node frontend/tests/etf_v9_build_activation_checks.mjs <默认构建的父目录> <v9 构建的父目录>`。当前 Ubuntu 正式工作台仍为 v8，08:15 登记后才制作实际 v9 运行包。

## 到期窗口的打包核验

同起点比较封存后，用同一个候选的交易日日历和工作台正常逐日回放重新核对 11 组组合或模型、两类期限、22 个到期窗口。逐窗检查日历、期末权益、净盈亏、年化、最大回撤、峰谷日期、恢复日期及观察长度。打包记录窗口数与读到的收盘数，运行标记读取时要求这项回执。重新封存但缺少回撤字段或篡改回撤值的比较包均拒绝。正式登记前使用生产已发布 v8 的 22 窗做正对照，**8,019** 个收盘点完全一致。没有写入任何 v9 正式数据。[历史正对照](../2026-12-12-v8-maturity-drawdowns/README.md)

隔离 Ubuntu 通过 22 项 v9 候选、公告、打包和运行标记专项测试。现行工作台、原 18 户和独立观察接口再次通过三种屏幕宽度的隔离性检查。正式版本仍须从真实定时登记接续。
