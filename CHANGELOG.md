# 更新日志（Changelog）

本文件按 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 与 [语义化版本 2.0.0](https://semver.org/lang/zh-CN/) 规范记录本仓库从初版至今的所有关键硬件、制造、工具与文档变更。

---

## [v4.0.0] - 2026-12-25

### 新增（Added）
- **新一代单面顶层全功能硬件基线 [`v4.0/`](v4.0/README.md)（PCB 丝印 `REV D`）**：
  - **RS-485 高阻升级**：`U26` 更换为 **`SIT3088EESA`（`C601074`）**（`1/8 UL` `96 kΩ` 高阻输入、真故障安全、±15 kV ESD）；
  - **3.3 V 原生 `TNOW` 自动换向**：`U27` 更换为 **`CH340X`（`C3035748`，MSOP-10）**，直连 `3.3 V`，Pin 6 原生 `TNOW` 经 3 通道默认低输出 **`CA-IS3731LN`（`C428886`，SOIC-16 窄体）** 隔离驱动 `DE/RE#`，取消 `U24 (TXS0102DCUR)`、`Q7 (S8550)`、`R35 (10 kΩ)`；
  - **5 位拨码 `SW4`（`DSHP05TSGET`，`C54955`，ON 朝右/`CN7`）**：独立开关 CAN `120 Ω`、RS-485 `120 Ω`、485A `470 Ω` 上拉、485B `470 Ω` 下拉及第 5 位 `RS-485 TX` 硬件发送使能（`OFF` 锁定纯接收），支持三星中央空调等已有偏置总线的高阻无扰动被动抓包；
  - **100% 单面顶层 SMT**：全部 **103 件实装（101 SMT + 2 TH）+ 4 件 DNP** 布局于顶面（`Bottom = 0`，`Gerber.zip` 仅 10 层、无 `.GBP` 钢网，`363` 个顶面锡膏开窗，`143` 个钻孔过孔 / `538` 探针）；
  - **闭环 `INSPECTION_v3.0.md`、`RevD-v4.0-review.pdf` 与 2026-12-25 复审全部项**：
    - 固件修复 `FDCAN` `APB1CLKDivider = RCC_HCLK_DIV1`（`PCLK1 = 160 MHz`）、补齐 `__HAL_RCC_CRS_CLK_ENABLE()` 与 `RCC_CRS_HSI48CALIBRATION_DEFAULT (64)`、禁用 `CANableRevC` 启动主动写 `OPT_BOR_Level4`，重编 `firmware/dist/*.{bin,hex}`（`06e67afa...` / `ff0673ae...`）；
    - USB 2.0 高速串联飞越 + 底层 `5V` 东移绕线，使 `USB_HOST_DM/DP` 中心线下方 `L2 GND` 连续参考面覆盖率达 **`100.00%`**（`0.000 mm` 断口）；
    - `C46/C53 (10 µF)` 后移至 `U39` 后端 `ISO_IN`（`24.70 µF`），并在 `U39.1/2` 旁新增 **`C69 (1 µF, C15849)`**（`5V = 5.90 µF ≤ 10 µF`），同时清理 `Y = 17.800 mm` `L2 5V` 重叠共线段；
    - **全板 6 处退耦电容地回流环路专项压缩**（`0.03 mm` 成品 Gerber 实测）：`U17.2↔C61.2` `41.78 → 3.03 mm`（同层 L1，`C61` 移至 `U17` 旁）、`U27.3↔C34.2` `24.23 → 5.08 mm`（同层 L1，`C34` 翻转）、`U38.12↔C54.2/C47.2/C55.2` `35.48–37.51 → 9.22–11.60 mm`、`U26.5↔C64.2/C35.2` `38.40–40.10 → 12.83–12.86 mm`、`U20.15↔C41.2` `21.61 → 13.80 mm`、`U5.47↔C49.2/C50.2` `35.02 → 12.65–15.60 mm`、`U39.2↔C69.2` `15.30 → 11.35 mm`；
    - `U32/U33` 升级为 `74LVC1G08GW,125 (C12512)` 并增设 `D20 (1N4148WS, C909968)` 防反灌；`D19` 移至距 `CN7.8/9` `3.69 mm`；新增 `U5` `C65–C68`；`R55–R59` 分散散热（间距 `≥ 2.60 mm`、距 `U37` `5.92 mm`）；
  - **工具链与配套外壳加固**：`self_test.py` 修正 `Slcan` USB ID 为 `16d0:117e` 并新增 sysfs 同板 `SL2.1A` Hub 拓扑核验、默认静默模式零 `ip` 调用、`MSG_DONTROUTE` 过滤、`allow_abbrev=False`；`99-canable-revc.rules` 补充 `16d0:117e`；`flash_revc.sh` 改为 `--setup-system` 显式可选并增加多台 `0483:df11` DFU 防误刷拒绝保护；完成 `v4.0/enclosure/`（`51` 实体零干涉）、[`docs/INSPECTION_v4.0.md`](docs/INSPECTION_v4.0.md)、[`docs/USAGE_GUIDE.md`](docs/USAGE_GUIDE.md) `Rev D` 5 位 `SW4` 反向警示、`v4.0/verify.py` / `SHA256SUMS.txt`（43 文件）及 `soldering_map/index.html` **`revD`** 交互支持（`v3.0/`、`v2.0/`、`v1.0/` 零改动）。

---

## [v3.4.1] - 2026-12-23

### 修复（Fixed）
- **移除外壳外侧悬垂凹槽，消除 FDM 打印塌陷 [`enclosure/`](enclosure/README.md)**：
  - 移除分模线外侧阴影 V 型凹槽（`_cut_shadow_groove`）与上盖侧边防滑凹槽（`_cut_grip_flutes`），上下壳外侧壁改为 **100% 平直齐平**、零悬垂免支撑打印；
  - 底壳止口恢复完整厚度 **`1.20 mm`**（`3 × 0.40 mm` 线宽），主壁厚保持 `2.40 mm`，外廓 `85.4 × 54.9 × 21.4 mm` 与全部 `0.50 mm` FDM 阴刻字体、端口贴合间隙、自攻螺丝孔位保持不变；
  - 重新导出全部 `STEP`/`STL`/`Assembly`/`preview_enclosure.png` 与 `verification.txt`（14 项干涉检查 `0.000000 mm³`、FDM 审计 PASS）；`v3.0/enclosure/` 与 `v2.0/enclosure/` 封存文件零改动。

---

## [v3.4.0] - 2026-12-23

### 变更（Changed）
- **3D 打印外壳 `0.40 mm` FDM 喷嘴零缺失优化 [`enclosure/`](enclosure/README.md)**：
  - **FDM 原生圆头胶囊阴刻字体（替代小字号 TrueType）**：全部文字改为纯解析胶囊笔画（主标题 `USB-CANFD` `0.70 mm`、其余文字 `0.50 mm`、分界线 `0.60 mm`、阴刻深 `0.45 mm`），`0.40 mm` 切片审计字槽损失仅 **`0.314%`**，全部 **`31`** 个封闭字腔孤岛最小宽度 **`0.500 mm`**（`< 0.42 mm` 数量 **`0`**）；竖向分界线在 `AGND` / `TTLR` 间断开 `2.4 mm` 并向左引出 `0.60 mm` 隔离标线，消除细薄塑料条；
  - **加厚全部结构薄壁（均 `≥ 0.82 mm`）**：`WALL` 由 `2.10` 加厚至 **`2.40 mm`**（外廓 **`85.4 × 54.9 × 21.4 mm`**），`LIP_T` 由 `1.00` 加厚至 **`1.20 mm`**，`GROOVE_DEPTH` 调为 `0.30 mm`（底壳止口最薄 **`0.90 mm`**，上盖止口内壁 **`1.00 mm`**），侧边防滑握持槽深调至 **`0.48 mm`**（余壁 `1.92 mm`）；
  - **优化自攻螺丝配合**：底壳螺钉通孔由 `Ø3.10` 收紧至 **`Ø2.90 mm`**（增大 `M2.5 / M2.6` 圆头承压边），上盖盲孔底孔（`Ø2.05 × 8.5 mm`）口部新增 **`0.40 mm × 45°` 导向倒角**，同时适配 `M2.5 × 12 mm` 尼龙螺钉与 `PB2.6 × 12 mm` 自攻螺丝；
  - **新增自动化 `0.40 mm` FDM 审计**：`generate_enclosure.py` 集成结构壁厚、字槽留存率与封闭字腔孤岛自动检查，全部 14 项干涉检查 `0.000000 mm³`、STL 封闭水密、53 实体装配 STEP 校验通过；`v3.0/enclosure/` 与 `v2.0/enclosure/` 封存文件零改动。

---

## [v3.3.0] - 2026-12-21

### 变更（Changed）
- **工业设计 3D 外壳全面改版 [`enclosure/`](enclosure/README.md)**（基于用户实物装壳反馈，彻底消除 Type-C 与 `CN7` 大缝隙）：
  - **收紧端口缝隙**：Type-C (`J1`) 改为双阶梯沉槽——内圈 `9.64 × 3.96 mm` (`R1.35`) 紧贴金属壳 **`0.35 mm`**，外圈浅沉 `1.28 mm` (`12.8 × 7.0 mm` + `0.45 mm` 倒角) 兼容粗包胶插头；`CN7` 缩至 **`36.80 × 8.05 mm`** (`R0.45`，间隙左右 `0.40 mm`、底 `0.35 mm`、顶 `0.40 mm` + `0.40 mm` 倒角，座体外伸 `0.60 mm`)；
  - **外形减薄与细节升级**：外壳由 `85.1 × 54.6 × 23.9 mm` 减薄至 **`84.8 × 54.3 × 21.4 mm`**（减薄 `2.5 mm`）；增加顶 `1.5 mm` / 底 `1.2 mm` 45° 免支撑倒角、分模线 `0.40 mm` 阴影 V 型槽、两侧各 5 道竖向防滑握持槽；
  - **TrueType 工业面板**：由单线折线字改为 **`DejaVu Sans Bold` `0.40 mm` 实体阴刻凹槽**（`USB-CANFD v3.0` / `RS485 · RS232 · TTL`），新增竖向引脚分界线与 `AGND | TTLR` 隔离分界线，并将 LED / `SW4` / `TP1` 收紧为带 `0.40 mm` 倒角的胶囊型窗口；
  - **升级预览图**：`preview_enclosure.png` 新增纯 NumPy Z-buffer 着色 3D 等轴测总览与端口实配轮廓对比；`v3.0/enclosure/` 与 `v2.0/enclosure/` 封存目录保持零改动。

---

## [v3.2.1] - 2026-12-21

### 变更（Changed）
- **重新生成根目录 3D 打印外壳模型 [`enclosure/`](enclosure/README.md)**（`build123d 0.14.0`）：
  - 上盖外顶文字由旧版 `CANABLE FD`（`4.20 mm`）+ `C` 改为更小字号的双行 **`0.45 mm` 实体阴刻凹槽（Deboss）**：`USB-CANFD`（`2.60 mm`）+ `V3.0 C`（`2.05 mm`）/ `RS485-RS232-TTL`（`2.35 mm`），移除 `enclosure/CANable_CANFD_*.{step,stl}` 并导出 **`USB_CANFD_RS485_RS232_TTL_{Top,Bottom}.{step,stl}`** 与 **`USB_CANFD_RS485_RS232_TTL_Assembly.step`**；
  - 同步更新 `preview_enclosure.png`、`verification.txt` 及 `enclosure/README.md` / `README.md` / `docs/USAGE_GUIDE.md` 中的模型链接与凹槽工艺说明；`v3.0/enclosure/` 与 `v2.0/enclosure/` 封存文件保持未改动，机械尺寸与安装孔 100% 兼容。

---

## [v3.2.0] - 2026-12-21

### 变更（Changed）
- **项目与仓库更名**：正式由 `CANable-CANFD-TTL-RS232-RS485` 规范更名为 **`USB-CANFD-RS485-RS232-TTL`**（同步更新文档标题、焊接地图与服务示例文件；既有 STL/STEP 文件名保持与 `v3.0/enclosure/` 字节一致）。
- **统一规范化硬件版本目录结构**：
  - `revC/` → **[`v3.0/`](v3.0/README.md)**（42 个封存文件零改动，`v3.0/verify.py` 与 `v3.0/boot/test_boot.py` 全过）；
  - `revB/` → **[`v2.0/`](v2.0/README.md)**（41 个封存文件零改动，`v2.0/verify.py` 全过）；
  - 根目录初代 `Rev A` 工程、Gerber、BOM、报价单与说明文件统一收拢至 **[`v1.0/`](v1.0/README.md)**，让仓库根目录仅保留清晰的版本目录（`v3.0/`、`v2.0/`、`v1.0/`）与公共工具/文档（`firmware/`、`enclosure/`、`soldering_map/`、`docs/`）。
- 同步更新 `README.md`、`VERSIONS.md`、`CHANGELOG.md`、`docs/USAGE_GUIDE.md`、`docs/INSPECTION_v3.0.md`、`enclosure/README.md`、`firmware/README.md` 中的相对链接，以及 `soldering_map/index.html` 的副标题路径显示（保留全部持久化键名兼容）。

### 验证（Verified）
- 记录 `v3.0`（无晶振 `HSI` `STM32G431CBT6`）对接 `ZLG USBCANFD-100U-mini`（`60 MHz` 晶振）四档真实物理总线互通与压测通过（经典 CAN `500k`、CAN-FD `500k/2M BRS`、`500k/5M BRS`、`1M/5M BRS` 100×64B 双向突发 + 20×64B RTT 往返，合计 **`278` 帧 / `16,551 B`，`0` 丢帧、`0` 错帧、`RXE=0 / TXE=0`**）。

---

## [v3.1.0] - 2026-12-21

### 新增（Added）
- **独立免晶振 CAN-FD 固件与一键上板工具包 [`firmware/`](firmware/README.md)**：
  - 基于 `Elmue/CANable-2.5-firmware-Slcan-and-Candlelight` 定制 `CANableRevC` 目标（`QUARTZ_FREQU=0`、`HSI 16 MHz → PLL 160 MHz` + `HSI48/CRS`、`ALLOW_DISABLE_BOOT0=1`、`MAX_CAN_BAUDRATE=5`、`PA0/PA15` 低有效 LED），提供已编译校验产物 `firmware/dist/canable_v3_revc_candlelight_hsi.{bin,hex}`、`canable_v3_revc_slcan_hsi.{bin,hex}` 及 `SHA256SUMS.txt`。
  - 集成独立可运行工具 `firmware/tools/`：`flash_revc.sh`（自动安装 `dfu-util`、移除抢占 `/dev/ttyUSB0` 的 `brltty`、配置 `99-canable-revc.rules`、校验散列、处理 `dfu-util 0.9` `:leave` 退出码 `74` 并自动关闭 `PB8-BOOT0`）、`disable_boot0.py`、`enter_dfu.py`（内置 `libusb < 1.0.30` 兼容垫片）、`self_test.py`；附带 BSD-3-Clause `firmware/python_lib/` 与源码补丁/复现构建脚本 `firmware/src_overlay/`。
- **全流程使用与刷机教程 [`docs/USAGE_GUIDE.md`](docs/USAGE_GUIDE.md)**：覆盖上电前点检、Linux/Windows 免 ST-LINK USB DFU 烧录、`CN7` 接线与地线/互斥红线、`SocketCAN` CAN 2.0 / CAN-FD（`2M`/`5M` BRS）、`3.3V TTL` / 隔离 `RS232` / 隔离 `RS485` 实战、免拆壳升级、3D 外壳装配与 FAQ。

### 变更（Changed）
- **根目录 3D 外壳 [`enclosure/`](enclosure/README.md) 升级至 `v3.0.0 / Rev C`（兼容 `v2.0.1 / Rev B.2`）**：同步最新双片 `STEP`/`STL`、装配占位体、`preview_enclosure.png`、`generate_enclosure.py` 与 `verification.txt`，并补充根目录版 `enclosure/README.md`（历史 `v1.0.0 / Rev A` 外壳仍保留于 Git 标签 `v1.1.0`）。
- **记录 `v3.0.0 / Rev C` 首件实机验证通过**：同步更新 [README.md](README.md)、[VERSIONS.md](VERSIONS.md) 与 [docs/INSPECTION_v3.0.md](docs/INSPECTION_v3.0.md)，记载 2026-12-21 无晶振冷启动、CAN-FD `5M` BRS `12 ns` 回环及双机通信、`3.3V TTL`、隔离 `RS232`、隔离 `RS485` 全部实测通过，同时保留批量 USB 2.0 认证相关的 P1 设计边界提示。

---

## [v3.0.2] - 2026-12-18

### 新增（Added）
- 建立全仓库 SemVer 2.0.0 版本规范与历史映射矩阵：[VERSIONS.md](VERSIONS.md)。
- 新增全生命周期变更日志：[CHANGELOG.md](CHANGELOG.md)。
- 新增最新版（`v3.0.0` / `revC`）全面核查报告：[docs/INSPECTION_v3.0.md](docs/INSPECTION_v3.0.md)（整合嘉立创 EDA Pro MCP 实时工程校验、原理图↔PCB 实时网表比对、核心 IC 逐脚核对、定量电源预算与历史报告纠偏）。
- 为仓库全部 11 个历史及当前版本节点补齐 Git Annotated Tags（`v1.0.0` ~ `v3.0.2`）。

### 变更（Changed）
- 重构根目录 [README.md](README.md)，默认以当前最新硬件基线 `v3.0.0`（`v3.0/`）为主视图，明确标识 `v1.0.0` 根目录 EDA/Gerber 仅为历史归档。
- 规范化 [soldering_map/index.html](soldering_map/index.html) 的版本标签（`v3.0.0 / Rev C`、`v2.0.1 / Rev B.2`、`v1.0.0 / Rev A`）并将默认视图切换至最新 `v3.0.0`，同时完整保留既有持久化数据键名与兼容迁移逻辑。

---

## [v3.0.1] - 2026-12-14 (`76f0d9d`)

### 新增（Added）
- 交互焊接地图 [soldering_map/index.html](soldering_map/index.html) 新增 `v3.0.0`（`Rev C`）双面 92 件与 73 条网络连通飞线支持（含 `IB0505S-2W`、`U39 TPS22919DCKR`、底面 `R55–R59` 预载与 `CA-IS3721HS` 极性/引脚提示）。

---

## [v3.0.0] - 2026-12-14 (`442bc38` / PR #3 `5515fc2`)

> 对应 PCB 板面丝印：**`REV C`** · 目录：`v3.0/`

### 变更（Changed）
- **数字隔离器换型与重布（不兼容 `v2.x`）**：`U8`、`U35` 由 `ADuM1201CRZ` / `CA-IS3722HS` 切换为国产 **`CA-IS3721HS`（`C428884`）**，并按其反向通道定义（`2=VI1→7=VO1`，`6=VI2→3=VO2`）重新设计 PCB 走线与顶面 `3721` 丝印标识。
- **隔离电源国产化与缓启动（不兼容 `v2.x`）**：`U37` 由 `TMR 0511` 改为励至 **`IB0505S-2W`（`C20608846`）**（`1=+ISO_IN, 2=GND, 4=AGND, 5=悬空, 6=+A5V`）；新增 **`U39`（`TPS22919DCKR`，`C2149796`）** 输入缓升开关与 `C61/C59 (4.7 µF)`；在底面恢复 5 颗 `0603` 1% 预载电阻 **`R55–R58 (470 Ω)` + `R59 (2.2 kΩ)`**（等效 `111.54 Ω`，5V 下约 `44.83 mA` 满足模块 `≥ 40 mA` 最小负载要求）。
- **主控与通用料替换**：`U5` 升级为 `STM32G431CBT6`（128 KiB Flash，`C529355`）；`U17/U22` 采用 `ME6211C33M5G-N`（`C82942`，且 `U22` 输出电容 `C31` 增至 `4.7 µF`）；`U32/U33` 采用 `74HC1G08GW,125`（`C12500`）。
- **生产文件与验证**：生成独立 42 文件封存包（`v3.0/SHA256SUMS.txt`）、`v3.0/placement.html` 离线定位页、优化过孔与阻焊/锡膏间距并通过 `v3.0/verify.py` 与 `v3.0/boot/test_boot.py`（14 项模拟测试）。

---

## [v2.1.0] - 2026-12-14 (`63ce47c`)

### 新增（Added）
- `soldering_map/index.html` 新增选中器件的 **1:1 同向放大封装引脚定义图**、纯圆点网表高亮视图（`1e9b54e`）及 `v1.0.0`（Rev A）6 项交互式返修打卡清单（`eed2e6c`、`d58f2ce`）。

---

## [v2.0.1] - 2026-12-13 (`bf6a82f` / PR #2 `c18d989`)

> 对应 PCB 板面丝印：**`Rev B.2` 净版** · 目录：`v2.0/`

### 修复（Fixed）
- 移除 `Rev B.2` 顶层丝印中的旧版设计署名与日期字符，按同一版图重新生成 Gerber 顶层丝印与 `v2.0/SHA256SUMS.txt`（41 文件），其余铜层、钻孔及装配数据保持字节级一致。

---

## [v2.0.0] - 2026-12-13 (`150aa53` / PR #1 `a25b01a`)

> 对应 PCB 板面丝印：**`Rev B.2`** · 目录：`v2.0/`

### 变更与修复（Changed & Fixed）
- **拉大跨域绝缘间距**：重新走线 TTL 信号与 GND 回路，彻底删除 `R48–R53` 跨接焊盘，将正反两面同层跨域最小铜距提升至 **`1.09987 mm`**（`CN7.8 TTL_RX` 至 `CN7.7 AGND`）。
- **非金属化安装孔**：四角定位孔改为 `4 × Ø3.175 mm` NPTH，配合尼龙螺钉消除金属紧固件旁路风险。
- **稳压隔离电源**：`U37` 换用 `TRACO POWER TMR 0511`（SIP-7/8 缺 4 脚，5V/400mA 稳压）并取消预载电阻。
- **接口防护与器件优化**：取消单向 `SMBJ`（`D1–D4`），改用双向 `PESD15VL2BT,215`（`D16` RS232）、`SM712`（`D17` RS485）与 `ESDSLC5V0T2-TP`（`D15` USB）；增加 `R54 (10 kΩ)` 上拉防止 `SP485E RO` 悬空；`U24` 规范为 `VSSOP-8 (DCU0008A)`；`0603` 电阻锡膏开口重新居中。
- **机械与调试**：`CN7` 改为 `DB2ERC-3.5-10P-GN` 卧式弯针，`TP1` 增加第 5 脚 `NRST`，同步发布适配顶面 `SW4` 与 `TP1` 开窗的新版 3D 外壳（`v2.0/enclosure/`）。

---

## [v2.0.0-beta.1] - 2026-12-13 (`e32710e`)

> 历史代号：`Rev B.1`（已由 `v2.0.0` / `v2.0.1` 替代）

### 变更（Changed）
- 移除 `SW1–SW3` 串口切换拨码，三路串口改为常驻使能（共用 `CH340C`，每次仅接一种串口）；将 `SW4` 终端开关移至顶面。

---

## [v2.0.0-alpha.1] - 2026-12-13 (`9cb2cce`)

> 历史代号：`Rev B`（已由 `v2.0.0` / `v2.0.1` 替代）

### 新增（Added）
- 建立独立的第二代硬件工程目录 `v2.0/`、初版自动化电气/几何/启动校验框架（`verify.py`、`check_copper.py`、`check_layers.py`、`check_clearance.py`、`boot/`）。

---

## [v1.2.0] - 2026-12-13 (`cd636c7`)

### 新增（Added）
- 新增 `soldering_map/` 交互式 1:1 PCB 焊接位置图与 Python 3 本地持久化服务器（`server.py` 与 `systemd` 示例）。

---

## [v1.1.0] - 2026-12-09 (`aa2e29a`)

### 新增（Added）
- 新增根目录 `enclosure/`（基于 `build123d` 参数化生成的上下盖 `.STEP` / `.STL` 及装配体）与 `CANable_CANFD_BOM_已下单报价单.xlsx`。

---

## [v1.0.0] - 2026-12-08 (`88610ac`)

> 历史代号：第一版 / `Rev A`（已归档废弃）

### 新增（Added）
- 仓库初始提交：基于 `aperxman` 原版设计的二次升级版四合一隔离调试器（`SL2.1A` USB Hub + `STM32G431C8T6` + `TJA1051T/3/1J` + `CH340C` + `B0505S-1W` + `CA-IS3722HS`/`ADuM1201CRZ`），含根目录 `.eprj3` 工程、Gerber、BOM 与文档。
