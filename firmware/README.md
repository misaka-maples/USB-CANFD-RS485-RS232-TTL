# USB-CANFD-RS485-RS232-TTL（`v3.0.0 / Rev C` & `v4.0.0 / Rev D`）无晶振版 CAN-FD 固件与上板工具包

本目录（`firmware/`）为 **USB-CANFD-RS485-RS232-TTL `v3.0.0 / Rev C` 与 `v4.0.0 / Rev D`** 提供无外部晶振（内部 `HSI/HSI48 + CRS`）定制固件、Linux 一键 DFU 烧录、选项字节 `BOOT0` 禁用与硬件四合一自检工具。

> 上游固件基线：[`Elmue/CANable-2.5-firmware-Slcan-and-Candlelight`](https://github.com/Elmue/CANable-2.5-firmware-Slcan-and-Candlelight)（Commit `c61f1bd8384840e339d9176ef1c124ddc2dadccc`）。

---

## 一、目录结构

| 路径 | 用途说明 |
|---|---|
| `firmware/dist/` | 预编译可直接烧录的 `Candlelight`（SocketCAN `gs_usb`）与 `Slcan`（虚拟串口）固件（`.bin` / `.hex`）及 `SHA256SUMS.txt` |
| `firmware/tools/` | Linux 烧录、DFU 切换、选项字节设置与硬件自检脚本：<br>• `flash_revc.sh`：安装 `dfu-util`、校验 SHA-256、多台 `0483:df11` DFU 防误刷保护、DFU 刷写并关闭硬件 `BOOT0`（传入 `--setup-system` 时才卸载 `brltty` 并安装 udev 规则）<br>• `disable_boot0.py`：写入并复读确认 `nSWBOOT0=0, nBOOT0=1`（含 `libusb 1.0.25` 兼容垫片与多板拒绝保护）<br>• `enter_dfu.py`：通过 USB Firmware Update 接口令已禁 `BOOT0` 的板卡重进 ROM DFU（`0483:df11`，含多板拒绝保护）<br>• `self_test.py`：只读 USB 枚举（`--usb`，支持 `--iface`、`16d0:117e` Slcan `/dev/ttyACM*` 识别及 sysfs 同板 `SL2.1A` Hub 拓扑校验）、`gs_usb` 驱动校验、可选主动 `--external-loopback`（`MSG_DONTROUTE` 回显过滤）与 `CN7` 串口回环自检（默认 `115200 bps`，可选 `--high-baud` 加测 `921600`）<br>• `99-canable-revc.rules`：`0483:df11`、`1d50:606f`、`16d0:117e`（Slcan）与 `1a86:7523` 免 root 访问 udev 规则 |
| `firmware/python_lib/` | 上游 ElmüSoft `Candlelight` Python 协议驱动库（`Candlelight.py`、`OsLibrary_Linux.py` 等，供 `disable_boot0.py` / `enter_dfu.py` 调用） |
| `firmware/src_overlay/` | 从上游源码 100% 复现编译本版固件的最小补丁与脚本：`CANableRevC.patch`、`Make_G431_Candle_CANableRevC`、`Make_G431_Slcan_CANableRevC`、`build_from_source.sh` |

---

## 二、硬件时钟与引脚参数（`CANableRevC`）

由于 `v3.0.0 / Rev C` 默认不焊接外部晶振 `X3` 与 `C51/C52`（见 `v3.0/fab/Not_fitted.csv`），固件在 `Firmware/settings.h` 中新增 `#if defined(CANableRevC)` 目标并按无晶振方案配置：

| 参数 | 配置值 | 硬件对应关系与说明 |
|---|---|---|
| MCU | `STM32G431CBT6`（128 KiB Flash / 32 KiB RAM） | 类别 ID `0x468`；向量表起始 `0x08000000` |
| 外部晶振开关 | **`QUARTZ_FREQU = 0`**（`HSE_VALUE = 0`） | 完全不启用 `HSE`，避免因未焊 `X3` 导致起振死等 |
| 系统与 FDCAN 时钟 | **`HSI 16 MHz` → PLL `160 MHz`** | `PLLM=1, PLLN=20, PLLQ=DIV2, PLLR=DIV2`；`HCLK=160 MHz`, **`PCLK1=160 MHz`**（`APB1=DIV1`，满足 ST RM0440 `fdcan_tq_ck ≤ fdcan_pclk` 约束；`TIM2` 自动切换为 `1×` 倍频仍为 `160 MHz`）, `PCLK2=80 MHz` |
| USB 48 MHz 时钟 | **`HSI48` + USB SOF `CRS` 自动校准** | 先调用 `__HAL_RCC_CRS_CLK_ENABLE()` 再配置 `CRS`，初值设为 `RCC_CRS_HSI48CALIBRATION_DEFAULT`（`64` / `0x40`）；通过 USB 帧起始（SOF）实时校准内部 48 MHz 振荡器 |
| `FDCAN1` 引脚 | **`PB8` (`RX`, `AF9`) / `PB9` (`TX`, `AF9`)** | 经 `U35`（`CA-IS3721HS`）隔离后接 `U4`（`TJA1051T/3/1J`） |
| 状态指示灯 | **`PA0` (`LED10 TX`) / `PA15` (`LED11 RX`)** | 低电平点亮，与 `revC` 原理图一致 |
| `BOOT0` 保护 | **`ALLOW_DISABLE_BOOT0 = 1`** | `PB8` 由隔离器空闲拉高；烧录后设 `nSWBOOT0=0, nBOOT0=1` 防止冷启动卡进 DFU |
| 最高数据波特率 | **`MAX_CAN_BAUDRATE = 5`**（`5 Mbaud`） | 匹配 `TJA1051T/3/1J` 与 `CA-IS3721HS` 额定速率 |
| 适配器名称 / 版本 | `"CANable v3.0 RevC"` / `0x261213` | 与 `python_lib/` 上位机协议版本校验兼容 |

---

## 三、预编译产物 SHA-256 与离线校验

| 固件文件 | 适用场景 | 大小 | SHA-256 |
|---|---|---:|---|
| `firmware/dist/canable_v3_revc_candlelight_hsi.bin` | **推荐**：Linux 原生 SocketCAN `can0`（`gs_usb`，支持 CAN 2.0 + CAN-FD/BRS，已修 `PCLK1=160 MHz` + `CRS` 使能与初值 `64` + 禁用启动 `OPT_BOR_Level4`） | `41,832` B | `06e67afa19dbdb8afeb9d3ff814a8b36489719a68f9cebf8c657b8bb70697f35` |
| `firmware/dist/canable_v3_revc_slcan_hsi.bin` | 备选：USB CDC 虚拟串口 `slcan` 协议（已修 `PCLK1=160 MHz` + `CRS` 使能与初值 `64` + 禁用启动 `OPT_BOR_Level4`） | `42,236` B | `ff0673aee4f2749f37162e0a190e3e7d7ae7bce9c6dc00f726009befa3c21cac` |

（同目录另附对应 `.hex` 镜像，用于 `STM32CubeProgrammer` / SWD 烧录。）

校验散列与向量表基线：

```bash
(cd firmware/dist && sha256sum -c SHA256SUMS.txt)

python3 -B v4.0/boot/check_boot.py \
  --image firmware/dist/canable_v3_revc_candlelight_hsi.bin \
  --sha256 06e67afa19dbdb8afeb9d3ff814a8b36489719a68f9cebf8c657b8bb70697f35
```

---

## 四、一键烧录与硬件自检

> 烧录前请确认已通过万用表静态核对：`AGND` 与 `GND` 绝缘、`A5V` 在 `4.75–5.25 V` 内，且空白板插入 Type-C 后 `lsusb` 可见 `0483:df11`（STM32 ROM DFU）。

### 1. 一键烧录（推荐 `candlelight`）

```bash
sudo bash firmware/tools/flash_revc.sh
```

脚本默认完成 `dfu-util` 检查/安装、校验 `SHA256SUMS.txt`、执行 `dfu-util -s 0x08000000:leave` 刷写，并在 `candlelight` 模式下自动运行 `disable_boot0.py` 写入 **`nSWBOOT0 = 0, nBOOT0 = 1`**（如需同时移除抢占 `CH340` 的 `brltty` 并安装 `99-canable-revc.rules`，请显式传入 `--setup-system`）。

完成后**拔掉 Type-C 线静置 2 秒再重新插入**，确认不再回落 `0483:df11`。

*(若刷 `slcan` 版：无需先刷 `candlelight` 再切换，因为 `*DFU` 或 `enter_dfu.py` 进入 DFU 时固件会重新启用 `BOOT0`。刷完 `slcan` 后直接向 `/dev/ttyACM*`（`115200 8N1`）发送 `*Boot0:Off\r`，再用 `*Boot0:?\r` 确认返回 `+0\r`，随后完全断电重插并在首件上用 SWD 确认 `nSWBOOT0 = 0, nBOOT0 = 1`。)*

### 2. 硬件四合一自检

```bash
# 仅只读检查 USB 枚举（SL2.1A / CH340C/X / Candlelight 或 Slcan），无需 root、零总线动作
python3 -B firmware/tools/self_test.py --usb --iface can0

# 综合自检（非管理员或静默模式下跳过主动 CAN TX 时返回 PARTIAL / 退出码 2）
sudo python3 -B firmware/tools/self_test.py --all

# 可选：主动外部回环（会向 CANH/CANL 发出 0x123 / 0x321！接入现场 CAN 总线前严禁运行；
# 仅绑定 gs_usb 驱动时才允许操作；注意 Rev D 的 SW4.5 仅切断 RS-485 发送，不切断 CAN 发送）
sudo python3 -B firmware/tools/self_test.py --can --external-loopback

# 串口回环测试（默认 115200 bps，适配 RS232；断开现场总线后短接 CN7.5<->CN7.6 或 CN7.8<->CN7.9）
python3 -B firmware/tools/self_test.py --uart /dev/ttyUSB0

# 3.3V TTL 高速压力测试（追加 921600 bps，仅限 TTL）
python3 -B firmware/tools/self_test.py --uart /dev/ttyUSB0 --high-baud
```

### 3. 日后重进 DFU 升级固件

由于硬件 `PB8-BOOT0` 触发已禁用，后续无需焊 SWD 探针，直接通过 USB 切换：

```bash
sudo python3 -B firmware/tools/enter_dfu.py
```

按提示拔插 Type-C 后即可重新枚举 `0483:df11`（`slcan` 固件可在 `115200 8N1` 串口发送 `*DFU`）。

---

## 五、从源码复现构建

```bash
# 方式 A：使用系统已安装的 arm-none-eabi-gcc 自动拉取上游源码并构建
bash firmware/src_overlay/build_from_source.sh

# 方式 B：使用自定义解包工具链目录或已有本地源码目录
ARM_TOOLCHAIN_ROOT=/path/to/arm-toolchain \
  bash firmware/src_overlay/build_from_source.sh --src /path/to/canable-src --out firmware/dist
```

---

## 六、实机验证记录（2026-12-21）

- **测试对象**：`CANable v3.0.0 / Rev C` 首件样板（无 `X3/C51/C52` 外部晶振）
- **验证状态**：**2026-12-21 通过**
  - DFU 刷写 `canable_v3_revc_candlelight_hsi.bin` 并自动禁用硬件 `BOOT0`（`nSWBOOT0=0, nBOOT0=1`）成功，冷插拔后稳定枚举：
    - `1a40:0101`（`SL2.1A` USB 2.0 Hub）
    - `1a86:7523`（`CH340C` → `/dev/ttyUSB0`）
    - `1d50:606f`（`Candlelight gs_usb` → `can0`），且 `0483:df11` 未复现
  - 通过实机 **External Loopback** 测试：`500k / 2M` 与 `500k / 5M` CAN-FD BRS（64B 载荷，实测收发器芯片延迟 `12 ns`，`ERR=0`）；
  - 板端四合一外部实测（**CAN 2.0 / CAN-FD、3.3V TTL、隔离 RS232、隔离 RS485**）全部由首件测试确认通过。

---

## 七、开源许可声明

- `firmware/python_lib/` 源自 [`Elmue/CANable-2.5-firmware-Slcan-and-Candlelight`](https://github.com/Elmue/CANable-2.5-firmware-Slcan-and-Candlelight) 的 `SampleApplication Python/Source`，遵循 **BSD 3-Clause License**（Copyright CANable 2.5 - ElmüSoft - 2026）。
- `firmware/src_overlay/` 中的 `CANableRevC` 板级补丁与构建脚本亦遵循上游对应开源协议。
