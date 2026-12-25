# U5 首件烧录、断电复测与放行条件（Rev D / v4.0.0）

**仅适用：STM32G431CBT6、128 KiB、空白首件、单一主 Flash 直接启动镜像。**
本文和脚本不含可投产固件。脚本只读本地文件；自动化测试使用模拟数据，未使用真实芯片、烧录器或 CLI 输出。确认固件、完成实机验证后才可放行。本工装使用五点 SWD，不适用于四点焊盘。Rev B.2 的 C8（64 KiB）须使用原版工艺和脚本，严禁混用。

## 为什么必须检查选项字节

U5.45 **PB8/BOOT0** 是 CAN_RX，由 U35.3（CA-IS3721HS 的 VO2）驱动。接收路径为 U35.6 VI2 → U35.3 VO2 → U5.45 PB8；发送路径为 U5.46 PB9 → U35.2 VI1 → U35.7 VO1。不可按旧版隔离器的引脚方向接线。

若启动选择受 PB8 控制，复位时接收线的状态会改变启动路径，不能假定空闲时总会启动用户程序。不要把它硬拉到地，不要靠外接 CAN 设备维持电平。

本工装要求 **nSWBOOT0=0、nBOOT0=1**，即 `(FLASH_OPTR & 0x0C000000) == 0x08000000`。前者为位 26，后者为位 27；此时 PB8 不参与启动选择，nBOOT1 保持原值。该式是**读回判据，不是写入值**。不采用 BOOT_LOCK 锁定作为替代方案。引导选择不等于存在有效固件，空片或损坏向量仍须拦截。

