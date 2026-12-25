# USB-CANFD-RS485-RS232-TTL（隔离型四合一调试器）

> **当前最新硬件设计：`v4.0.0` / [`v4.0/`](v4.0/README.md)（PCB 丝印 `REV D` · 单面顶层 103 件 · `SIT3088EESA` + `CH340X TNOW` + `CA-IS3731LN` + 5 位 `SW4`，待首件投板实测）**
>
> **当前已实测通过硬件：`v3.0.0` / [`v3.0/`](v3.0/README.md)（PCB 丝印 `REV C`，2026-12-21 首件与双机 `1M/5M` CAN-FD 验证通过）**
>
> - **新手/上板必读全流程教程（刷机、接线、CAN-FD/串口实战、装壳、排查）**：[`docs/USAGE_GUIDE.md`](docs/USAGE_GUIDE.md)
> - **无晶振定制 CAN-FD 固件与一键烧录/自检工具包**：[`firmware/`](firmware/README.md)
> - **3D 打印双片外壳（STEP/STL 与装配指南）**：[`v4.0/enclosure/`](v4.0/enclosure/README.md)（`v4.0.0` 5 位拨码）· [`enclosure/`](enclosure/README.md)（`v3.0 / v2.0` 通用）
> - 版本规则与全版本演进矩阵：[`VERSIONS.md`](VERSIONS.md) · [`CHANGELOG.md`](CHANGELOG.md)
> - EDA / 裸板审核报告：[`docs/INSPECTION_v4.0.md`](docs/INSPECTION_v4.0.md)（`v4.0.0`）· [`docs/INSPECTION_v3.0.md`](docs/INSPECTION_v3.0.md)（`v3.0.0`）
> - 交互式 1:1 焊接定位与多板打卡工具：[`soldering_map/index.html`](soldering_map/index.html)（支持 `v4.0.0` / `v3.0.0` / `v2.0.1` / `v1.0.0` 四代切换）

基于立创开源硬件平台 `aperxman` 原版设计的二次升级与工程化演进版本（原仓库名 `CANable-CANFD-TTL-RS232-RS485`）：单 Type-C 正反插同时使用（`SL2.1A` USB Hub 分线）、主控升级为 **STM32G431 CAN-FD**（向下兼容经典 CAN 2.0）、全隔离电源与高速数字信号隔离，集成 **CAN-FD / RS485 / RS232 / TTL** 四合一接口与工业级总线防护。

---

## 一、现役硬件版本选型（先看版本再投板）

本仓库严格按语义化版本管理硬件迭代；**严禁跨主版本混用 BOM、PCB、隔离芯片或电源模块**：

| 规范版本号 | PCB 丝印 | 目录 | 状态 | 隔离电源 `U37` | 数字隔离 `U8, U35` | 主控 `U5` | 贴装/插件件数 | 适用场景 |
|---|---|---|---|---|---|---|---|---|
| **`v4.0.0`** | **`REV D`** | [`v4.0/`](v4.0/README.md) | **最新设计（待首件实测）** | 励至 `IB0505S-2W`（`C20608846`）+ `U39` 缓启 + `R55–R59` 顶面分散预载 | `U8=CA-IS3731LN`（3 通道默认低）, `U35=CA-IS3721HS` | `STM32G431CBT6`（128 KiB） | **103 件（全在顶面，0 底面）** | **单面 SMT** + `SIT3088EESA` + `CH340X TNOW` + 5 位 `SW4`（ON 朝 `CN7`，含硬件 TX 锁定） |
| **`v3.0.0`** | **`REV C`** | [`v3.0/`](v3.0/README.md) | **首件实测通过** | 励至 `IB0505S-2W`（`C20608846`）+ `U39 TPS22919` 缓启 + `R55–R59` 预载 | **`CA-IS3721HS`**（`C428884`，**禁装 3722**） | `STM32G431CBT6`（128 KiB） | **92 件**（顶 79 + 底 13） | 国产低成本稳压方案；有 45 mA 预载（不满足 USB 挂起 `2.5 mA` 规范） |
| **`v2.0.1`** | `Rev B.2` | [`v2.0/`](v2.0/README.md) | **备选稳压（首件验证）** | TRACO `TMR 0511`（SIP-8 缺 4 脚，**需单独采购**） | **`ADuM1201CRZ`** / `CA-IS3722HS`（**禁装 3721**） | `STM32G431C8T6`（64 KiB） | **85 件**（顶 77 + 底 8） | 需更低静态功耗（无 45 mA 固定预载）时选用 |
| `v1.0.0` | `Rev A` | [`v1.0/`](v1.0/README.md) | **已废弃归档** | `B0505S-1W`（非稳压） | `CA-IS3722HS` / `ADuM1201CRZ` | `STM32G431C8T6` | 早期单面为主 | **严禁新投板**，仅作历史与已焊板返修存档 |

