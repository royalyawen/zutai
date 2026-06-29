# 历史回放与软测量推演 HTML

## 最新文件

- HTML：`process_replay_multiperiod.html`
- 构建脚本：`build_history_soft_measurement_replay.py`
- 统一 tag 注册表：`tag_registry.json` / `tag_registry.csv`
- FUXA + Node-RED + HTML 对接方案：`FUXA_NodeRED_HTML_统一Tag对接方案.md`
- 2026-03 基础数据来源：`/Users/royal/Desktop/data report/202634_2026326/`
- 2026-03 新增温度测点来源：`/Users/royal/Downloads/LISHISHUJV/202634-2026326/`
- 6月新增温度字段字典：`/Users/royal/Documents/锂辉石焙烧智能化控制系统/outputs/pdf_headers/202666_202668_表头中文注释匹配_新增温度参数.xlsx`
- 6月新增温度PDF：`/Users/royal/Downloads/LISHISHUJV/202666-202668/20266600-2026682359中试线报表.pdf`
- 同页支持：2026-03 历史数据、2026-06 历史数据、完整过程选择、主要高温生产段选择、流程回放、软测量推演。
- 同页支持 FUXA 画面嵌入：`process_replay_multiperiod.html?mode=fuxa&fuxaUrl=http://FUXA_HOST:PORT`

## FUXA / Node-RED / HTML 集成

本版已把三方协同的核心合同落到文件和页面里：

- `tag_registry.json` / `tag_registry.csv` 是统一 tag 源，包含现场原始 tag、`PV.*` 归一化过程 tag、`SM.*` 软测量输出 tag。
- HTML 页面侧边栏新增“统一 Tag 合同”搜索面板，当前回放时刻会生成 `window.CURRENT_TAG_SNAPSHOT`。
- HTML 支持 FUXA 画面模式：URL 参数 `mode=fuxa&fuxaUrl=...`，或在页面上输入 FUXA URL 后载入。
- HTML 在回放/重算时会向 FUXA iframe 发送 `postMessage({type:"lishishu.tagSnapshot", payload})`，后续可用于让 FUXA 跟随历史回放。
- 推荐架构仍是：FUXA 做主组态画面，Node-RED 做统一 tag 与实时/历史 API，HTML 做软测量、历史回放、参数标定和训练样本工作台。

更详细接口见 `FUXA_NodeRED_HTML_统一Tag对接方案.md`。

## 2026-06-28 本机已打通链路

- FUXA：`http://127.0.0.1:1881`
- Node-RED：`http://127.0.0.1:1880`
- HTML 集成页：`http://127.0.0.1:1880/codex_fuxa_replay/process_replay_multiperiod.html?mode=fuxa&fuxaUrl=http://127.0.0.1:1881&sync=nodeRed`
- Node-RED 已部署历史回放 flow：`outputs/fuxa_integration/generated/node_red_flows_lishishu_replay.json`
- FUXA `Local-MQTT` 已改为 `mqtt://host.docker.internal:1883`，并创建 51 个 MQTT tag。
- FUXA `MainView` 右侧已新增“统一 MQTT Tag 监视”面板，51 个 MQTT tag 均已绑定为 FUXA 数值控件。
- Node-RED 每秒从 `proxy_timeseries_202634_2026326.csv` 推进一条历史记录，并通过 Mosquitto retain 发布到 `fuxa/history/...` topic。
- HTML 带 `sync=nodeRed` 时跟随 Node-RED 当前历史时刻，不再独立跑自己的时间轴。

常用接口：

```text
GET http://127.0.0.1:1880/api/current
GET http://127.0.0.1:1880/api/tag-registry
GET http://127.0.0.1:1880/api/history?limit=100
GET http://127.0.0.1:1880/api/replay/control?action=status
GET http://127.0.0.1:1880/api/replay/control?action=jump&index=2682
GET http://127.0.0.1:1880/api/replay/control?action=pause
GET http://127.0.0.1:1880/api/replay/control?action=play
```

FUXA 项目备份：

