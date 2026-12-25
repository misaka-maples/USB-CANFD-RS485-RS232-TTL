# USB-CANFD-RS485-RS232-TTL 全流程使用与刷机教程

> **适用对象**：拿到 **`v4.0.0 / Rev D`（最新单面顶层全功能版）** 或 **`v3.0.0 / Rev C`（双面实测基线）** 的工程师与开发者。本文覆盖**硬件上电前必检、纯 USB DFU 免探针一键烧录、四合一接口接线与 SocketCAN/串口实战、免拆壳固件升级、3D 外壳打印装配及常见故障排查**。
>
> **相关文档索引**：
> - 版本演进与防混料规则：[`../VERSIONS.md`](../VERSIONS.md)
> - 硬件说明与生产资料：[`../v4.0/README.md`](../v4.0/README.md)（`Rev D`）· [`../v3.0/README.md`](../v3.0/README.md)（`Rev C`）
> - EDA 与裸板审查报告：[`INSPECTION_v4.0.md`](INSPECTION_v4.0.md)（`Rev D`）· [`INSPECTION_v3.0.md`](INSPECTION_v3.0.md)（`Rev C`）
> - 交互式 1:1 焊接定位图：[`../soldering_map/index.html`](../soldering_map/index.html)
> - SWD 首刷与工艺级校验说明：[`../v4.0/boot/BOOT.md`](../v4.0/boot/BOOT.md) · [`../v3.0/boot/BOOT.md`](../v3.0/boot/BOOT.md)
> - 固件包与说明：[`../firmware/README.md`](../firmware/README.md) · 固件镜像：[`../firmware/dist/`](../firmware/dist/)（[`SHA256SUMS.txt`](../firmware/dist/SHA256SUMS.txt)）· 刷机工具：[`../firmware/tools/`](../firmware/tools/)
> - 3D 外壳加工与装配说明：[`../v4.0/enclosure/README.md`](../v4.0/enclosure/README.md)（`Rev D` 5 位拨码）· [`../enclosure/README.md`](../enclosure/README.md)（`Rev C / B.2` 2 位拨码）

---

## 一、适用版本与架构速览

### 1.1 版本定位与代际差异

本教程同时覆盖最新单面版 **`v4.0.0 / Rev D`** 与已实测双面版 **`v3.0.0 / Rev C`**。上电与拨码前请**务必核对板面丝印**，尤其注意两代 **`SW4` 拨码开关的 `ON` 方向完全相反**：

| 规范版本 | PCB 丝印 | 核心差异 | 固件 / 壳体兼容性 |
|---|---|---|---|
| **`v4.0.0`**（最新单面） | **`REV D`** | **100% 单面顶层 103 件（底面 0 件，`R55–R59` 移至顶面分散散热）**；`U26=SIT3088EESA`（`1/8 UL`）；`U27=CH340X`（3.3V 原生 `TNOW`）+ `U8=CA-IS3731LN`；**5 位 `SW4=DSHP05TSGET`（`ON` 朝右侧 `CN7`！第 5 位切断 485 发送）** | 共用 [`../firmware/dist/`](../firmware/dist/) 定制固件；必须使用专属外壳 [`../v4.0/enclosure/`](../v4.0/enclosure/README.md)（5 位拨码窗） |
| **`v3.0.0`**（实测通过） | `REV C` | 双面 92 件（顶 79 + 底 13，底面含 `R55–R59`）；`U26=SP485EEN` + `Q7`；`U27=CH340C` + `U24`；`U8/U35=CA-IS3721HS`；**2 位 `SW4=TDA02H0SB1R`（`ON` 朝左侧 `USB`！）** | 共用 [`../firmware/dist/`](../firmware/dist/) 定制固件；使用根目录 [`../enclosure/`](../enclosure/README.md) 外壳 |
| **`v2.0.1`**（备选） | `Rev B.2` | 主控 `STM32G431C8T6`（**64 KiB Flash**）；隔离电源 `TRACO TMR 0511`（无 `U39` 与底面 45 mA 预载）；数字隔离 `ADuM1201CRZ` / `CA-IS3722HS` | **严禁与 `Rev C/D` 混用 BOM/电源/隔离器**；`C8` 仅 64 KiB Flash，详见 [`../v2.0/README.md`](../v2.0/README.md) |
| `v1.0.0` | `Rev A` | `B0505S-1W` 非稳压、早期布局与串口拨码 | **已废弃归档**，不兼容现版外壳与新刷机流程 |

> [!WARNING]
> **`Rev D` 与 `Rev C` 的 `SW4` 拨码方向相反，操作前请先看清位数与板面 `ON` 标注！**
> - **`v4.0.0 / Rev D`（5 位 `DSHP05TSGET`）**：顶视 USB 在左、`CN7` 在右时，**向右（朝 `CN7`）为 `ON`**，向左（朝 `USB`）为 `OFF`（自上而下：`1=CAN 120Ω`, `2=485 120Ω`, `3=485A 470Ω 上拉`, `4=485B 470Ω 下拉`, **`5=485 TX 发送使能`**；被动高阻只读监听时将 `2/3/4/5` 全拨至左侧 `OFF`）。
> - **`v3.0.0 / Rev C` & `v2.0.1`（2 位 `TDA02H0SB1R`）**：顶视 USB 在左时，**向左（朝 `USB`）为 `ON`**，向右（朝 `CN7`）为 `OFF`（`1=CAN 120Ω`, `2=485 120Ω`）。