> [!WARNING]
> **新制板与 SMT 请直接使用 [`v3.0/fab/`](v3.0/fab/)（`v3.0.0`）或 [`v2.0/fab/`](v2.0/fab/)（`v2.0.1`）！**
> 初代 `Rev A` 工程、Gerber 与 BOM 已统一归档至 **[`v1.0/`](v1.0/README.md)**，切勿直接用于新生产。（根目录 [`enclosure/`](enclosure/README.md) 为 **`v3.0 / v2.0` 通用双片外壳**，历史 `v1.0` 外壳请从 Git 标签 `v1.1.0` 检出。）

---

## 二、最新硬件（`v3.0.0` / `revC`）核心架构与特性

1. **单 Type-C 正反插同时工作（`SL2.1A` USB 2.0 Hub）**
   - 通过 16P Type-C 母座 `J1`（`TYPE-C-31-M-12`）与 `SL2.1A`（`U38`，SOP-16，内部晶振模式）将 USB 扩展为两路：
     - 一路接入 **`STM32G431CBT6`**（`U5`，LQFP-48，128 KiB Flash），实现高速 **CAN-FD / CAN 2.0**；
     - 一路接入 **`CH340C`**（`U27`，内置晶振），实现 **RS485 / RS232 / 3.3V TTL** 串口复用。
2. **全隔离电源与高速数字信号隔离**
   - **电源隔离（`v3.0.0`）**：`U39`（`TPS22919DCKR`）为隔离支路提供输入缓启动，`U37`（励至 **`IB0505S-2W`**）输出稳压 `A5V`，底面 `R55–R58 (470 Ω)` 与 `R59 (2.2 kΩ)` 组成 `111.54 Ω` 固定预载（约 `44.83 mA`）满足模块 `≥ 40 mA` 最小负载要求。
   - **信号隔离（`v3.0.0`）**：`U8`（UART 侧）与 `U35`（CAN 侧）采用 **`CA-IS3721HS`（`C428884`）** 并按其 `2=VI1→7=VO1, 6=VI2→3=VO2` 方向完成专门重布；`v3.0.0` 与 `v2.0.1` 的正反两面同层跨域最小铜距均拉大至 **`1.09987 mm`**，四角安装孔改为 `4 × Ø3.175 mm` 非金属化孔（NPTH）。
   - **注意**：本板为**功能隔离**（消除地环路、保护上位机），非安规加强绝缘，不得用于危险高压场合。
3. **四合一接口与现场总线保护（`CN7` 卧式 10P 3.5 mm 端子）**
   - 引脚自 `1` 至 `10`：`1 CANL`、`2 CANH`、`3 485A`、`4 485B`、`5 232_RX`、`6 232_TX`、`7 AGND`、`8 TTL_RX`、`9 TTL_TX`、`10 GND`。
   - **CAN**：`TJA1051T/3/1J` + `PESD1CAN`（`D6`）+ 顶面 `SW4` 拨位 1（`120 Ω` `R45`）。
   - **RS485**：`SP485EEN-L/TR` + `Q7` 自动方向 + `R41/R42`（`470 Ω` 偏置）+ `R54`（`10 kΩ` `RO` 上拉）+ `SM712`（`D17`）+ `JK-nSMD050-30`（`F2/F3`）+ 顶面 `SW4` 拨位 2（`120 Ω` `R40`）。
   - **RS232**：`SP3232EN-L` + `PESD15VL2BT,215`（`D16`）。
   - **TTL**：`TXS0102DCUR`（`U24`），在 `v3.0.0` / `v2.0.1` 中固定为 **3.3 V 非隔离 TTL**（与 USB 共 `GND`，严禁短接 `AGND` 与 `GND`，亦不可直连 1.8 V 器件）。
   - **串口互斥规则**：三路串口共用同一颗 `CH340C`，`SW4` 仅控制终端电阻；**同一时刻只能接一种串口设备**，其余两路信号线保持悬空。

