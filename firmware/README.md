# USB-CANFD-RS485-RS232-TTL（`v3.0.0 / Rev C`）无晶振版 CAN-FD 固件与上板工具包

本目录（`firmware/`）为 **USB-CANFD-RS485-RS232-TTL `v3.0.0`（PCB 丝印 `REV C`，`v3.0/`）** 提供无外部晶振（内部 `HSI/HSI48 + CRS`）定制固件、Linux 一键 DFU 烧录、选项字节 `BOOT0` 禁用与硬件四合一自检工具。

> 上游固件基线：[`Elmue/CANable-2.5-firmware-Slcan-and-Candlelight`](https://github.com/Elmue/CANable-2.5-firmware-Slcan-and-Candlelight)（Commit `c61f1bd8384840e339d9176ef1c124ddc2dadccc`）。

---

## 一、目录结构

| 路径 | 用途说明 |
|---|---|
| `firmware/dist/` | 预编译可直接烧录的 `Candlelight`（SocketCAN `gs_usb`）与 `Slcan`（虚拟串口）固件（`.bin` / `.hex`）及 `SHA256SUMS.txt` |
| `firmware/tools/` | Linux 烧录、DFU 切换、选项字节设置与硬件自检脚本：<br>• `flash_revc.sh`：一键安装依赖、移除抢占串口的 `brltty`、配置 udev、校验 SHA-256、DFU 刷写并关闭硬件 `BOOT0`<br>• `disable_boot0.py`：写入并复读确认 `nSWBOOT0=0, nBOOT0=1`（含 `libusb 1.0.25` 兼容垫片）<br>• `enter_dfu.py`：通过 USB Firmware Update 接口令已禁 `BOOT0` 的板卡重进 ROM DFU（`0483:df11`）<br>• `self_test.py`：USB 枚举、`can0` CAN 2.0 / 64B CAN-FD BRS 内部回环与 `CN7` 串口回环自检<br>• `99-canable-revc.rules`：`0483:df11` 与 `1d50:606f` 免 root 访问 udev 规则 |
| `firmware/python_lib/` | 上游 ElmüSoft `Candlelight` Python 协议驱动库（`Candlelight.py`、`OsLibrary_Linux.py` 等，供 `disable_boot0.py` / `enter_dfu.py` 调用） |
| `firmware/src_overlay/` | 从上游源码 100% 复现编译本版固件的最小补丁与脚本：`CANableRevC.patch`、`Make_G431_Candle_CANableRevC`、`Make_G431_Slcan_CANableRevC`、`build_from_source.sh` |

---

## 二、硬件时钟与引脚参数（`CANableRevC`）

由于 `v3.0.0 / Rev C` 默认不焊接外部晶振 `X3` 与 `C51/C52`（见 `v3.0/fab/Not_fitted.csv`），固件在 `Firmware/settings.h` 中新增 `#if defined(CANableRevC)` 目标并按无晶振方案配置：

| 参数 | 配置值 | 硬件对应关系与说明 |
|---|---|---|
| MCU | `STM32G431CBT6`（128 KiB Flash / 32 KiB RAM） | 类别 ID `0x468`；向量表起始 `0x08000000` |
| 外部晶振开关 | **`QUARTZ_FREQU = 0`**（`HSE_VALUE = 0`） | 完全不启用 `HSE`，避免因未焊 `X3` 导致起振死等 |
| 系统与 FDCAN 时钟 | **`HSI 16 MHz` → PLL `160 MHz`** | `PLLM=1, PLLN=20, PLLQ=DIV2, PLLR=DIV2`；`HCLK=160 MHz`, `PCLK1/2=80 MHz` |
| USB 48 MHz 时钟 | **`HSI48` + USB SOF `CRS` 自动校准** | 通过 USB 帧起始（SOF）实时校准内部 48 MHz 振荡器 |
| `FDCAN1` 引脚 | **`PB8` (`RX`, `AF9`) / `PB9` (`TX`, `AF9`)** | 经 `U35`（`CA-IS3721HS`）隔离后接 `U4`（`TJA1051T/3/1J`） |
| 状态指示灯 | **`PA0` (`LED10 TX`) / `PA15` (`LED11 RX`)** | 低电平点亮，与 `revC` 原理图一致 |
| `BOOT0` 保护 | **`ALLOW_DISABLE_BOOT0 = 1`** | `PB8` 由隔离器空闲拉高；烧录后设 `nSWBOOT0=0, nBOOT0=1` 防止冷启动卡进 DFU |
| 最高数据波特率 | **`MAX_CAN_BAUDRATE = 5`**（`5 Mbaud`） | 匹配 `TJA1051T/3/1J` 与 `CA-IS3721HS` 额定速率 |
| 适配器名称 / 版本 | `"CANable v3.0 RevC"` / `0x261213` | 与 `python_lib/` 上位机协议版本校验兼容 |

---

## 三、预编译产物 SHA-256 与离线校验

| 固件文件 | 适用场景 | 大小 | SHA-256 |
|---|---|---:|---|
| `firmware/dist/canable_v3_revc_candlelight_hsi.bin` | **推荐**：Linux 原生 SocketCAN `can0`（`gs_usb`，支持 CAN 2.0 + CAN-FD/BRS） | `41,816` B | `079d7ef7d06c8d1a777af37a9afd8dcc2e662b499c6d7de4e32e69273e2dbbb6` |
| `firmware/dist/canable_v3_revc_slcan_hsi.bin` | 备选：USB CDC 虚拟串口 `slcan` 协议 | `42,220` B | `fbc96abe14be6eb268fb4c4c0ee5aa56cfa670b3e83a16dc4666af0bed116fe7` |

（同目录另附对应 `.hex` 镜像，用于 `STM32CubeProgrammer` / SWD 烧录。）

校验散列与向量表基线：

```bash
(cd firmware/dist && sha256sum -c SHA256SUMS.txt)

python3 -B v3.0/boot/check_boot.py \
  --image firmware/dist/canable_v3_revc_candlelight_hsi.bin \
  --sha256 079d7ef7d06c8d1a777af37a9afd8dcc2e662b499c6d7de4e32e69273e2dbbb6
```

---

## 四、一键烧录与硬件自检

> 烧录前请确认已通过万用表静态核对：`AGND` 与 `GND` 绝缘、`A5V` 在 `4.75–5.25 V` 内，且空白板插入 Type-C 后 `lsusb` 可见 `0483:df11`（STM32 ROM DFU）。

### 1. 一键烧录（推荐 `candlelight`）

```bash
sudo bash firmware/tools/flash_revc.sh
```

脚本将自动完成 `dfu-util` 检查/安装、卸载抢占 `CH340C` 的 `brltty`、安装 `99-canable-revc.rules`、校验 `SHA256SUMS.txt`、执行 `dfu-util -s 0x08000000:leave` 刷写，并自动运行 `disable_boot0.py` 写入 **`nSWBOOT0 = 0, nBOOT0 = 1`**。

完成后**拔掉 Type-C 线静置 2 秒再重新插入**，确认不再回落 `0483:df11`。

*(若需刷 `slcan` 版：建议先按上法刷一遍 `candlelight` 完成 `BOOT0` 禁用，再运行 `enter_dfu.py` 切回 DFU 后执行 `sudo bash firmware/tools/flash_revc.sh slcan`。)*

### 2. 硬件四合一自检

```bash
# USB 枚举（SL2.1A / CH340C / Candlelight）+ can0 CAN 2.0 (8B) & CAN-FD+BRS (64B) 内部回环
sudo python3 -B firmware/tools/self_test.py --all

# 3.3V TTL 串口回环测试（短接 CN7.8 <-> CN7.9，其余串口悬空）
python3 -B firmware/tools/self_test.py --uart /dev/ttyUSB0

# 隔离 RS232 串口回环测试（移除 TTL 短接线，改短接 CN7.5 <-> CN7.6）
python3 -B firmware/tools/self_test.py --uart /dev/ttyUSB0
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
