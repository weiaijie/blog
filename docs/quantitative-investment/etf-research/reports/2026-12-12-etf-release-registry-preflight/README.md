# ETF 生产读回与版本登记的隔离验收

北京时间 2026 年 12 月 12 日 02:59，Ubuntu 重新读取生产 v7 和 v8。返回内容均与各自首次正式读回的原 SHA256 一致。v9 选项入口仍为 HTTP 404。重新读取的时间另存，原准入登记使用各自首次已核的真实时点。 [本次核验回执](verification.json) · [原登记](../../config/etf_expansion_releases.json)

把已封存的真实 v7 回执及完整 HTTP 回包放入独立副本，从只含真实 v8 的台账准备新增登记。新增 v7 对应原 8 个交易日，生成的完整台账与 Git 中现行登记逐字节一致，v8 原记录不变。再次对同一已登记凭证查验返回 `already_registered`。测试也确认早一微秒不可见、已生效申请无法重用原暂存、原始回包变动与交易日重叠均被拒绝。

新的准备入口只接收已归档的正式历史准入文档及不可变回包，核对生产地址、版本、日历、基金和回包摘要，再在独立目录封存候选登记。使用既有工具先从已发布的实际工作台取得 `receipt.json`、`response.body`、`manifest.json`，并将三件原件与准入文件归入可信项目的 `reports`。下面两个命令准备和复验候选登记，第二次读取确认原登记在准备后仍未改动。 [原生产取证入口](../../scripts/etf_expansion_release.py) · [候选登记入口](../../scripts/prepare_etf_release_registry.py)

~~~bash
export PYTHONPATH=src:scripts
python -B scripts/prepare_etf_release_registry.py --profile "$RELEASE_PROFILE" \
  --admission "$APPROVED_ADMISSION_PATH" --readback "$SEALED_READBACK_PATH" \
  --output "$NEW_REGISTRY_STAGE"
python -B scripts/prepare_etf_release_registry.py --verify "$NEW_REGISTRY_STAGE"
~~~

正式引入时的 `--admission` 和 `--readback` 用项目相对路径。隔离工具不会安装登记或调用生产写入。12 月 11 日的真实登记、公告、正式行情准入和 v9 发布仍按各自阶段核验。 [12 月 11 日日历和登记前核验](../2026-12-12-expansion-register-readiness/README.md)