---

## 三、仓库目录结构

| 路径 | 所属版本 | 说明 |
|---|---|---|
| [`VERSIONS.md`](VERSIONS.md) / [`CHANGELOG.md`](CHANGELOG.md) | 全仓库 (`v3.2.0`) | SemVer 版本规范、历史映射表、防混料规则与完整更新日志 |
| [`docs/USAGE_GUIDE.md`](docs/USAGE_GUIDE.md) | `v3.0.0` (`v3.2.0`) | **全流程使用与刷机教程**：上电点检、免 ST-LINK USB DFU 一键烧录、CAN-FD/TTL/RS232/RS485 接线与实战、装壳与 FAQ |
| [`docs/INSPECTION_v3.0.md`](docs/INSPECTION_v3.0.md) | `v3.0.0` (`v3.2.0`) | 最新版嘉立创 EDA Pro MCP 实测报告、逐脚审查、电源预算、问题分级清单与首件/双机实测更新 |
| [`firmware/`](firmware/README.md) | **`v3.0.0`** (`v3.1.0`) | **免晶振定制 CAN-FD 固件（`Candlelight` / `Slcan` `BIN/HEX`）**、一键烧录/关 `BOOT0`/自检/重进 DFU 工具、`python_lib` 与源码复现补丁 |
| [`enclosure/`](enclosure/README.md) | **`v3.0 / v2.0`** (`v3.3.0`) | **工业设计双片 3D 打印外壳**（紧致双阶梯 Type-C + 贴合 CN7 窗 + 45° 倒角 + 握持槽 + `DejaVu Bold` 阴刻面板；`v3.0`/`v2.0` 内冻结旧壳保留） |
| [`v3.0/`](v3.0/README.md) | **`v3.0.0`**（原 `revC/`） | 最新硬件独立 EDA 工程、已封存 Gerber/BOM/CPL（`fab/`）、3D 外壳（`enclosure/`）、SWD 烧录校验（`boot/`）、几何检查与 `verify.py` |
| [`v2.0/`](v2.0/README.md) | **`v2.0.1`**（原 `revB/`） | 备选硬件独立 EDA 工程、净版丝印 Gerber/BOM/CPL（`fab/`）、3D 外壳（`enclosure/`）、SWD 烧录校验（`boot/`）与 `verify.py` |
| [`v1.0/`](v1.0/README.md) | `v1.0.0`（历史存档） | 初代 `Rev A` 工程、Gerber、BOM 与报价单归档，仅作追溯存档，**新投板请勿使用** |
| [`soldering_map/`](soldering_map/index.html) | `v3.2.0`（多代工具） | 1:1 交互式焊接位置图、1:1 放大封装引脚图、网表高亮与多板本地/局域网持久化服务（支持 `v3.0` / `v2.0` / `v1.0`） |

---

## 四、采购、装配与首件测试红线

1. **首件验证状态**：
   - **`v3.0.0`（`v3.0/`）已于 2026-12-21 完成首件焊接与实机全项测试通过**：在**未焊接外部晶振 `X3`** 条件下，`SL2.1A` USB Hub 分线、`STM32G431CBT6` 无晶振 `HSI + HSI48/CRS` 定制固件冷启动（`nSWBOOT0=0, nBOOT0=1`）、经典 CAN 2.0 与 CAN-FD `500k/2M`、`500k/5M` BRS（64B、`12 ns` 收发器延迟、`0` 错误）、`CH340C` `3.3V TTL` / 隔离 `RS232` / 隔离 `RS485` 全部验证通过。**注意**：批量“标准 USB 2.0 认证产品”仍受 [`docs/INSPECTION_v3.0.md`](docs/INSPECTION_v3.0.md) 所列设计边界（挂起电流 `> 2.5 mA`、`U20.11 T1IN` 接固定电平建议、`F1` 高温满载降额）约束。
   - **`v2.0.1`（`v2.0/`）** 仍作为低静态功耗备选方案保留，目前处于**首件放行前验证阶段**。