依据：[ST RM0440 §2.6 表 5](https://www.st.com/resource/en/reference_manual/dm00355726-stm32g4-series-advanced-armbased-32bit-mcus-stmicroelectronics.pdf#page=91)、[G431 CMSIS 寄存器定义](https://github.com/STMicroelectronics/cmsis-device-g4/blob/master/Include/stm32g431xx.h)、[川土微 CA-IS3721HS 管脚与方向](https://e.chipanalog.com/Public/Uploads/uploadfile/files/20240611/CAIS372xdatasheetVersion1.06en.pdf#page=4)。

## 固件提交要求

- 使用 STM32G431xx 启动文件、Cortex-M4F 目标和 **CB** 链接脚本。向量表起点 `0x08000000`，Flash 上界 `0x08020000`（不含）；按 G431 的 SRAM/CCM 映射检查堆栈、DMA 缓冲区和链接映射。禁止把为 C8、F042 或非零偏移 bootloader 生成的包直接套用。发布物含源码提交、工具链与配置、ELF/MAP、原始 BIN、签核 SHA-256、USB 身份和版本、验证过的 CAN 位时序。
- X3/C51/C52 默认不装。固件不得等待 HSE 起振；按内部 HSI16/PLL 方案配置系统与 FDCAN 时钟（`APB1=HCLK/1=160 MHz`，满足 RM0440 `fdcan_tq_ck ≤ fdcan_pclk`），USB FS 使用 HSI48 + CRS/USB SOF，实测挂起恢复和重连。**CRS 校准 HSI48 不等于校准 FDCAN 时钟**；按目标线缆、温度、电压、仲裁/数据速率及隔离器延迟，重新核算并实测采样点、容差与 BRS。未经验证不宣称速率上限。
- PB8/PB9 = FDCAN1_RX/TX（AF9）；PA11/PA12 = USB DM/DP（板上网名 CAN_DM/CAN_DP，并非 CAN 总线）；PA0、PA15 分别驱动 LED10 TX、LED11 RX，低有效。保留 PA13/PA14 SWD 和 NRST。本仓 `CANableRevC` 定制固件已禁用启动时主动调用 `OPT_BOR_Level4`（不再在启动时默默改写 `BOR_LEV`）。首件工装通过 `STM32CubeProgrammer` **仅修改 `nSWBOOT0` 与 `nBOOT0`**（不改动 `nBOOT1`、`BOR_LEV` 或保护区）；若使用固件内建的 `Candlelight`/`Slcan` USB/串口选项字节命令，注意其仍会额外写入 `nBOOT1 = 1`（与出厂默认值一致），故首件读回须保留完整 `-ob displ` 逐字段比对。上电初始化及异常复位不得持续驱动 CAN 显性。

参考：[ST STM32G431CB 产品页](https://www.st.com/en/microcontrollers-microprocessors/stm32g431cb.html)、[DS12589 管脚与复用](https://www.st.com/resource/en/datasheet/stm32g431cb.pdf#page=45)、[RM0440 时钟章节](https://www.st.com/resource/en/reference_manual/dm00355726-stm32g4-series-advanced-armbased-32bit-mcus-stmicroelectronics.pdf#page=278)。

## 工装与准备

断电按 PCB 顶层坐标定位，五点同排 **Y = −19.05 mm**，间距 2.54 mm；核对本版 IPC 文件和实物方向，不按底视图镜像接线。

| TP1 | X (mm) | 网络 | 接到 SWD 探针 |
|---|---:|---|---|
| 1 | 11.43 | VCC（U17.5，3.3 V） | VTref 感测，不是探针供电输出 |
| 2 | 13.97 | SWDIO（U5.37） | SWDIO |
| 3 | 16.51 | SWCLK（U5.38） | SWCLK |
| 4 | 19.05 | GND | USB 侧 GND，不是 AGND |
| 5 | 21.59 | NRST（U5.7、R18.1、C28.1） | NRST，支持 connect under reset |

先断开外部总线，检查无短路、无跨域连接、探针未错位；单路限流供电，确认 3.3 V、NRST 释放电平和探针参考电压。记录板号、芯片丝印、板版次、探针序列号、CLI 版本。每块板使用新建的空记录目录，禁止沿用上次读回。只连一块目标板。以下命令为**工位操作说明，不是本次执行记录**；CLI 语法见 [ST STM32CubeProgrammer 命令行手册](https://dev.st.com/stm32cube-docs/prog/2.24.0/en/docs/markup/CubeProg_Command_Lines.html)。

## 首件操作顺序

以下为 PowerShell 7 示例。将脚本和批准的 `app.bin` 放入本板记录目录，`$sha` 从经批准的发布清单独立取得。每步单独执行：检查工具退出码、输出和探针连接，**任一步非零、警告、报错、读数异常或身份不符即停**，保留现场，不自动解锁、降 RDP、全擦或重试。

**1．只读预检。** 使用英文 CLI。先确认芯片丝印、类别 ID 0x468、128 KiB 容量（类别 ID 不能唯一识别型号），RDP=0xAA、NRST_MODE=3、BOOT_LOCK=0；确认无意外写保护、无客户数据。保留完整 OB 及两个寄存器的原始输出，记录 OPTR 为 `$before`。如果不是空白首件，停止，另走备份与返修评审。

```powershell
$ErrorActionPreference = 'Stop'
$cli = 'STM32_Programmer_CLI'
$link = @('-c','port=SWD','mode=UR','reset=HWrst','freq=1000')
function Capture([string]$name,[string[]]$cmd) {
    if (Test-Path -LiteralPath $name) { throw "record exists: $name" }
    & $cli @link @cmd 2>&1 | Tee-Object -FilePath $name
    if ($LASTEXITCODE -ne 0) { throw "CubeProgrammer failed: $LASTEXITCODE" }
}
$sha = Read-Host 'Approved SHA-256'
python -B check_boot.py --image app.bin --sha256 $sha
if ($LASTEXITCODE -ne 0) { throw 'reject image' }
Capture 'pre-ob.txt' @('-ob','displ')
Capture 'pre-optr.txt' @('-r32','0x40022020','4')
Capture 'pre-sec1r.txt' @('-r32','0x40022070','4')
Capture 'pre-upload.txt' @('--upload','0x08000000','131072','blank.bin')
$before = Read-Host 'Pre OPTR word (0x + 8 hex digits)'
$preSec = Read-Host 'Pre SEC1R word (0x + 8 hex digits)'
$evidence = @('--before-ob-log','pre-ob.txt','--before-optr',$before,'--before-sec1r',$preSec,
              '--blank','blank.bin','--image','app.bin','--sha256',$sha)
python -B check_boot.py --preflight @evidence
if ($LASTEXITCODE -ne 0) { throw 'reject preflight; do not program' }
```

只有收到 **PREFLIGHT OK**，确认同一新板的 128 KiB 主 Flash 读回恰为全 FF，且各保护配置人工复核无异常，才能继续。全 FF 不证明从未使用，不能用这套流程给有客户数据的产品做返修。以下步骤须留在同一 PowerShell 窗口，不换板、不换镜像、不换记录目录。

**2．经首件授权后才写入。** 只对空白 CB 写入已批准的 BIN 并立即使用 `-v` 验证。确认工具报告验证成功后，再由工艺员复核并只修改两个启动字段；如果已满足则跳过第二条。不要整字覆盖 OPTR，也不要修改 nBOOT1、RDP、NRST_MODE、保护区或锁定位。*(若后续在 `Slcan` 下用串口命令配置，可发送 `*Boot0:Off\r` 并以 `*Boot0:?\r` 核验返回 `+0\r`；但注意通过 `*DFU` 或 `enter_dfu.py` 进 DFU 会重新启用 `BOOT0`，且固件内建命令会同时写 `nBOOT1 = 1`。)* 选项重载可能复位或断开会话，异常状态不得直接判成功。

```powershell
Capture 'flash-verify.txt' @('-w','app.bin','0x08000000','-v')
# 单独复核验证成功后，仅在需要时执行下行；不要批量连续运行。
Capture 'set-boot.txt' @('-ob','nSWBOOT0=0x0','nBOOT0=0x1')
```

**3．真正掉电，再连 SWD 读回。** 断开所有可能反灌的电源、探针和外设，确认 VCC 已降至断电状态，再按前述工装连接上电。重新建连，不使用写入会话缓存。读回完整 131072 字节和选项；将 `pre-ob.txt` 和 `post-ob.txt` 人工逐字段比对，除两个启动位以外的选项和保护必须不变。寄存器值按 CLI 对应地址显示的单个 32 位数值填写，不翻转字节，不要填地址或示例数字。

```powershell
Capture 'post-ob.txt' @('-ob','displ')
Capture 'post-optr.txt' @('-r32','0x40022020','4')
Capture 'post-sec1r.txt' @('-r32','0x40022070','4')
Capture 'upload.txt' @('--upload','0x08000000','131072','flash-readback.bin')
$after = Read-Host 'Post OPTR word (0x + 8 hex digits)'
$sec = Read-Host 'Post SEC1R word (0x + 8 hex digits)'
python -B check_boot.py --bundle @evidence --ob-log post-ob.txt --optr $after --sec1r $sec --readback flash-readback.bin
if ($LASTEXITCODE -ne 0) { throw 'hold this unit' }
```

**4．无探针功能验收。** 再完全断电、移除探针，单独由 USB 启动。首件建议至少 10 次冷启动，覆盖正反插、无外接 CAN、正常终端的空闲 CAN 和有流量的独立测试总线。每次应枚举出预期 Hub、串口、CAN 应用及版本（不是 ROM DFU），复位后可恢复通信，无持续显性占线。用第二个已知正常节点检查经典帧、FD、BRS 双向收发、错误计数和断插恢复；记录目标位速率、帧数、载荷、误码、丢帧、LED 及串口并发结果。量产逐板至少保留完整读回、无探针断电复启、枚举和双节点收发证据。未实测的项目不得勾选通过。

## 离线检查边界

Python 3.10+，仅标准库。在脚本目录运行 `python -B test_boot.py` 可复跑模拟测试。只查单项时可用 `python -B check_boot.py --ob-log post-ob.txt` 或 `python -B check_boot.py --optr $after`。单项输出 **PARTIAL**，不得代替首件流程。BIN 可以小于 64 KiB，单凭其长度、向量或散列值无法证明链接目标为 CB，必须对照签核清单、ELF/MAP 和实物丝印。**PREFLIGHT** 检查写入前空板读回、OB 日志与 OPTR、SEC1R 锁定位、批准镜像摘要及首向量。完整模式 **BUNDLE** 重查以上各项，还校验读回后的启动配置、非启动 OPTR 位未变化、SEC1R 未变且其位 16 未锁定、整片读回与镜像逐字节一致且剩余区全 FF。带配置区、bootloader 或运行时写 Flash 的固件须另建经批准的验证方案，不能跳过比较。

每份 OB 日志只接受一次英文 `-ob displ`，需要 Device ID、Flash size、OPTION BYTES BANK、RDP、NRST_MODE、nBOOT1、nSWBOOT0、nBOOT0；日志若有 BOOT_LOCK 也会核对。缺项、重复、错误提示或格式不支持时保留原始日志并停线，不能手改日志绕过检查。退出 **0** 仅表示指定离线项通过；**1** 为读值或镜像不符，**2** 为输入或格式异常。脚本不验证原始日志真实性、目标板身份、探针退出状态或运行行为；首件须将完整日志、固件签核清单和实际功能测试记录绑定同一板号归档。