- 写入统一 MQTT 点位前：`outputs/fuxa_integration/backups/project_20260628_134651.fuxap.db`
- 增加监视面板前：`outputs/fuxa_integration/backups/project_before_monitor_20260628_141047.fuxap.db`

## 2026-03 自动识别完整过程

| 过程 | 完整升温-冷却区间 | 主要高温生产段 | 预热级数 | 最高温度代理 | 平均窑速 | 1103累计原料量 |
|---|---|---|---:|---:|---:|---:|
| 完整过程 1 | 2026-03-12 16:40 至 2026-03-17 06:40 | 2026-03-13 07:30 至 2026-03-16 12:20 | 3级 | 596.7 ℃ | 11.57 r/min | 26398.0 |
| 完整过程 2 | 2026-03-17 15:45 至 2026-03-21 08:05 | 2026-03-17 23:25 至 2026-03-20 17:40 | 3级 | 631.4 ℃ | 11.09 r/min | 24422.0 |
| 完整过程 3 | 2026-03-21 16:10 至 2026-03-26 11:40 | 2026-03-21 23:00 至 2026-03-25 09:35 | 3级 | 705.2 ℃ | 11.03 r/min | 31686.0 |

识别逻辑：以温度代理 >= 400 ℃ 且 1203 燃气流量有效作为高温运行核心；向前回溯到连续冷态/燃气关闭，向后延伸到连续冷却低温。页面下拉框同时保留“完整过程”和“主要高温生产段”。

## 数据口径修正

- 进料量只取 `皮带秤/1103流量反馈` 与 `皮带秤/1103累计流量`。
- `皮带秤/1305` 保留为后段/出料侧参考，不再并入进料量或质量衡算。
- `电机/UX-1105_FA` 只作为现场参考点位显示，不参与进料计算。
- 窑转速 `n` 优先取 `电机/UX-1201_FA`，用于 6.2 Saeman 停留时间计算。
- `电机/UX-1201-VSD` 保留为驱动/变频参考，不作为窑转速主变量。

## 新增温度字段

已把 `/Users/royal/Downloads/LISHISHUJV/202634-2026326/` 中 2026-03-04 至 2026-03-27 的 6 个新增温度 PDF 按时间戳匹配到现有 3 月历史宽表。共识别 `8352` 行新增温度记录，全部匹配成功；3 月宽表从 `109` 个关键变量列扩展为 `191` 列。

这批 3 月新增字段与 6 月新增温度字段一致：

| 位号 | 中文含义 | 用途 |
|---|---|---|
| TT-CH1 至 TT-CH5 | 窑筒体无线测温1至5 | 壳温稳健聚合、壳体散热、趋势悬浮框、窑体动态图标签 |
| TT-111501 / TT-111502 | 高温袋收尘器进口/出口温度 | 观测温度融合、数据带展示 |
| TT-120201 | 窑头罩温度监测 | 温度代理与观测温度融合 |
| TT-120404 / TT-120405 | 篦冷机出风口/下料温度监测 | 数据带展示，辅助判断冷却段 |
| TT-121101 / TT-131601 | 收尘器进口/入口温度监测 | 数据带展示 |
| TT-410101 / TT-410102 | 循环水进口/出口温度 | 数据带展示 |

新增/更新输出：

- `merged_timeseries_202634_2026326.csv`：3 月基础历史数据叠加新增温度测点后的宽表。
- `proxy_timeseries_202634_2026326.csv`：3 月回放/推演直接使用的代理数据，含 `temp_shell_ch1_C` 至 `temp_shell_ch5_C`、`temp_shell_avg_C`、`temp_shell_robust_C`、`temp_shell_spread_C`。
- `source_trace_sample_202634_2026326_temperature.csv`：3 月新增温度字段的 PDF 页码与取值追踪。

3 月代理表覆盖情况：`temp_shell_count` 最多 `5` 点、平均 `3.94` 点；袋收尘、窑头罩、篦冷机、收尘器、循环水等新增辅助温度均覆盖 `6912/6912` 个 5 分钟时点。

## 2026-06 新增温度字段

已对照 Excel 字段名称，把 6月6日-8日新增温度 PDF 合并进 2026-06 回放数据：

