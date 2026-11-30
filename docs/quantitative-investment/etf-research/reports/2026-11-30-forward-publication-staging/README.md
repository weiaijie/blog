# 定时前瞻账户的发布证据打包

每日归档通过后，可从 Ubuntu 取出当前账本的真实定时发布证据。命令读取已封存操作，独立重放账户，校验定时信息、采集时点、原始行情及首次发布，再把本次操作、日报、原始窗口和活动检查点写入新的暂存目录。

```bash
export PYTHONPATH=src:scripts
python scripts/prepare_forward_publication.py \
  --source "$ubuntu_price_project" \
  --session 2026-11-30 \
  --output "$new_staging_directory"
```

`preparation.json` 保存上一个指针的 SHA256、新检查点、操作时间以及每个文件的 SHA256。发布到 GitHub 前将上一个指针与当前分支对齐。把暂存目录中的文件放入隔离的 GitHub 副本，再用 `check_session_transition.py` 复核账户并检查此次依赖的日历和公告证据。当目标交易日还未完成正式发布时，命令报告等待状态，暂存目录为空。

以 11 月 27 日的实际定时发布验收。18 户从 11 月 26 日检查点重放，增加 18 条收盘估值记录，模拟成交 0 笔。暂存的 207 个文件全部与 GitHub 同名文件字节一致。以收盘前的 11 月 30 日复查，正确返回待发布。23 项账户、定时回执和原子发布测试通过。[文件和检查点哈希](verification.json) · [11 月 27 日首次正式发布](../2026-11-27-forward-publication/README.md)
