# Rev C 设计复核与首件检查

**结论：文件之间的连接与贴装数据一致，尚未做实物验证。** 若要求标准 USB 总线供电合规，挂起电流是已知阻断项，不能通过量产放行。若只做实验样板，先核实模块引脚、确认供电环境，再装一块测量。

## 相对 Rev B.2 的变化

比较基线为 `63ce47c`，见[基线散列](validation/base.json)。根目录原工程、旧板、旧焊接地图均未改写。Rev C 的丝印不含设计署名和日期。

- **隔离器：** 按[川土微 CA-IS372x 的引脚图](https://e.chipanalog.com/Public/Uploads/uploadfile/files/20250123/CAIS372xdatasheetVersion1.08en20241217.pdf#page=4)重布 U8 / U35，而非只改 BOM。U8：CH340C_TX→2→7→A_TX，A_RX→6→3→ADUM_RX。U35：CAN_TX→2→7→B_TX，B_RX→6→3→CAN_RX。两片的 1/4 是 USB 侧电源和地，8/5 为 A5V 和 AGND。U8 原边 5 V，U35 原边 VCC。
- **供电：** U37 改励至稳压隔离模块，U39 只缓升其输入。C61 接 5V，C59 改接 ISO_IN。R55～R59 为固定预载，额定 5 V 下约 44.8 mA；不能为省电删掉。引脚、降额和实测条件见[电源说明](power.md)。
- **其他换料：** U5 用 CBT6；U17、U22 用 ME6211C33M5G-N；U32、U33 用 74HC1G08GW,125。U22 的 3.3V 输出 C31 增至 4.7 µF。USB 防护保留三脚 C668931；[PRTR5V0U2X](https://assets.nexperia.com/documents/data-sheet/PRTR5V0U2X.pdf#page=2) 封装不符。保留 CAN、RS485 两路 120 Ω 终端、RS485 偏置和 CN7 脚序。
- **加工：** 对 U8、U38、C57 等附近的过孔位置与走线作调整。成品钻孔层的全部 205 个过孔孔边均未压到标称阻焊或锡膏开窗。最小间隙不是制造公差承诺，仍需板厂核对孔偏和阻焊对位。

## 已核结果

| 检查对象 | 结果与边界 |
|---|---|
| 嘉立创 EDA 专业版 4.1.128 | 同步原理图、重新铺铜、保存、在单独副本重开；[DRC](validation/pcb-drc.json) 0，[飞线](validation/ratlines.json) 0。单文件结构校验只有跨文档引用提示 |
| [ERC](validation/schematic-erc.json) | 无错误，有 1 组 ATTRMATCHCODE 警告：U17/U22/U24/U27、Q5～Q7、U32/U33、LED8～11、U37、J1。仍需核对供应商匹配、封装和极性，禁止自动替代 |
| 原理图、PCB、IPC | 96 个位号、316 个已连引脚键、73 个网络一致。相对基线仅 U8/U35/U37/C59 改连接，增加 C61、U39 和 R55～R59。相同连接不代表器件型号或位置不变 |
| Gerber 连通采样 | 371 焊盘中心 + 205 过孔，73 网和 52 个独立 NC，80 点/mm 的铜岛采样未见断短；不替代飞针 |
| [同层跨域铜距](validation/clearance.json) | 正反面最小均 1.09987 mm，位于 CN7.7 AGND 与 CN7.8 TTL_RX 之间；无未分类铜岛。仅指裸板图形，不是安规爬电或耐压认证 |
| 工艺层 | 顶/底锡膏 311/28 个，58 个电阻开窗居中；13 个免印焊盘无锡膏。丝印距阻焊开窗最小 0.14976/0.14982 mm。顶/底过孔孔边距阻焊开窗最小 0.08160/0.24433 mm，距锡膏 0.13260/0.31190 mm |
| 例外 | J1 外壳槽处锡膏超出铜面合计约 0.09742 mm²。请厂方复核钢网、槽脚上锡/补焊与拼板工艺，未作无条件放行 |
| [外壳](enclosure/verification.txt) | 模型对比：U37 顶部余量 2.84 mm。插拔、固定和实物尺寸待试装 |
| [首刷校验工具](boot/BOOT.md) | 14 项模拟测试，不能证明实机已刷写或启动 |

## 首件顺序

1. **下单前**：确认 U37 品牌料号、1/2/4/6 定义、5 号孔对应实物及最大外形；核对 CN7 卧式、SW4 方向和全部替料。确认 J1 工艺。整套文件用同一版本。
2. **焊接前后**：飞针、断电检查，核对 U8/U35、U37、U39 和 U5 方向，检查短路、虚焊、GND/AGND 分离及预载。SW4 默认双 OFF。
3. **上电**：按[电源验收](power.md)限流验证启动、温升、浪涌、挂起、负载切换及 A5V 范围。供电不达标先停止，不要直接接入电脑测试。
4. **首刷**：确认 U5 为 128 KiB、内部时钟固件、PB8 启动选项、SWD 读回和冷启动。空板不能视为即插即用。
5. **通信**：USB-C 正反插、枚举、CAN 经典帧及 FD 帧对端收发、终端开关逐项测试。TTL/232/485 每次只接一种，分别测空闲、回环、长帧、485 方向切换与偏置，再测 CAN 并发和热稳态。最后试装外壳。

## 复跑

在本目录使用 Python 3.10+，不要传 `-O`。`verify.py` 只用标准库，先验散列和已保存的报告，不会自动启动 EDA。几何复核另需 gerbonara 1.6.3、Shapely 2、NumPy、OpenCV、Pillow 和 resvg-py。

```text
python -B verify.py
python -B check_copper.py
python -B check_layers.py
python -B check_vias.py
python -B check_clearance.py --eps 0.000025 --minimum 1.0
python -B boot/test_boot.py
```

原始 EDA 导出带有免印焊盘的钢网开窗。仅当重新生成**本版相同设计**时，在单独目录用 `python -B finish_gerber.py raw.zip matching.356a new.zip` 处理原始 Gerber 和同次导出的 IPC。该步骤从 11 份制板文件中只调整 GTP 和 GTO/GBO，铜层、阻焊、外形、钻孔、底面锡膏不变。不要对成品包二次运行。电测文件的 REV 标头已从原生默认 A 校为 C。任何改板均须重导出、重审并刷新清单。