2. **分版本关键物料核对**：
   - **投 `v3.0.0` (`v3.0/`)**：`U8, U35 = CA-IS3721HS (C428884)`；`U37 = IB0505S-2W (C20608846)`（1 脚正、2 脚负、5 孔悬空）；`U5 = STM32G431CBT6 (C529355)`；底面 `R55–R58 = 470 Ω`、最左 `R59 = 2.2 kΩ` **五颗全焊**；`D13–D15` 必须用三脚 `ESDSLC5V0T2-TP (C668931)`。
   - **投 `v2.0.1` (`v2.0/`)**：`U8, U35 = ADuM1201CRZ (C660261)` 或反向匹配的 `CA-IS3722HS`；`U37 = TRACO TMR 0511`（1 脚负、2 脚正，单独采购）；`U5 = STM32G431C8T6 (C730096)`；无 `U39` 与底面预载电阻。
3. **共通工艺与不装件**：
   - **只做贴片时**：请使用各版本 `fab/BOM-SMT.csv` 与 `fab/CPL-SMT.csv`（不含插件 `CN7` 与 `U37`）。
   - **不装件（`Not_fitted.csv`）**：`TP1`（测试焊盘）与外部晶振 `X3 / C51 / C52` 默认不装（`STM32G431` 使用内部 `HSI/HSI48`）。
   - **工艺确认**：投板前请向板厂确认 `J1` Type-C 外壳通孔脚槽的钢网开窗、锡膏量与补焊工序（详情见 [`docs/INSPECTION_v3.0.md`](docs/INSPECTION_v3.0.md)）。

---

## 五、快速刷机、四合一使用与交互焊接地图

### 三步快速上手（`v3.0.0 / Rev C` 免 ST-LINK，详见 [`docs/USAGE_GUIDE.md`](docs/USAGE_GUIDE.md)）

空白板无需焊接外部晶振 `X3` 或 ST-LINK，直接插 Type-C（枚举出 `0483:df11`）后在 Linux 终端执行：

```bash
# 1. 一键校验并刷入无晶振 Candlelight 固件、自动关闭 PB8-BOOT0（首次配机可加 --setup-system 自动移除 brltty 并安装 udev 规则）
sudo bash firmware/tools/flash_revc.sh --setup-system

# 2. 拔掉 Type-C 静置 2 秒后重新插入，确认冷启动出现 1a40:0101 / 1d50:606f (can0) / 1a86:7523 (/dev/ttyUSB0)

# 3. 运行只读 USB 枚举与同板 Hub 拓扑自检（接现场总线安全，无需 root）；双节点 CAN-FD 与 TTL/RS232/RS485 接线见 docs/USAGE_GUIDE.md
python3 -B firmware/tools/self_test.py --usb
```

> 后续升级固件免拆壳：执行 `sudo python3 -B firmware/tools/enter_dfu.py` 并按提示拔插 Type-C 即可回到 `0483:df11`（`slcan` 版串口发送 `*DFU`）。Windows 用户可用 `STM32CubeProgrammer` 烧录 [`firmware/dist/canable_v3_revc_candlelight_hsi.hex`](firmware/dist/canable_v3_revc_candlelight_hsi.hex) 并设 `nSWBOOT0=0, nBOOT0=1`。

### 交互式焊接地图（`soldering_map/`）
- **离线打开**：直接用浏览器打开 [`soldering_map/index.html`](soldering_map/index.html)（进度自动保存在 `localStorage`）。
- **局域网持久化服务**：
  ```bash
  python3 soldering_map/server.py --port 18765
  ```
  自动落盘到 `soldering_map/data/progress.json`（参考 `soldering_map/pcb-soldering-map.service.example`）。