| 位号 | 中文含义 | 用途 |
|---|---|---|
| TT-CH1 至 TT-CH5 | 窑筒体无线测温1至5 | 壳温稳健聚合、壳体散热、趋势悬浮框、窑体动态图标签 |
| TT-111501 / TT-111502 | 高温袋收尘器进口/出口温度 | 观测温度融合、数据带展示 |
| TT-120201 | 窑头罩温度监测 | 温度代理与观测温度融合 |
| TT-120404 / TT-120405 | 篦冷机出风口/下料温度监测 | 数据带展示，辅助判断冷却段 |
| TT-121101 / TT-131601 | 收尘器进口/入口温度监测 | 数据带展示 |
| TT-410101 / TT-410102 | 循环水进口/出口温度 | 数据带展示 |

新增输出：

- `merged_timeseries_202666_202668_augmented.csv`：在原 6 月合并数据上补入上述温度列。
- `proxy_timeseries_202666_202668_augmented.csv`：回放/推演直接使用的代理数据，含 `temp_shell_ch1_C` 至 `temp_shell_ch5_C`、`temp_shell_avg_C`、`temp_shell_robust_C`、`temp_shell_spread_C`。
- `source_trace_sample_202666_202668_temperature.csv`：新增温度字段的 PDF 页码与取值追踪。

## 预热级数区分

- 页面按 C1/C2/C3 温度有效性识别当前和选区预热级数。
- 本次 2026-03 三个完整过程均识别为 3 级预热。
- 对非 3 级历史段，流程回放会显示对应级数；软测量推演会用预热级数修正 `T_feed,eff` 与有效吸热系数。

## 软测量计算

## 算法审查与本次优化

本次检查发现原 6.4 动力学存在一个关键弱点：它使用“当前时点温度 + 当前停留时间”静态计算 `X_phys`，没有沿历史热过程逐时积分，也没有明确区分壳温/窑头温代理与料芯反应温度。因此在低温、无有效 1103 给料或软测温度低于 α→β 有效反应区间时，`k_eff` 经常显示为 0 或接近 0；这不一定是程序错误，但原界面没有解释清楚，也缺少可标定参数。

已做优化：

- 将 6.4 改为热历程递推：`X(k+1)=X(k)+dt*k_eff*(1-X)^nu*f_tau`，不再每个点从 `X0` 静态重算。
- 增加 `T_rxn=max(T_soft,T_meas,T_proxy)*gain+bias`，把外壁/窑头/尾温融合得到的软温度映射为可标定料芯反应温度，避免单纯壳温代理把反应温度长期压低。
- 增加温度门控、给料门控、O2 门控、停留时间修正，页面会说明当前 `k_eff` 为 0 的原因。
- 增加原料相关参数：有效锂辉石活性系数、动力学校正系数、细粒占比、粗粒惩罚、反应起始/完全温度、参考停留时间、最大可达转化率。
- 增加“公式诊断”和“训练标定方案”卡片，直接提示当前公式链路是否可辨识、缺哪些标定数据。
- 增加“调参记录”功能：每次参数变化可以记录当前参数版本、选区、末端 Xhat、最高反应温度、平均残差、平均置信度和相对默认变化，并可导出 JSON。

动力学目前仍属于灰箱推演，不应当被理解为已完成训练模型。要让 `Xhat` 成为可信质量软测量，必须引入批次化验标签做标定。

## 模型训练与标定设计

建议按“两阶段标定 + 残差学习”推进：

1. 物料与计量标定：确认 1103 流量换算、累计量、入料含水率、干基 Li2O、粒度 P80/P50、有效锂辉石比例。
2. 热工参数标定：用历史高温段拟合 `T_rxn gain/bias`、`Kobs`、散热系数、预热修正、停留时间参数。
3. 动力学标定：用出料 α→β 转化率、残锂、烧失量等化验值标定 `kScale`、`k0/Ea`、`tauRef`、`Xmax`。
4. 残差模型训练：在灰箱输出 `X_phys/T_soft/τ/热历程特征` 基础上训练 `ΔXML`，而不是让纯黑箱模型直接替代机理模型。