### 1.2 单 Type-C 双通道硬件架构

只需一根 USB Type-C 数据线插入 `J1`，板载 **`SL2.1A`（`1a40:0101`）** USB 2.0 Hub 会将上游 USB 同时扩展为两路设备，**CAN-FD 与串口可并发独立工作**：

1. **CAN-FD 通道 — `STM32G431CBT6`（`U5`）**
   - **空白芯片 / DFU 升级态**：USB ID 为 **`0483:df11`**（STMicroelectronics ROM DFU Bootloader）。
   - **烧录 Candlelight 固件运行态**：USB ID 为 **`1d50:606f`**（Linux 原生 `gs_usb` 驱动，注册为 SocketCAN 网卡 **`can0`**，无需额外安装内核模块）。
   - **硬件链路**：`PB8/PB9 (FDCAN1_RX/TX)` → `U35 (CA-IS3721HS)` 隔离 → `U4 (TJA1051T/3/1J)` 收发器 → `D6 (PESD1CAN)` → `CN7.1/2`。
2. **三合一串口通道 — `CH340C`（`U27`）**
   - USB ID 为 **`1a86:7523`**，在 Linux 下映射为 **`/dev/ttyUSB0`**，Windows 下映射为 **`COMx`**。
   - 经 `U8 (CA-IS3721HS)`（隔离 RS485 / RS232）与 `U24 (TXS0102DCUR)`（非隔离 3.3V TTL）复用至 `CN7`；**三路电平互斥使用**（详见第四章）。

> [!NOTE]
> **隔离边界说明**：本板正反面同层跨域最小铜距为 `1.09987 mm`（位于 `CN7.7 AGND` 与 `CN7.8 TTL_RX` 之间），属于**功能隔离**（消除地环路、保护电脑 USB 口），未做安规加强绝缘，严禁接入市电或危险高压场合。

---

## 二、首次上电前硬件三点必检

新板焊接完成或拿到首件样板时，**在插入电脑 USB 口之前，请务必完成以下三步检查**（核对贴片与极性可同步打开 [`../soldering_map/index.html`](../soldering_map/index.html)）：

1. **断电测量两地隔离电阻（防跨域短路）**
   - 万用表打到高阻档（`20 MΩ` 或自动量程），红黑表笔分别测量 **`CN7.10 (GND)`** 与 **`CN7.7 (AGND)`**。
   - **合格判据**：阻值应 **`> 10 MΩ`**（开路/兆欧级）。若出现几欧姆或蜂鸣导通，说明隔离带存在连锡或跨接错误（常见原因为 `U8`/`U35`/`U37` 脚位焊反或锡珠），**严禁上电**。
2. **拨码开关 `SW4` 预置 `OFF`**
   - **`v4.0.0 / Rev D`（5 位 `SW4`）**：将 `1`–`5` 全部拨至**左侧 `OFF`（朝 USB Type-C 方向，远离 `CN7`）**；
   - **`v3.0.0 / Rev C`（2 位 `SW4`）**：将 `1`（CAN）与 `2`（RS485）均拨至**右侧 `OFF`（远离 USB Type-C 方向）**，避免空载测试时接入不必要的终端或偏置负载。
3. **限流上电复核 `VCC / 3.3V` 与隔离侧 `A5V`**
   - 建议使用带限流（`500 mA`）的 USB 电流表或可调电源首次上电，空载总电流约 `170–180 mA`（含预载）：
     - 测量 **`TP1.1 (VCC)`** 对 **`TP1.4 / CN7.10 (GND)`**：应稳定在 **`3.25–3.35 V`**；
     - 测量隔离侧 **`A5V`**（如 `U4.3` 或 `C41` 正端）对 **`CN7.7 (AGND)`**：应稳定在 **`4.75–5.25 V`**；
     - **5 颗预载电阻必检**（**`Rev D` 位于顶面 `U20/U26` 附近分散布置；`Rev C` 位于底面**）：检查 **`R55–R58 = 470 Ω`**（4 颗）与 **`R59 = 2.2 kΩ`**（1 颗）均已焊好且无虚焊。五颗并联阻值约 `111.54 Ω`（消耗约 `44.83 mA`），用于满足励至 `IB0505S-2W`（`U37`）`≥ 40 mA` 的最小稳压负载要求；漏焊会导致 `A5V` 空载漂高。

---

## 三、空白板免 ST-LINK 纯 USB DFU 一键烧录（重点）

`v3.0.0 / Rev C` **出厂空片即可直接插 Type-C 线通过 USB DFU 完成烧录与配置**，正常情况下无需购买或焊接 ST-LINK 探针。

