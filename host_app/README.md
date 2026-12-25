# CANFD与多路串口双节点协同测试及数据分析软件 V1.0

针对 [USB-CANFD-RS485-RS232-TTL](https://github.com/misaka-maples/USB-CANFD-RS485-RS232-TTL) **v3.0 / Rev C** 双板设计的本地上位机（Python FastAPI + 原生 Linux SocketCAN + PySerial + 零构建单页前端）。

## 核心特性

1. **USB Hub 拓扑自动配对（解决 CH340 `by-id` 撞名）**
   - 通过 sysfs 父节点 `SL2.1A` USB Hub（`1a40:0101`）精确将每块板卡的 `canX`（`1d50:606f`）与 `/dev/ttyUSBx`（`1a86:7523`）绑定为同一逻辑板卡（板卡 A / 板卡 B，支持自定义别名并持久化）。
2. **CAN-FD 监控与多槽位发送**
   - 原生 `AF_CAN / CAN_RAW` + `CAN_RAW_FD_FRAMES`，通过 `MSG_DONTROUTE` 精确区分真实总线 `RX` 与本地发送回显 `TX`，完整解码 `ERR` 错误帧。
   - 滚动流水 / ID 合并覆写（含变化字节高亮与周期统计）、实时帧率曲线、多条件过滤、CSV / JSON / `candump .log` 导出。
   - 多槽位发送（经典 CAN 2.0、扩展帧、RTR、CAN-FD + BRS、自动长度补齐、周期发送并持久化）。
   - 图形化 `ip link` 配置弹窗（`125k~1M` / FD `1M~5M`、采样点、只听/回环/Bus-Off 恢复、命令预览与 `pkexec` 提权/手动命令兜底）。
3. **双口三合一串口助手（RS485 / RS232 / 3.3V TTL）**
   - 左右并排同时操作两块板的 `/dev/ttyUSB0` 与 `/dev/ttyUSB1`。
   - 显式接口模式选择与引脚安全提示（RS232 波特率超限提醒、TTL 3.3V 提醒、三路互斥提醒）。
   - HEX / 文本 / 混合视图、时间戳、自动追加校验（Modbus RTU CRC16 / CRC16-CCITT / SUM8 / XOR8）、快捷指令预设、周期发送、DTR/RTS 控制与日志导出。
4. **双板对测工作台**
   - CAN-FD `can0 ↔ can1` 双向自动化对测（STD 0–8B、EXT 29-bit、CAN-FD+BRS 全 DLC 0–64B、延迟分布直方图、TEC/REC 增量）。
   - 串口 `/dev/ttyUSB0 ↔ /dev/ttyUSB1`（或单口回环）CRC32 帧校验对测。
   - 支持导出 JSON / Markdown 测试报告。
5. **硬件诊断与维护**
   - `udev`、`brltty`、`dialout`、`libusb`、`0483:df11` DFU 审计；`160 MHz` `gs_usb` CAN-FD 位定时计算器；`CN7` 接线速查与维护命令复制。

## 快速启动

本机已具备全部依赖（`fastapi`、`uvicorn`、`websockets`、`pydantic`、`pyserial`），直接运行：

```bash
cd /home/maple/.gemini/antigravity/scratch/canable-v3-host
chmod +x launch.sh
./launch.sh            # 以 Chrome 独立桌面应用窗口打开
# 或
python3 run.py         # 以默认浏览器打开 http://127.0.0.1:18800
python3 run.py --no-browser --host 0.0.0.0 --port 18800  # 局域网访问
```

## 安全说明

- 启动与设备扫描为**完全只读**，不会主动配置网卡或向总线发送任何报文。
- 打开 CAN 监听仅接收报文；仅当用户手动点击“发送 / 周期发送 / 开始对测”时才会向外发帧。
- v3.0 硬件两条红线：严禁短接 `CN7.7 (AGND)` 与 `CN7.10 (GND)`；单板 RS485/RS232/3.3V TTL 共用一颗 CH340C，同一时刻只接一路。
