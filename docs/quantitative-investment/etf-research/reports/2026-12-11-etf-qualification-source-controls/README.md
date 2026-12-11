# 同期指数权重的日期和分母核验

2026 年 9 月 30 日的指数前十大权重仍为 **3/8**。本次核对了两条原来可能补齐权重的线索。

- 日本资产管理 One 的中证500 ETF 十月报告第 2 页，与中证指数 2026 年 10 月 30 日工作簿的前十名称、排序和权重逐条一致。官方原精度合计 7.255%，逐项取到月报的一位小数后合计 7.2%。该表属于十月末。9 月报告中可确认的指数数据标注 8 月 31 日。[逐项日期核验](csi500-october-control.json) · [管理人月报](am-one-2553-october.pdf) · [中证工作簿](csi500-october.xls)
- Mirae 的 9 月 30 日数据使用基金净资产为分母。网易 8.74%、中芯国际 7.54%、前十合计 73.19%，与二手引用数字对应。该页将基金持仓表和基准栏分别列示。[发行人原件第 72 页](https://www.miraeassetmf.co.in/docs/default-source/fachsheet/passive-factsheet---october-2026.pdf#page=72) · [单页摘录](mirae-page-72.pdf) · [核验值和原件 SHA256](mirae-verification.json)

中证500、中证1000、上证红利、恒生指数和恒生科技继续等待目标日期与分母合格的原文。两份取证的请求或实收时点见各自 JSON，最早公开时点仍未知。

CSI 复核脚本需要 `pypdf` 和 `xlrd`。Mirae 复核脚本需要与记录 SHA256 一致的管理人完整原件和 `pypdf`。

```sh
python verify_csi.py --workbook csi500-october.xls --issuer-report am-one-2553-october.pdf | cmp csi500-october-control.json
python verify_mirae.py --pdf /path/to/issuer-original.pdf
```