### 3.1 为什么不焊晶振 `X3` 也能 USB DFU？为什么要关 `PB8-BOOT0`？

1. **无外部晶振 `X3` 的 USB 时钟方案**：
   - 仓库 `revC` 默认不贴装外部晶振 `X3 / C51 / C52`。`STM32G431` 芯片内置的 **ROM DFU Bootloader** 上电后会自动启用内部 **`HSI48` + USB SOF `CRS`（时钟恢复系统）** 锁定 48 MHz USB 时钟，因此空白芯片插上 USB 即可稳定枚举出 `0483:df11`。
   - 本仓库 [`../firmware/dist/`](../firmware/dist/) 中的定制固件以 **`QUARTZ_FREQU = 0`** 编译，运行后同样采用内部 **`HSI 16 MHz → PLL 160 MHz`**（供系统与 `FDCAN1`）+ **`HSI48 / CRS`**（供 USB FS），绝不等待外部 HSE 起振。
2. **为什么烧录后必须关闭硬件 `PB8-BOOT0` 引脚触发？**
   - 在 `STM32G431`（LQFP-48）上，**45 脚 `PB8` 同时复用为 `BOOT0` 与 `FDCAN1_RX`**。
   - 本板 `PB8` 连接到数字隔离器 **`U35` (`CA-IS3721HS`) 的 3 脚 `VO2`**，而 `CA-IS3721HS`（`H` 后缀）在总线空闲/默认态输出**高电平**。
   - 若不修改 Option Bytes，每次冷上电 MCU 都会检测到 `PB8/BOOT0 = 1`，**死循环卡在 `0483:df11` DFU 模式而无法启动刚烧好的固件**！
   - 因此必须在烧录后写入 Option Bytes：**`nSWBOOT0 = 0, nBOOT0 = 1`**（即忽略外部 `PB8` 引脚电平，强制从主 Flash 启动）。

### 3.2 Linux 一键烧录（推荐 `Candlelight` 固件）

将空白板通过 Type-C 接入 Linux 主机，先确认 `lsusb` 中出现 **`0483:df11`**（STMicroelectronics STM Device in DFU Mode）。随后在**仓库根目录**执行：

```bash
# 默认仅刷写固件并关闭 BOOT0（不改系统包与 udev）；首次在新电脑上配环境可追加 --setup-system
sudo bash firmware/tools/flash_revc.sh --setup-system
```

[`../firmware/tools/flash_revc.sh`](../firmware/tools/flash_revc.sh) 会按以下步骤执行：
1. **安装 `dfu-util`**：若未安装则自动运行 `apt-get install -y dfu-util`（必要时先 `apt-get update`）。
2. **（仅传入 `--setup-system` 时）解除 `brltty` 对 `CH340` 的占用**：Ubuntu 桌面版默认预装盲文终端守护进程 `brltty`，它会劫持 `1a86:7523` 导致 `/dev/ttyUSB0` 消失；未传 `--setup-system` 时仅打印提示而不自动卸载系统包。
3. **（仅传入 `--setup-system` 时）安装 udev 免权限规则**：将 [`../firmware/tools/99-canable-revc.rules`](../firmware/tools/99-canable-revc.rules) 安装到 `/etc/udev/rules.d/99-canable-revc.rules` 并重载规则（为 `0483:df11`、`1d50:606f`、`16d0:117e` 与 `1a86:7523` 赋予 `MODE="0666", TAG+="uaccess"`）。
4. **校验固件完整性**：对照 [`../firmware/dist/SHA256SUMS.txt`](../firmware/dist/SHA256SUMS.txt) 校验 `canable_v3_revc_candlelight_hsi.bin` 的 SHA-256 摘要。
5. **单目标 DFU 校验与烧录跳转 Flash**：等待检测到唯一一台 `0483:df11 (@Internal Flash)`（若同时接入多台 DFU 设备则立即拒绝并退出，防止误刷其他板卡）后，执行：
   ```bash
   dfu-util -d 0483:df11 -c 1 -i 0 -a 0 -s 0x08000000:leave -D firmware/dist/canable_v3_revc_candlelight_hsi.bin
   ```
6. **自动禁用 `PB8-BOOT0`**：等待 2 秒让 `Candlelight` 固件枚举出 `1d50:606f`，自动调用 [`../firmware/tools/disable_boot0.py`](../firmware/tools/disable_boot0.py) 校验芯片 `McuDeviceID == 0x468`（STM32G431/G441），通过 USB Vendor 请求写入 **`nSWBOOT0 = 0, nBOOT0 = 1`** 并复读核验 `IsBootPinEnabled() == False`。

#### 常见正常现象与冷启动必验动作

