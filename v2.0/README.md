# CANable Rev B.2 · 首件试制

**CN7 的 10 个脚位不变，TTL、RS232、RS485 常驻使能。** 不需要拨码选串口。全板只有顶面 SW4，用于 CAN 和 RS485 的终端电阻。三路串口共用一个 CH340C，**每次只接一种串口设备**。

本版重新布线以拉开 TTL 与现场侧的铜距，换用稳压隔离电源，并配套新外壳和五点 SWD 工装。详见 [改动与复审](REVIEW.md)。**只供少量首件验证，未实物通电、烧录或试装。** 不要混用仓库根目录的原版工程、焊接地图、外壳或任何旧版制造文件。

## 先确定采购与工艺

1. **U37 单独采购 [TRACO POWER TMR 0511](power.md)**，BOM 中故意不填嘉立创料号。新封装缺 4 脚，方向按 1 脚标识。原 1 W 模块和 B0505S-2WR3 均不可直替。CN7 指定 C430562，卧式向右插拔。两件都要装。
2. 双面贴装后焊插件。板厂只做贴片时上传 **SMT 两表**，另安排 CN7、U37 插装，勿重复贴装。J1 是带通孔外壳脚的混装 USB-C 座，**先与板厂确认外壳脚槽焊接、锡膏量和补焊工序**。按厂端拼板方案加工艺边和定位点。
3. **烧录前准备适配 STM32G431C8T6 的内部时钟固件和 SWD 探针**，不要预设 USB DFU 一定可用。本目录不含已验证的固件。先按 [首件放行清单](REVIEW.md#首件放行清单) 验证，勿直接批量投产。

| 用途 | 交付文件 | 说明 |
|---|---|---|
| 改板 | [嘉立创 EDA 专业版工程](eda/CANable-RevB.eprj3) | 下载完整目录。4.1.128 打开 CANable-RevB.2 → Board1 → PCB1；文件名沿用 Rev B。旧“外壳挡板”不参与制板 |
| PCB / 钢网 | [Gerber.zip](fab/Gerber.zip) | 80 × 49.5 mm，双层，建议 FR-4、厚 1.6 mm、外层 1 oz；沿 GKO 中心线加工，含 PTH、NPTH 和双面锡膏。不要用未经处理的原生导出替代 |
| 完整装配 | [BOM](fab/BOM.csv) · [CPL](fab/CPL.csv) · [不装件](fab/Not_fitted.csv) | 31 种、85 件（顶面 77 / 底面 8）；坐标单位 mm，原点在左板边中点，+Y 向上，底面不要再次镜像 |
| 仅贴片工序 | [BOM-SMT](fab/BOM-SMT.csv) · [CPL-SMT](fab/CPL-SMT.csv) | 29 种、83 件，含 J1，不含 CN7、U37。X3、C51、C52 不装，TP1 是测试焊盘 |
| 电测 | [IPC-D-356A](validation/RevB.356a) · [连接表](validation/pins.json) · [SHA-256](SHA256SUMS.txt) | 本版专用；优先做裸板飞针，确认隔离两侧无意外导通 |
| 外壳 | [加工与安装说明](enclosure/README.md) · [装配 STEP](enclosure/CANable_CANFD_Assembly.step) | 双片打印，顶面预留 SW4 和 SWD 窗口；按说明打印上下壳各一件，不要打印装配参考体 |
| 首刷 | [烧录与回读](boot/BOOT.md) · [供电验收](power.md) | TP1 从左到右：VCC（参考）、SWDIO、SWCLK、GND、NRST；不要用探针给板子反向供电 |

## 接线与使用

CN7 的 1 脚是 CANL，收发方向以本板为准。CAN 可单独使用，也可与下表中任一路串口一起工作。

| 接口 | CN7 引脚 | 接线 |
|---|---|---|
| CAN / CAN FD | 1 CANL、2 CANH、7 AGND | CANL 对 CANL，CANH 对 CANH |
| RS485 | 3 485A、4 485B、7 AGND | 两线半双工，核对对端 A/B 极性 |
| RS232 | 5 232_RX、6 232_TX、7 AGND | 5 接对端 TX，6 接对端 RX |
| TTL | 8 TTL_RX、9 TTL_TX、10 GND | 8 接对端 TX，9 接对端 RX；固定 **3.3 V**，不隔离，不可直接接 1.8 V 器件 |

**三种串口电平共用一个 CH340C，只提供一个串口，不会自动识别或切换接口。** 同一时刻只接一种串口设备，其余两路信号线留空。更换时先断开原设备。不要把暂时不用的 RS485 总线留在端子上。

- **发送会同时到达三路。** 电脑发给 TTL 的数据也会通过 RS232 和 RS485 发出。即使其他设备不主动发送，也可能收到非预期指令，或在 RS485 总线上与其他节点冲突。
- **接收没有仲裁。** U32、U33 用与门合并三路接收信号。任一路持续拉低、收到噪声或与其他接口同时回传，都可能干扰接收。遇到误码时先断开另外两路设备。
- **地线分域。** TTL 的 GND 与 USB 共地；CAN、RS232、RS485 共用 AGND，三者之间不独立隔离。外部接线不要把 7 脚 AGND 与 10 脚 GND 短接。本板为功能隔离设计，不用于人身安全隔离。

### 顶面 SW4：只切换终端，不切换串口

断开 USB 与外部总线后再拨动。建议出厂两位均为 OFF。仅在本板位于相应总线的物理末端且该端没有其他终端时开启。

| 拨位 | ON 的作用 | OFF 的作用 |
|---|---|---|
| 1 · CAN | R45（120 Ω）跨接 CN7 的 1、2 脚 | 断开本板 CAN 终端 |
| 2 · RS485 | R40（120 Ω）跨接 CN7 的 3、4 脚 | 断开本板 RS485 终端，收发与偏置仍接通 |

两个拨位互相独立。RS485 的 R41、R42 不随 SW4 断开，接入已有偏置的网络时应核对总偏置和空闲差分电压。开关型号为 [C&K TDA02H0SB1R](https://www.littelfuse.com/assetdocs/littelfuse-ck-dip-tda-series-datasheet?assetguid=64af3702-c5de-4e46-848e-afcd91f9180f)。SW4 顶面中心为 X = 64.008 mm、Y = −9.144 mm，旋转 90°。PCB 顶视、USB 在左时，1 脚在右下，ON 朝 USB；装配不可旋转 180°。新上盖已开窗。

## 贴装参考

以下是最终 Gerber 的渲染图，未扣除钻孔。底面按焊接视角显示。

![PCB1 顶面](fab/T.png)
![PCB1 底面](fab/B.png)

## 保留的电路改进

- **接口保护：** 取消原版 D1～D4 单向 SMBJ。D16 用 [PESD15VL2BT,215](https://assets.nexperia.com/documents/data-sheet/PESD15VL2BT.pdf) 保护 RS232 两根双极性信号；D17 用 SM712（东沃 C293966）保护 RS485 A/B；D15 在 J1 上游 USB DM/DP 增加 ESD 保护。未做抗扰度认证。
- **RS485：** R54（10 kΩ）将 U26 RO 上拉至 A5V，避免 [SP485E](https://www.maxlinear.com/ds/sp481e_sp485e.pdf) 禁止接收时 U32 输入悬空。R41、R42 各 470 Ω；仅考虑 5 V、两个并联的 120 Ω 终端和本板一组偏置时，静态差分估算为 5 × 60 / (940 + 60) = 0.30 V。保留 Q7 自动方向和 R38/R39；逻辑高依赖总线偏置恢复，长线及实际负载下的速率须实测。
- **封装与去耦：** U24 按 [TI TXS0102 DCU0008A](https://www.ti.com/lit/ds/symlink/txs0102.pdf) 使用 VSSOP-8 焊盘。C56 为 10 µF，C57、C58 各 100 nF。U8、U35 按 BOM 安装 ADuM1201CRZ，不跨接两侧。
