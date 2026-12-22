# ESP32-S3-WROOM-1_Edge

该封装由 KiCad 库贡献者维护的 [ESP32-S3-WROOM-1](https://gitlab.com/kicad/libraries/kicad-footprints/-/blob/10.0.9/RF_Module.pretty/ESP32-S3-WROOM-1.kicad_mod) 修改而来，基于 KiCad 10.0.9。封装按 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) 及 [KiCad 库的设计使用例外](https://www.kicad.org/libraries/license/) 共享。

为适应示例板的板边布局，移除了天线区域位于板外的三段丝印。保留了天线禁布区和原有焊盘位置，将 41 号接地焊盘的 12 个散热孔从 0.20 mm 改为 0.30 mm。修改日期为 2026-12-22。

生产前须与板厂和贴片厂确认散热孔工艺、塞孔方式和锡膏开窗，避免焊接时漏锡。