> [!IMPORTANT]
> 1. **关于 `dfu-util 0.9` 的退出码 `74`**：Ubuntu 22.04 自带的 `dfu-util 0.9` 在打印 `File downloaded successfully` 之后，可能会紧接着输出一句：
>    `dfu-util: Error during download get_status`（进程退出码 `74`）。
>    这是由于 `STM32G431` 收到 `:leave` 指令后**立即软件复位跳转至主 Flash**，未等主机查询最后一次 DFU 状态即断开 DFU 枚举所致，**Firmware 实际已完整写入**。本仓库 [`../firmware/tools/flash_revc.sh`](../firmware/tools/flash_revc.sh) 已自动识别 `File downloaded successfully` + 退出码 `74` 并继续执行 `disable_boot0.py`；仅在你手动直接执行 `dfu-util` 命令遇到该提示时，才需要手动补跑一条关闭 `BOOT0` 命令：
>    ```bash
>    sudo python3 -B firmware/tools/disable_boot0.py
>    ```
> 2. **烧录完成后必须拔线冷启动**：请**拔掉 Type-C 数据线，静置 2 秒后再重新插入**，验证 MCU 不会再掉回 `0483:df11`！

冷启动重插后，在终端执行 `lsusb` 与节点检查，应**同时**看到以下 3 个 USB 设备与 2 个系统接口（且**不再出现 `0483:df11`**）：

```bash
lsusb
# 期望同时出现：
#   ID 1a40:0101 Terminus Technology Inc. Hub       (SL2.1A USB Hub)
#   ID 1d50:606f OpenMoko, Inc. Gs_usb CANable       (STM32G431 CAN-FD)
#   ID 1a86:7523 QinHeng Electronics CH340 serial    (CH340C 三合一串口)

ls -l /dev/ttyUSB*
# 期望看到：/dev/ttyUSB0

ip link show can0
# 期望看到：can0: <NOARP,ECHO> ... link/can
```

### 3.3 Windows 烧录指南（`STM32CubeProgrammer`）

若在 Windows 下对空白板烧录：

1. 安装并打开 **STM32CubeProgrammer**，右上角连接方式选择 **`USB`**（若未识别 `0483:df11`，确认已安装 STM32CubeProgrammer 自带的 STM32 Bootloader 驱动），点击 **Refresh** 选中 USB 端口后点击 **Connect**。
2. 切到左侧 **Erasing & Programming** 页面：
   - **File path**：选择 [`../firmware/dist/canable_v3_revc_candlelight_hsi.hex`](../firmware/dist/canable_v3_revc_candlelight_hsi.hex)（若选 `.bin`，Start address 填 **`0x08000000`**）；
   - 勾选 **Verify programming**，点击 **Start Programming** 等待提示成功。
3. **关键一步 — 修改 Option Bytes 禁用硬件 `BOOT0`**：
   - 切到左侧 **`OB`（Option Bytes）** → 展开 **`User Configuration`**：
     - **取消勾选 `nSWBOOT0`**（设为 **`0`**）；
     - **勾选 `nBOOT0`**（设为 **`1`**）；
   - 点击右下角 **`Apply`**，待提示 Option Bytes 写入成功后点击右上角 **Disconnect**。
