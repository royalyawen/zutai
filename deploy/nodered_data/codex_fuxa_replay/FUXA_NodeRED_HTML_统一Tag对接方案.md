# FUXA + Node-RED + HTML 统一 S7 Tag 对接说明

## 当前结论

这版已经从早期 51 个 MQTT 临时点，切换为以 Excel 为准的 S7 点位链路：

- FUXA：`http://127.0.0.1:1881`
- Node-RED：`http://127.0.0.1:1880`
- HTML 算法页：`http://127.0.0.1:1880/codex_fuxa_replay/process_replay_multiperiod.html`
- S7 仿真状态：`http://127.0.0.1:15020/api/status`

统一数据路径是：

```text
Excel点位表 -> S7点位注册表 -> Python snap7仿真PLC
                         -> FUXA SiemensS7设备
历史CSV -> Node-RED回放时钟 -> S7仿真PLC HTTP写入
                         -> HTML tag_registry / /api/current
```

FUXA、Node-RED、HTML 现在共用同一套 `S7.*` tag。FUXA 里的 `中试线plc` 已启用 SiemensS7，地址为 `192.168.65.254`，共 `1968` 个 S7 点；`Local-MQTT` 已停用，保留原 51 点作为回滚参考。

## 点位来源

权威点位源：

```text
outputs/point_comment_matcher/中视线点位表_已匹配中文注释_增强版_带变量含义_人工补充.xlsx
```

自动接入结果：

- 可用 S7 点位：`1968`
- Excel 变量表：`1846`
- 结构展开兜底：`1`
- DB3100/DB3101 燃烧器块补充：`121`
- 类型分布：Bool `993`，Real `926`，Int `47`，DInt `2`

未自动接入的内容主要是空地址和 `0001:TS...` 这类符号/时间序列地址。它们不是直接可读的 S7 DB 地址，需要后续拿到 PLC 符号表或 DB 映射后再补。

核心生成文件：

```text
outputs/fuxa_integration/generated/s7_point_registry.json
outputs/fuxa_integration/generated/s7_point_registry.csv
outputs/fuxa_integration/generated/fuxa_s7_tag_map.json
outputs/fuxa_integration/generated/fuxa_s7_tag_map.csv
outputs/fuxa_integration/generated/s7_simulator_config.json
outputs/history_soft_measurement_replay/tag_registry.json
outputs/history_soft_measurement_replay/tag_registry.csv
```

## FUXA 状态

FUXA 项目已写入：

- `中试线plc`：`SiemensS7`，enabled = true，tag = `1968`
- S7 地址：`192.168.65.254`，rack = `0`，slot = `1`
- 画面新增右侧监视面板：`统一 S7 Tag 监视`
- `Local-MQTT`：enabled = false，保留 51 tags

FUXA 容器里需要 `node-snap7`。如果重建了容器，执行：

```sh
sh outputs/fuxa_integration/install_fuxa_s7_driver.sh
docker restart fuxa-main
```

验收 FUXA 运行时是否真的读到 S7 值：

```sh
python3 outputs/fuxa_integration/check_fuxa_s7_runtime.py
```

成功时应看到：

```json
{
  "ok": true,
  "plc_status": "connect-ok"
}
```

## Node-RED 状态

外部 Node-RED 已导入 S7 回放 flow，地址：

```text
http://127.0.0.1:1880
```

保留接口：

```http
GET /api/tag-registry
GET /api/current?tags=S7.PDC1103.FT,S7.1203_Data_Red_GFF,PV.Stage.Code
GET /api/history?tags=PV.1103.FeedFlow,SM.XHat&start=...&end=...
GET /api/replay/control?action=status
GET /api/replay/control?action=jump&index=2682
GET /api/replay/control?action=pause
GET /api/replay/control?action=play
GET /api/replay/control?action=reset
```

Node-RED 当前做两件事：

1. 按历史 CSV 推进回放时钟，并维护 `/api/current`、`/api/history`。
2. 每秒把当前历史行 POST 到 S7 仿真器 `/api/current-row`，由 S7 仿真器写入 DB。

当前历史 CSV 只覆盖了 30 个关键过程量，其余 S7 点由仿真器按稳定默认值和简单状态逻辑生成。接入真实 PLC 或真实全量历史库后，只要保持 tag 合同，FUXA 和 HTML 不需要重新改画面逻辑。

## S7 仿真服务

仿真服务脚本：

```text
outputs/fuxa_integration/s7_simulator.py
```

macOS launchd 服务：

```text
~/Library/LaunchAgents/com.codex.lishishu.s7sim.plist
```

运行目录：

```text
~/Library/Application Support/lishishu-s7sim
```

重启：

```sh
launchctl unload ~/Library/LaunchAgents/com.codex.lishishu.s7sim.plist
launchctl load ~/Library/LaunchAgents/com.codex.lishishu.s7sim.plist
```

检查：

```sh
curl http://127.0.0.1:15020/api/status
```

如果重新生成了 `s7_simulator_config.json`，需要同步到 launchd 运行目录并重启服务。

## HTML 算法页

HTML 已同步 `tag_registry.json`，当前 registry 总数约 `2212`，其中 S7 点 `1968`。打开：

```text
http://127.0.0.1:1880/codex_fuxa_replay/process_replay_multiperiod.html?mode=fuxa&fuxaUrl=http://127.0.0.1:1881&sync=nodeRed
```

HTML 继续负责：

- 历史回放可视化
- 软测量公式与参数调节
- 调参影响记录
- 后续模型训练/标定工作台

FUXA 负责现场主画面，HTML 负责算法与训练，两边通过同一套 tag registry 对齐。

## 后续接真实现场

当前是“历史 CSV + S7 仿真 PLC”的联调闭环。接真实现场时建议保持三件事不变：

1. 点名合同不变：仍以 Excel 生成的 `S7.*` 和 `PV.*` / `SM.*` 为主。
2. FUXA 画面不重绑：只把 `中试线plc` 的地址从仿真地址换成真实 PLC/网关地址。
3. Node-RED 回放不丢：保留历史回放 flow，用于离线复盘、算法标定、模型训练和 FAT 验收。

模型训练前仍需要数据标定：入料 Li2O、水分、粒度、矿相活性，出料转化率/残锂/烧失量，以及采样时间和输送迟滞。调参功能必须记录参数变更前后目标指标变化，这部分建议继续落到 Node-RED API 或独立轻量数据库中。