最低可用标定表建议包含：批次号、入料开始/结束、出料采样时间、化验返回时间、Li2O、H2O、粒度、α→β 转化率、残锂/灼减、对应完整过程编号、采样备注。化验结果需要按 `θ_dead` 回推到对应热历程窗口，形成“工况窗口特征 -> 化验标签”的训练样本。

调参记录很重要。没有调参影响记录，后续很难判断某组参数是让模型更接近化验，还是只让某个时刻的曲线看起来更顺。因此页面现在会保存每次调参后的指标差异，导出的 JSON 可作为后续离线标定和模型训练的实验日志。

最终方案 6.3 动态热平衡：

```text
T_dyn,k+1 = T_soft,k + dt_h / (M_bed * C_mix) * heat_residual_k
T_soft,k+1 = T_dyn,k+1 + Kobs * (T_meas,k - T_dyn,k+1)
```

新版加入预热修正：

```text
T_feed,eff = T_feed + blend * level/3 * (T_C3_or_preheater - T_feed)
eta_h,eff = eta_h * (1 + level * preheatGain)
```

新版同时把 2026-06 的窑体无线测温从单点 `TT-CH1` 升级为 5 点处理：

```text
T_shell,avg = avg(TT-CH1..TT-CH5)
T_shell,robust = trim_mean(TT-CH1..TT-CH5)  # 5点时去掉最高/最低，取中间3点均值
CH_spread = max(TT-CH1..TT-CH5) - min(TT-CH1..TT-CH5)
Q_shell = chi_loss * 3.6 * A_shell * avg(q_rad(TT-CHi) + q_conv(TT-CHi))
C_shell = penalty(CH_spread)
```

`T_shell,robust` 用于软测量观测融合，`Q_shell` 使用 5 个测点逐点计算热通量后求平均；当 `CH_spread` 很大时降低置信度，避免单个热点把整窑物料温度推偏。

天然气热值输入为 MJ/Nm3，页面内部换算为 kJ/h 后参与热平衡。

## 画面与交互

- 流程图参考现场中控图做了加密：增加 1104、1105、1108、1109、1110、1111、1113、1206、1207、1208、1215、1216、1301、1305、1306 等参考点位。
- 播放过程中回转窑会按历史窑速动态转动，物料、燃气、风路有流动效果，火焰随燃气强度变化。
- 折线图支持鼠标悬停，显示当前时点的温度代理、预测物料温度、Xhat、CH1-CH5、CH稳健值/均值/极差、袋收尘、窑头罩、篦冷机、燃气、1103给料、1305参考、窑速和 1103 累计原料量。
- 2026-06 数据选择后，窑体上方会显示 CH1-CH5 五个小标签，趋势区上方会显示袋收尘、窑头/壳温、篦冷机、收尘器入口和循环水温度数据带。

- 抽取 2026-03 基础数据 6912 个 5 分钟点；叠加新增温度后为 191 个关键变量列。
- 抽取 2026-03 新增温度 PDF 8352 行，已补入 CH1-CH5 和 9 个新增温度字段。
- 抽取 2026-06 新增温度 PDF 864 个 5 分钟点，已补入 CH1-CH5 和 9 个新增温度字段。
- 过滤温度坏值，例如 `-9990.0`。
- JS 语法检查通过。
- CSV 已输出预热级数和 1103 口径累计原料量。
- 3 月三个完整过程的 1103 累计原料量仍分别为 `26398.0`、`24422.0`、`31686.0`；`1305` 仅作为参考，不参与进料量计算。
- 3 月增强代理数据覆盖示例：CH1-CH5 有效点最多 `5` 个；新增辅助温度列如 `temp_bag_in_C`、`temp_kiln_head_C`、`temp_cooler_air_out_C`、`temp_cw_in_C` 均覆盖 `6912` 行。
- 6 月增强代理数据核对示例：`2026-06-07 06:00` 的 CH1-CH5 为 `277.7/149.1/104.5/91.0/85.7 ℃`，普通均值 `141.6 ℃`，稳健壳温 `114.87 ℃`，极差 `192.0 ℃`。