4. **拔掉 Type-C 静置 2 秒后重插**，设备管理器中应出现：
   - **CAN 接口**：`Candlelight` 设备（可使用开源上位机 [**cangaroo**](https://github.com/HubertD/cangaroo) 进行 CAN / CAN-FD 收发）；
   - **串口**：`USB-SERIAL CH340 (COMx)`（需安装沁恒官网 CH340 Windows 驱动）。

### 3.4 备选 `slcan` 固件与 ST-LINK SWD 兜底说明

- **刷写 `slcan` 虚拟串口固件（可选）**：
  ```bash
  sudo bash firmware/tools/flash_revc.sh slcan
  ```
  > **提示**：`slcan` 固件本身内置 `*Boot0:Off` 与 `*Boot0:?` 串口指令（`115200 8N1`），无需先刷 `candlelight` 再绕路切换；事实上通过 `enter_dfu.py` 或 `*DFU` 进入 DFU 时固件会重新启用 `BOOT0`。刷完 `slcan` 后请直接向 `/dev/ttyACM0` 发送 `*Boot0:Off\r` 并用 `*Boot0:?\r` 确认返回 `+0\r`，再拔插 Type-C 静置 2 秒验证重启不回落 DFU。
- **ST-LINK 5 点 SWD 兜底方案**：若板子因意外操作（如误写保护、时钟配置损坏）导致无法枚举 USB DFU，可通过顶面 `TP1` 五点测试焊盘（自左至右：`1=VCC 3.3V 参考`, `2=SWDIO`, `3=SWCLK`, `4=GND`, `5=NRST`，支持 `connect under reset`）连接 ST-LINK 烧录并核验选项字节。完整工艺级操作与读回校验脚本见 [`../v3.0/boot/BOOT.md`](../v3.0/boot/BOOT.md)。

---

## 四、四合一接口接线与实战使用

### 4.1 `CN7` 10P 端子完整引脚定义

面对端子插口（或按板面丝印标注，`CN7` 1 脚位于 `-Y` 侧，10 脚位于 `+Y` 侧），所有信号名称均以**本板自身收发方向**定义：

| 引脚 | 板面信号 | 所属接口 | 电源 / 参考域 | 方向（以本板为准） | 对端设备接法 |
|---:|---|---|---|---|---|
| **1** | `CANL` | CAN / CAN-FD | 隔离侧（`A5V / AGND`） | 差分双向 | 接对端 `CANL` |
| **2** | `CANH` | CAN / CAN-FD | 隔离侧（`A5V / AGND`） | 差分双向 | 接对端 `CANH` |
| **3** | `485A` | 隔离 RS485 | 隔离侧（`A5V / AGND`） | 差分半双工 `+` | 接对端 `485A / A / +` |
| **4** | `485B` | 隔离 RS485 | 隔离侧（`A5V / AGND`） | 差分半双工 `-` | 接对端 `485B / B / -` |
| **5** | `232_RX` | 隔离 RS232 | 隔离侧（`A5V / AGND`） | **板端收（IN）** | 接对端 **`TX`**（`232_TX`） |
| **6** | `232_TX` | 隔离 RS232 | 隔离侧（`A5V / AGND`） | **板端发（OUT）** | 接对端 **`RX`**（`232_RX`） |
| **7** | `AGND` | 隔离参考地 | **隔离侧地** | 参考地 | 接 CAN / RS485 / RS232 对端地 |
| **8** | `TTL_RX` | 非隔离 3.3V TTL | **原边 USB 侧（`3.3V / GND`）** | **板端收（IN）** | 接对端 **`TX`**（仅限 3.3V） |
| **9** | `TTL_TX` | 非隔离 3.3V TTL | **原边 USB 侧（`3.3V / GND`）** | **板端发（OUT）** | 接对端 **`RX`**（仅限 3.3V） |
| **10** | `GND` | USB 原边地 | **非隔离地** | 参考地 | 仅接 3.3V TTL 对端地 |

### 4.2 两条电气红线（接线前必读）

> [!CAUTION]
> 1. **地线严格分域，严禁将 `7 (AGND)` 与 `10 (GND)` 短接！**
>    - `7 (AGND)` 只给隔离侧的 **CAN / RS485 / RS232** 提供参考地；
>    - `10 (GND)` 只给非隔离的 **3.3V TTL** 提供参考地（与电脑 USB 外壳/地直通）。
>    - 若外部将 `7` 和 `10` 连在一起，整板隔离立即失效，并可能引入强地环路电流烧毁接口。
> 2. **三路串口互斥，同一时刻只接一路！**
>    - `RS485`、`RS232`、`3.3V TTL` 共用同一颗 **`CH340C`**（顶面 `SW4` 拨码开关**只控制 CAN 和 RS485 的 `120 Ω` 终端电阻，不是串口切换开关**）。
>    - 电脑发送的数据会**同时广播到三路 TX**；三路接收则通过 `U32 / U33` 与门直接合并进 `CH340C_RX`（无仲裁）。**同一时刻只能接一种串口设备，另外两路端子必须保持悬空**（尤其是勿把暂不使用的 RS485 总线挂在端子上，以免噪声或低电平锁死当前串口接收）。
>    - **CAN 与串口互不干扰**：CAN 可以单独使用，也可以与三路串口中的**任意一路**同时工作。

### 4.3 CAN 2.0 与 CAN-FD 实战（Linux SocketCAN `can0`）

1. **安装用户态测试工具 `can-utils`（若未安装）**：
   ```bash
   sudo apt-get update && sudo apt-get install -y can-utils
   ```
2. **终端电阻开关 `SW4` 设置**：
   - **`v4.0.0 / Rev D`（5 位 `SW4`）**：PCB 顶视、USB 在左时，**`ON` 朝右侧 `CN7` 方向**（最上方拨位 `1` 控制 CAN `120 Ω` `R45`）。
   - **`v3.0.0 / Rev C`（2 位 `SW4`）**：PCB 顶视、USB 在左时，**`ON` 朝左侧 USB 方向**（下排拨位 `1` 控制 CAN `120 Ω` `R45`）。
   - **仅当本板位于 CAN 总线物理末端且该端无其他终端电阻时将拨位 `1` 拨至 `ON`**；接入已有两个终端电阻的总线中间节点时务必保持 `OFF`。
3. **配置 `can0` 速率并拉起网卡**：
   - **经典 CAN 2.0（500 kbps，采样点 80%）**：
     ```bash
     sudo ip link set can0 down
     sudo ip link set can0 type can bitrate 500000 sample-point 0.800 fd off
     sudo ip link set can0 up
     ```
   - **CAN-FD（仲裁段 500 kbps / 数据段 2 Mbps + BRS，推荐常用高速配置）**：
     ```bash
     sudo ip link set can0 down
     sudo ip link set can0 type can bitrate 500000 sample-point 0.800 dbitrate 2000000 dsample-point 0.750 fd on
     sudo ip link set can0 up
     ```
   - **CAN-FD 极限高速（仲裁段 500 kbps / 数据段 5 Mbps + BRS，本板 `TJA1051T/3/1J` 与 `CA-IS3721HS` 额定支持）**：
     ```bash
     sudo ip link set can0 down
     sudo ip link set can0 type can bitrate 500000 sample-point 0.800 dbitrate 5000000 dsample-point 0.750 fd on
     sudo ip link set can0 up
     ```
4. **抓包与发帧测试**：
   ```bash
   # 终端 1：实时监听 can0（带绝对时间戳与扩展帧/FD标记）
   candump -ta -x can0

   # 终端 2：发送经典 CAN 2.0 帧（标准 ID 0x123，8 字节以内）
   cansend can0 123#DEADBEEF

   # 终端 2：发送 CAN-FD 加速帧（##1 表示开启 FDF + BRS，最多 64 字节）
   cansend can0 123##100112233445566778899AABBCCDDEEFF
   ```

> [!TIP]
> - **单机测试 vs 双机测试**：若没有连接第二个正常工作的 CAN 节点提供显性应答（ACK），直接向外发帧会报 `No ACK` 并使控制器进入 Error Passive / Bus-Off。**手头只有一块板或接入现场 CAN 总线做自检时**，必须同时设置 **`loopback on listen-only on`** 进入静默内部回环（`FDCAN_MODE_INTERNAL_LOOPBACK`，不发 ACK 也不向外发帧；新版 `self_test.py --can` 默认即采用此模式并在结束后保持 `can0 DOWN`）。若只设 `loopback on` 而不设 `listen-only on`，控制器会走外部回环并实际向 `CANH/CANL` 发送 `0x123`/`0x321`（且 `Rev D` 的 `SW4.5` 仅闭锁 `RS-485` 发送，**不闭锁 `CAN` 发送**）。
> - **Windows 上位机**：刷 `Candlelight` 固件后可直接使用开源软件 **`cangaroo`**，选择 `Candlelight` 接口并设定与 Linux 相同的仲裁/数据波特率及采样点即可收发 CAN 2.0 / CAN-FD 帧。

### 4.4 串口三选一实战（Linux `/dev/ttyUSB0` / Windows `COMx`）

1. **3.3V 非隔离 TTL（直连 MCU / 树莓派 / 3.3V 模块）**
   - 接线：`CN7.8 (TTL_RX) ↔ 对端 TX`，`CN7.9 (TTL_TX) ↔ 对端 RX`，`CN7.10 (GND) ↔ 对端 GND`。
   - **电压约束**：板载电平转换芯片 `TXS0102DCUR`（`U24`）固定为 **`3.3 V`**。**严禁直连 5V UART 或 1.8V 器件**（接 1.8V 器件会灌流损坏对方 IO，接 5V 器件存在过压风险）。
2. **隔离 RS232（接工控屏 / 仪表的 DB9 串口）**
   - 接线：`CN7.5 (232_RX) ↔ 对端 232_TX`（标准 DB9 公头为 3 脚，母头为 2 脚，请先核对交叉），`CN7.6 (232_TX) ↔ 对端 232_RX`，`CN7.7 (AGND) ↔ 对端 SGND`（DB9 为 5 脚）。
3. **隔离 RS485（工业传感器 / PLC / 电机驱动 / 中央空调总线抓包）**
   - 接线：`CN7.3 (485A) ↔ 对端 A (+)`，`CN7.4 (485B) ↔ 对端 B (-)`，工业现场建议连接 `CN7.7 (AGND) ↔ 对端参考地` 以抑制长线共模漂移（首次被动监听未知总线可暂悬空 `AGND`）。
   - **自动方向收发**：`Rev D` 通过 `CH340X` 原生 `TNOW`（经 `CA-IS3731LN` 隔离 + `SW4.5` 发送使能开关）控制 `SIT3088EESA`；`Rev C` 通过 `Q7` 电路自动控制 `SP485EEN`，主机串口软件均无需控制 `RTS/DTR`。
   - **拨码开关 `SW4`**：
     - **`v4.0.0 / Rev D`（5 位 `SW4`，`ON` 朝右侧 `CN7`）**：拨位 `2` 控制 `120 Ω` 终端（`R40`），拨位 `3/4` 独立控制 `485A/485B` 的 `470 Ω` 上下拉偏置（`R42/R41`），**拨位 `5` 为硬件发送使能**（**被动高阻只读监听已有偏置总线如三星中央空调 `F1/F2` 时，务必将 `2/3/4/5` 全拨至左侧 `OFF`**；正常双向通信将 `5` 拨至右侧 `ON`）。
     - **`v3.0.0 / Rev C`（2 位 `SW4`，`ON` 朝左侧 `USB`）**：上排拨位 `2` 控制 `120 Ω` 终端（`R40`）；板载 `R41/R42`（`470 Ω`）常接且无硬件 TX 闭锁开关。

### 4.5 一键硬件四合一自检脚本

仓库提供了零外部复杂依赖的自检脚本 [`../firmware/tools/self_test.py`](../firmware/tools/self_test.py)（串口测试需 `pyserial`）：

```bash
# 0. 接现场总线时最安全：仅做只读 USB 枚举与同板 SL2.1A Hub 拓扑检查（支持 Candlelight 1d50:606f 与 Slcan 16d0:117e，无需 root，零总线动作）
python3 -B firmware/tools/self_test.py --usb

# 1. USB 枚举 + 默认静默检查（Linux 6.8+ gs_usb 只听模式不启动发送队列，默认执行 0 次 ip 调用并返回 PARTIAL / 退出码 2，绝不碰在线总线）
python3 -B firmware/tools/self_test.py --all

# 1b. 可选外部回环（会向 CANH/CANL 实际发出 0x123/0x321！必须先断开现场 CAN 总线且网卡处于 DOWN 状态；Rev D 的 SW4.5 不闭锁 CAN 发送！）
sudo python3 -B firmware/tools/self_test.py --can --external-loopback

# 2. 3.3V TTL 回环自检（断开现场总线后短接 CN7.8 <-> CN7.9，其余串口端子悬空）
python3 -B firmware/tools/self_test.py --uart /dev/ttyUSB0

# 3. 隔离 RS232 回环自检（拔掉 TTL 短接线，改短接 CN7.5 <-> CN7.6）
python3 -B firmware/tools/self_test.py --uart /dev/ttyUSB0
```

> 自检脚本默认仅以 `115200 bps`（8N1）发送 ASCII、全 `0x00–0xFF` 字节流与 `0x55/0xAA` 交错帧并逐字节比对（匹配 `SP3232EN-L` 规格保证 `120 kbps` / 典型 `235 kbps`）；如需对 `TTL` 做高速压力测试，可显式追加 `--high-baud`（增加 `921600 bps`）或 `--baud 921600`。完成后请拆掉短接线。

---

## 五、日后免拆壳固件升级

在已完成首次烧录并关闭 `PB8-BOOT0` 后，日后固件更新**无需拆外壳，也无需 ST-LINK**：

- **当前运行 `Candlelight` 固件（`1d50:606f`）**：
  ```bash
  sudo python3 -B firmware/tools/enter_dfu.py
  ```
  [`../firmware/tools/enter_dfu.py`](../firmware/tools/enter_dfu.py) 会打开固件升级接口（Interface 1）并自动恢复 `nSWBOOT0 = 1`。随后按终端提示**拔掉 Type-C 数据线，静置 2 秒重插**，即可重新枚举出 `0483:df11` DFU 模式；再用 `sudo bash firmware/tools/flash_revc.sh` 刷入新版固件即可。
- **当前运行 `slcan` 固件（`/dev/ttyACM0`）**：
  向虚拟串口 `/dev/ttyACM0`（波特率 `115200 8N1`）发送字符串 **`*DFU`**（加回车 `\r`），或用任意串口助手打开后发送 `*DFU`，设备将重启进入 `0483:df11` DFU 模式。

---

## 六、3D 打印外壳打印、攻丝与装配指南

> 完整 CAD 尺寸、间隙复核与重建方法请按硬件版本选择（**严禁混用 5 位与 2 位拨码上盖**）：
> - **`v4.0.0 / Rev D`（5 位 `SW4`、单面顶层 PCB）**：详见 [`../v4.0/enclosure/README.md`](../v4.0/enclosure/README.md)（外廓 **`85.4 × 54.9 × 21.4 mm`**，平齐零悬垂外壁、`0.50 mm` FDM 胶囊阴刻 `V4.0` + `SW4 ON>` 面板，支持 **`4 × PB2.6 × 12 mm` 平尾自攻螺丝免攻丝**或 `4 × M2.5 × 12 mm` 尼龙螺钉）。
> - **`v3.0.0 / Rev C` & `v2.0.1 / Rev B.2`（2 位 `SW4`、双面 PCB）**：详见 [`../enclosure/README.md`](../enclosure/README.md)（`v3.4.1` 平齐外壁版 **`85.4 × 54.9 × 21.4 mm`**，**不兼容 `v1.0.0 / Rev A`**）。

1. **耗材与打印朝向**
   - 必须使用 **PETG、PLA 或 ABS 等非导电绝缘材料**（严禁金属打印或含碳纤导电耗材）。
   - **切片朝向**：下载 [`../enclosure/USB_CANFD_RS485_RS232_TTL_Bottom.stl`](../enclosure/USB_CANFD_RS485_RS232_TTL_Bottom.stl) 与 [`../enclosure/USB_CANFD_RS485_RS232_TTL_Top.stl`](../enclosure/USB_CANFD_RS485_RS232_TTL_Top.stl) 按 1:1 打印；**底壳外底朝打印平台**，**上盖翻转使外顶阴刻凹字面（`0.40 mm` 深 `DejaVu Sans Bold` 凹槽）朝打印平台**，无需支撑（先试打一套检查 Type-C 与 `CN7` 贴合公差，勿整体缩放）。
2. **上盖柱孔攻丝（模型未预建螺纹）**
   - 上盖四角共有 4 个名义底孔 **`Ø2.05 × 8.5 mm` 盲孔**。打印后请用 **`M2.5 × 0.45` 盲孔丝锥**配合限深标志小心攻丝，有效牙深需覆盖约 **`6.0 mm`**，完成后彻底吹净塑料碎屑。
3. **PCBA 修脚与装前清理**
   - 断电核对焊点后，将插件 **`CN7` 与 `U37` 底面突出的焊脚修剪至距板底 `≤ 2.5 mm`**（在保证焊点饱满的前提下，留出壳底 **`0.60 mm`** 净空，底面贴片最小净空 `1.40 mm`）。
   - 检查 PCB 四角 `Ø3.175 mm` 非金属化安装孔无异物；**撕除 `SW4` 拨码开关顶面的防尘保护膜**。
4. **合盖紧固与散热禁忌**
   - 先将左侧 `J1` Type-C 口与右侧 `CN7` 端子对准底壳侧槽，竖直落入底壳 4 根支柱；盖上上盖，用 **4 颗 `M2.5 × 12 mm` 尼龙盘头螺钉**（头径 `≤ 5.0 mm`、头高 `≤ 2.1 mm`）对角轻力锁紧即可，切勿强拧或拉弯 PCB。
   - **两大禁忌**：**严禁使用金属螺钉**（避免破坏绝缘/划伤边沿）；**严禁在 PCB 底面与底壳之间填塞海绵或导热泡棉**（底面 `R55–R59` 持续消耗约 `0.224 W` 且顶底支柱余量仅约 `0.10 mm`，填塞泡棉会导致顶弯 PCB 并阻碍局部散热）。

---

## 七、常见问题排查速查表（FAQ）

| 现象 | 根本原因 | 排查与解决方法 |
|---|---|---|
| **每次拔插 Type-C 都掉回 `0483:df11` DFU，无法启动固件** | `PB8` 兼任 `BOOT0` 且被 `U35 (CA-IS3721HS)` 默认拉高，Option Bytes 仍为出厂默认 `nSWBOOT0=1` | 刷写 `Candlelight` 后立即运行 `sudo python3 -B firmware/tools/disable_boot0.py`（或用 STM32CubeProgrammer 将 `nSWBOOT0` 设 `0`、`nBOOT0` 设 `1` 并 `Apply`），然后拔插静置 2 秒复测 |
| **`lsusb` 能看到 `1a86:7523` (CH340C)，但系统里没有 `/dev/ttyUSB0`** | Ubuntu 预装的 `brltty` 服务劫持了 CH340 串口设备 | 运行 `sudo apt-get remove -y brltty`（`flash_revc.sh` 已自动处理），然后重新拔插 USB |
| **运行 `Candlelight.py` 报 `undefined symbol: libusb_get_device_string` 或要求 `libusb 1.0.30`** | Ubuntu 22.04 默认 `libusb-1.0-0` 版本为 `1.0.25`，低于 Elmue 上游示例要求 | 直接使用本仓库 `firmware/tools/disable_boot0.py` 与 `enter_dfu.py`（已内置 `libusb < 1.0.30` 兼容垫片，无需升级系统库） |
| **串口完全无响应、收不到回环或接收乱码** | ① 未遵守串口互斥（另一路 RS485/232/TTL 接了设备拉低了与门输入）；② `RX/TX` 接反；③ TTL 误接了 `CN7.7 (AGND)` 而非 `CN7.10 (GND)` | 拔掉另外两路串口上的所有导线（包括闲置 485 总线）；核对 `RX↔TX` 交叉及地线分域（TTL 用 `10 GND`，232/485 用 `7 AGND`） |
| **CAN 发不出帧、`candump` 无输出或网卡进入 `BUS-OFF`** | ① 总线上没有第二个开启 ACK 的正常 CAN 节点；② `can0` 未配置 `fd on` / 采样点与对端不一致；③ `CANH/CANL` 接反或末端缺失 `120 Ω` 终端 | 接现场总线只做枚举请用 `self_test.py --usb`；单机自测必须同时设 **`loopback on listen-only on`**（仅设 `loopback on` 会触发外部回环并向 `CANH/CANL` 发帧；注意 Linux 6.8 `gs_usb` 在只听模式下会跳过启动发送队列，完整收发验收请断开现场总线后用 `--can --external-loopback` 或双节点）；双机互联核对 `CANH-CANH`/`CANL-CANL`、相同仲裁/数据速率及 `SW4.1` 终端设置；`BUS-OFF` 后执行 `ip link set can0 down && ip link set can0 up` 恢复 |
| **`dfu-util` 报 `Error during download get_status`（退出码 `74`）** | `dfu-util 0.9` 下使用 `:leave` 后，`STM32G431` 立即复位跳入 Flash 执行，导致最后一次状态查询超时 | 只要上方已打印 **`File downloaded successfully`** 即表示写入成功；`flash_revc.sh` 已自动识别并继续关闭 `BOOT0`。若是手动执行 `dfu-util`，随后补跑 `sudo python3 -B firmware/tools/disable_boot0.py` 后拔插静置 2 秒即可 |