### 硬件调试焊盘与 `PB8-BOOT0` 选项字节
- **TP1 五点 SWD 焊盘（顶面自左至右）**：`1=VCC (3.3V 参考，勿反向供电)`、`2=SWDIO (U5.37)`、`3=SWCLK (U5.38)`、`4=GND (USB 侧)`、`5=NRST (U5.7)`。
- **引出引脚定义（`STM32G431CBT6`）**：`FDCAN1_RX = PB8-BOOT0 (AF9)`、`FDCAN1_TX = PB9 (AF9)`、`USB = PA11/PA12`、`TX/RX LED = PA0/PA15 (低有效)`。
- **防进 DFU 死循环**：因为 `PB8` 同时作为 `BOOT0` 并由默认高电平隔离器 `CA-IS3721HS` 驱动，首刷必须写入并核验选项字节 **`nSWBOOT0 = 0`、`nBOOT0 = 1`**（即 `(FLASH_OPTR & 0x0C000000) == 0x08000000`）；本仓库 `flash_revc.sh` 已内置自动设置，SWD 兜底方法见 [`v3.0/boot/BOOT.md`](v3.0/boot/BOOT.md)。
- **定制固件源码**：基于 [`Elmue/CANable-2.5-firmware-Slcan-and-Candlelight`](https://github.com/Elmue/CANable-2.5-firmware-Slcan-and-Candlelight) 的 `CANableRevC` 补丁与复现脚本见 [`firmware/src_overlay/`](firmware/src_overlay/)。

---

## 六、3D 打印外壳（`enclosure/` · `v3.3.0` 工业设计改版）

根目录 [`enclosure/`](enclosure/README.md) 已完成**结构收缝与外观升级**（兼容 **`v3.0 / Rev C`** 与 **`v2.0 / Rev B.2`**，**不兼容初代 `v1.0`**）：

![USB-CANFD-RS485-RS232-TTL v3.3.0 工业设计外壳预览](enclosure/preview_enclosure.png)

- **更薄更精致的外形**：**`84.8 × 54.3 × 21.4 mm`**（减薄 **`2.5 mm`**），顶 `1.5 mm` / 底 `1.2 mm` 45° 免支撑倒角、分模线阴影 V 型槽、两侧各 5 道防滑握持槽。
- **收紧接口缝隙**：
  - **Type-C (`J1`) 双阶梯沉槽**：内圈 **`9.64 × 3.96 mm`** 紧贴金属壳 **`0.35 mm`**（告别大黑洞），外圈浅沉 `1.28 mm`（`12.8 × 7.0 mm`）兼容粗包胶插头；
  - **`CN7` 10P 端子贴合窗**：**`36.80 × 8.05 mm`**（左右 **`0.40 mm`**、下 **`0.35 mm`**、上 **`0.40 mm`**），座体外伸 `0.60 mm`。
- **TrueType 工业面板（`0.40 mm` 实体阴刻凹槽，非平面印刷）**：采用 `DejaVu Sans Bold` 矢量字体（`USB-CANFD v3.0` / `RS485 · RS232 · TTL`），带竖向引脚分界线与 `AGND | TTLR` 隔离标线；胶囊型 LED / `SW4` / `TP1` 开窗。
- **打印与紧固**：非导电材质 1:1 翻转刻字面朝平台打印 [上盖 STL](enclosure/USB_CANFD_RS485_RS232_TTL_Top.stl) 与 [底壳 STL](enclosure/USB_CANFD_RS485_RS232_TTL_Bottom.stl)；上盖 4 个 `Ø2.05 × 8.5 mm` 盲孔用 **`M2.5 × 0.45` 盲孔丝锥**攻丝，插件脚修至 **`≤ 2.5 mm`**，使用 **`4 × M2.5 × 12 mm` 尼龙盘头螺钉**对角轻锁（详见 [`enclosure/README.md`](enclosure/README.md)）。

---

## 七、自动化验证复跑（`v4.0.0` / `v3.0.0` / `v2.0.1`）

```bash
# 校验 v4.0.0 (Rev D) 单面制造包 SHA-256（43 文件）、BOM/CPL/IPC/Gerber 一致性与 SWD 首刷脚本
python3 -B v4.0/verify.py
python3 -B v4.0/boot/test_boot.py

# 校验 v3.0.0 (revC) 制造包 SHA-256、BOM/CPL/IPC/Gerber 一致性与 SWD 首刷脚本
python3 -B v3.0/verify.py
python3 -B v3.0/boot/test_boot.py

# 校验 v2.0.1 (revB) 制造包 SHA-256 与装配一致性
python3 -B v2.0/verify.py
```

---

## 致谢

原版工程设计源自 OSHWHub 开源作者 **`aperxman`**（2024/05/19），在此基础上完成了 `SL2.1A` USB Hub、CAN-FD 主控与收发器升级、全隔离重构、三代迭代工程化与自动化验证体系整理。
