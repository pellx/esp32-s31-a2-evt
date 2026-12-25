# A2-EVT Gerber 与钻孔输出

本目录保存当前用户 ZIP 工程重新生成的制造审查文件，来自 KiCad 10.0.9 / Copper generic fab export。正式下单前仍需板厂复核层叠、孔径、槽孔、阻抗、丝印和 DRC warning。

- 板框：80 × 80 mm，双层铜，设计厚度 1.60 mm
- Gerber：`s31-*.gbr` 以及 `s31-job.gbrjob`
- 钻孔：`s31-PTH.drl`、`s31-NPTH.drl`
- 钻孔统计：PTH 427 孔，NPTH 6 孔，PTH 中包含 4 个槽孔
- 当前静态检查：ERC 0 errors、DRC 0 errors/22 warnings、未布线 0

这些文件是工程输出，不能替代板厂审查和样板验收。用户手册 PDF 单独提供，不放在 GitHub 工程仓库中。
