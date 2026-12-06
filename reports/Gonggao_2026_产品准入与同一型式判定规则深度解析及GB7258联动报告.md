# 工信部 2026 正式版《道路机动车辆产品准入审查要求（含同一型号与同一型式判定技术条件）》深度解析及与 GB 7258 联动报告

> **档案编号**：`MIIT-GONGGAO-ACCESS::2026`  
> **源文档**：`inbox/Gonggao 产品准入审查要求+同一型式判定条件2026正式版.pdf`（共 259 页）  
> **纯净完整还原全文**：[`Gonggao_2026_产品准入审查要求与同一型式判定条件_完整还原全文.md`](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/Gonggao_2026_产品准入审查要求与同一型式判定条件_完整还原全文.md)  
> **分册知识卡片目录**：[`knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/`](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026)

---

## 一、 全书宏观结构与编译入库概览

本文件是工业和信息化部（MIIT）《道路机动车辆生产企业及产品公告》管理体系中最核心的**“准入审查总纲 + 型号编制规范 + 强检视同扩展（同一型式）法典”**。通过 v3.0 多手段质量补齐流水线（[`engine/compile_gonggao_2026.py`](file:///Users/cui/Documents/Projects/homologation/engine/compile_gonggao_2026.py)），我们将 259 页原件无损编译为 **9 大结构化分册、668 个原子条款单元、10 张跨页合并二维 HTML 大表，并在 SQLite 知识库中自动构建了 621 条跨标准引用图谱边**：

| 分册序号 | 篇章代号 | 篇章名称 | 原文页码 | 提取条款数 | 包含跨页二维大表 | 编译分册链接 |
| :---: | :---: | :--- | :---: | :---: | :--- | :--- |
| **Part 1** | `正文` | **道路机动车辆产品准入审查要求（正文）** | p.1 ~ 69 | 109 条 | 表 1 ~ 表 8（含适用标准总表与 876+314 项申报参数表） | [part_01_正文.md](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_01_道路机动车辆产品准入审查要求_正文.md) |
| **Part 2** | `附1` | **同一型号和同一型式有关术语和定义** | p.70 | 4 条 | — | [part_02_附1.md](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_02_附1_同一型号和同一型式有关术语和定义.md) |
| **Part 3** | `附2` | **汽车及挂车产品同一型号判定技术条件** | p.71 ~ 79 | 20 条 | — | [part_03_附2.md](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_03_附2_汽车及挂车产品同一型号判定技术条件.md) |
| **Part 4** | `附2附录` | **汽车及挂车产品型号编制规则** | p.80 ~ 85 | 18 条 | 表 9（车辆类别代号表）+ 产品型号构成图 | [part_04_附2附录.md](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_04_附2附录_汽车及挂车产品型号编制规则.md) |
| **Part 5** | `附3` | **汽车及挂车产品同一型式判定技术条件** | p.86 ~ 213 | **379 条** | 表 10（动力蓄电池尺寸范围约定表） | [part_05_附3.md](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_05_附3_汽车及挂车产品同一型式判定技术条件.md) |
| **Part 6** | `附4` | **摩托车产品同一型号判定技术条件** | p.214 ~ 215 | 4 条 | — | [part_06_附4.md](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_06_附4_摩托车产品同一型号判定技术条件.md) |
| **Part 7** | `附5` | **摩托车产品同一型式判定技术条件** | p.216 ~ 245 | 81 条 | — | [part_07_附5.md](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_07_附5_摩托车产品同一型式判定技术条件.md) |
| **Part 8** | `附6` | **三轮汽车产品同一型号判定技术条件** | p.246 ~ 247 | 4 条 | — | [part_08_附6.md](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_08_附6_三轮汽车产品同一型号判定技术条件.md) |
| **Part 9** | `附7` | **三轮汽车产品同一型式判定技术条件** | p.248 ~ 259 | 49 条 | — | [part_09_附7.md](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_09_附7_三轮汽车产品同一型式判定技术条件.md) |

---

## 二、 正文《道路机动车辆产品准入审查要求》核心要点与 2026 新变化

### 2.1 智能网联（ICV）与在线升级（OTA）正式写入准入总纲
1. **新增核心术语（[`正文.1.9` ~ `1.10`](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_01_道路机动车辆产品准入审查要求_正文.md#L102-L120)）**：
   - 明确引入 `GB/T 44373—2024《智能网联汽车术语和定义》` 与 `GB 44496—2024《汽车软件升级通用技术要求》`。
2. **新增 `06 智能网联` 强检适用大类（[`正文.2.2.1`](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_01_道路机动车辆产品准入审查要求_正文.md#L145-L185)）**：
   - 在汽车及挂车适用标准总表末尾，除传统的 `01 一般安全`、`02 主动安全`、`03 被动安全`、`04 环保节能`、`05 新能源` 外，正式设立 **`06 智能网联`** 类别，纳入 `06-01 GB 44495 汽车整车信息安全技术要求` 与 `06-02 GB 44496 汽车软件升级通用技术要求`。
3. **专项准入红线（[`正文.3.26`](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_01_道路机动车辆产品准入审查要求_正文.md#L1480-L1525)）**：
   - **自动驾驶功能 (`3.26.1`)**：必须具有明确的自动驾驶功能定义、设计运行条件（ODD）、最小风险策略（MRM）、人机交互（HMI）功能，通过安全评估和场地、道路测试验证，**不得能通过人机交互或车载软件升级（OTA）等方式超出已准入的自动驾驶能力及设计运行范围**。
   - **组合驾驶辅助 (`3.26.2`)**：必须具有明确的启用/退出方式、驾驶员脱离检测（HOD）及提示/警告和风险减缓功能。
   - **OTA 备案前置 (`3.26.3`)**：实施涉及车辆安全、环保、节能、防盗等技术特性的软件升级前，必须依法向工业和信息化部备案。

### 2.2 申报参数大表（`4.1 ~ 4.4`）扩充至 876 项（含智驾/网联/信息安全专属参数群）
在 [`正文.4.2 其他参数（汽车部分）`](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_01_道路机动车辆产品准入审查要求_正文.md#L1805-L2600) 中，申报参数已扩充至 **876 项**，其中第 **690 ~ 758 项** 密集新增了智能网联、EDR、信息安全与 OTA 备案参数：
- **EDR 专属参数（`693 ~ 695`）**：EDR 控制器硬件型号、软件版本、生产企业。
- **组合驾驶辅助/自动驾驶感知与执行硬件（`696 ~ 746`）**：激光雷达、毫米波雷达、超声波雷达、前视/环视/车内摄像头、高精定位模块、计算平台芯片型号及算力、域控制器软件版本、ODD 设计运行范围、最小风险策略等。
- **整车信息安全与 OTA 参数（`747 ~ 758`）**：中央网关硬件型号与软件版本、车载软件升级系统（OTA）控制器硬件型号与软件版本、具备蜂窝通信功能零部件（T-Box）硬件型号与软件版本、车辆生产企业云平台 IP 地址或域名、匿名化算法控制器及版本。

### 2.3 整车与专用车硬性核算红线（`3.1 ~ 3.31`）
- **参数允差 (`3.1`)**：车长 ≤5000mm 汽车外廓尺寸允差 `±1%`，车长 >5000mm 长度允差 `±50mm`、宽/高 `±1%`；整备质量允差汽车/挂车 `±3%`、三轮汽车 `±5%`、摩托车 `±10kg`。
- **货车载质量利用系数 (`3.2`)**：明确传统能源货车按 `N1/N2/N3` 与 `栏板/自卸/仓栅/厢式/冷藏` 分档限值（如 `N3` 栏板式 `≥1.0`、厢式 `≥0.95`、冷藏 `≥0.80`）。
- **罐式车容量防超载红线 (`3.6.1 ~ 3.6.2`)**：非压力容器罐体总容量必须满足 $1.0 \leqslant \text{罐体总容量}/(\text{额定载质量}/\text{介质密度}) \leqslant 1.05$，且外形计算体积折算系数严格受控（粉粒 `×0.80`、液体 `×0.85`、液化气体压力容器 `×0.90` ≤ 罐体总容量）。
- **视频录制与目击试验 (`3.29`)**：碰撞（正碰/侧碰/后碰）、客车上部结构强度、电动汽车安全（`GB 18384`）、动力电池安全（`GB 38031`）等关键试验必须全程视频录制并按规定上传备案。

---

## 三、 “同一型号” vs “同一型式（视同判定）”双层治理逻辑

在认证工程实践中，必须严格区分 [`附1`](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_02_附1_同一型号和同一型式有关术语和定义.md) 定义的两个核心概念：

| 维度 | **同一型号（Same Model Code，`附2/附4/附6`）** | **同一型式 / 视同判定（Same Type / Extension，`附3/附5/附7`）** |
| :--- | :--- | :--- |
| **管理目标** | 决定变更/扩展配置能否**共用同一个产品型号（如 `BJ7000...`）**，即走“扩展/变更”还是必须作为“全新产品型号”申报。 | 决定针对**某一项具体强制性检验标准**，新车型/扩展车型能否**直接引用（视同）基础车型的强检报告**而免做试验。 |
| **M1 类乘用车核心红线** | 生产企业、商标/名称、车身型式（承载/非承载）、车身材料、动力装置（原理/缸数/排量，或电动车种类及驱动电机布置，功率差 ≤30%）、驱动型式、变速器型式（MT/AT/CVT/AMT/DCT）、转向器型式、前/后悬架型式、制动系型式、轴距必須无差别（[`附2.4.1.1`](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_03_附2_汽车及挂车产品同一型号判定技术条件.md#L48-L88)）。 | 按 `附3` 第 5 章 **160+ 个单项强检项目（`5.1 ~ 5.J3`）逐项独立判定**（即使不属于同一型号，只要满足某单项的视同条件，该单项强检报告仍可跨型号视同！）。 |

### 【核心原则警示】标准换版时的视同失效与豁免条款（[`附3.4.3`](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_05_附3_汽车及挂车产品同一型式判定技术条件.md#L76-L86)）
> **`附3.4.3` 原文规定**：“完全相同的整车或系统或部件，如适用的强制性标准发生变更或标准虽未变更但要求实施的内容有增加时，**对已经实际检验结果符合新强制性标准技术要求时，可以视为同一型式，否则不能视为同一型式**。”

- **工程含义**：当 `GB 7258-2026`、`GB 21670-2025`、`GB 17675-2025`、`GB 38031-2025` 等新版强标实施时：
  - 若新标只是文字修订或某子项指标未变，且原基础车型检验报告中的**实测数据与检验项目已覆盖并满足新版标准要求**，则无需重做试验即可视同；
  - 若新版标准**新增了检验项目、更改了试验工况或收紧了限值而原报告未覆盖/不满足**，则原视同链条自动熔断，必须补做新标增量试验！

---

## 四、 附3《汽车及挂车同一型式判定》2025/2026 新旧标准双轨视同矩阵

2026 正式版《同一型式判定技术条件》的一大亮点，是在转向、制动、动力电池等核心系统上，**同时列出了旧版国标与 2024/2025 新版国标的视同判定细则**：

### 4.1 底盘与主动安全：新增 EMB 线控制动、SBW 线控转向及功能安全视同红线
1. **乘用车制动系统（[`附3.5.47.3` `GB 21670—2025`](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_05_附3_汽车及挂车产品同一型式判定技术条件.md#L780-L855)）**：
   - 新增对 **电力传输制动系统（ETBS/EMB）**、电力再生式制动系统及电子驻车制动系统的视同规定：控制器型号、生产企业及软件版本相同（**在不影响功能安全的前提下允许软件版本不同**），且**功能安全描述必须相同并满足 `GB 21670—2025` 附录 C**。
   - 新增对配备电力再生式制动车辆在 **ABS 试验、能量源故障制动性能试验** 下的独立视同条件。
2. **汽车转向系统（[`附3.5.48.1.2` `GB 17675—2025` & `5.48.3`](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_05_附3_汽车及挂车产品同一型式判定技术条件.md#L870-L960)）**：
   - 专门针对 **全动力转向装置（含线控转向 SBW）**、**自动命令转向功能（ACSF，分 A/B1/B2/C/D/E 类）**、**纠正性转向功能（CSF）**、**紧急转向功能（ESF）** 设定了极其严格的软硬件版本、传感器型号/布置、机械传动比及功能安全描述视同边界。

### 4.2 新能源三电系统：动力电池新国标 `GB 38031—2025` 视同边界（[`附3.5.E1.4.2`](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_05_附3_汽车及挂车产品同一型式判定技术条件.md#L2285-L2340)）
- **电池包或系统安全（`GB 38031—2025`）可豁免重测的容差范围**：
  - 电池包内电池能量：**相同或减少不超过 20%**；
  - 单体/模块串联数量：**相同，或串联数量减少但内部结构不变**；
  - 电池包尺寸与质量允差：**长/宽差值在标称值 `±1%` 以内，高度差值在 `±5%` 以内，质量在标称值的 `90% ~ 103%` 之间**；
  - BMS 硬件规格型号、生产企业相同，软件版本号相同（**不影响动力蓄电池安全的除外**），但**热防护策略、热报警策略、热事件报警信号等保护参数及阈值必须完全相同**。

### 4.3 智能网联、信息安全、OTA 与 EDR 视同规则
1. **汽车事件数据记录系统 EDR（[`附3.5.99.2` `GB 39732—2020`](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_05_附3_汽车及挂车产品同一型式判定技术条件.md#L1680-L1730)）**：
   - 区分 **整车碰撞试验**（要求 R 点横截面以前车体长度与结构不变、EDR 控制器与加速度传感器布置相同、气囊与预张紧安全带数量相同或减少、不影响气囊控制策略和 EDR 存储策略时允许软件版本变更）与 **台架试验**（允许软件编号不同，但采集方式与数据数量相同或减少）。
2. **整车信息安全（[`附3.5.I1` `GB 44495—2024`](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_05_附3_汽车及挂车产品同一型式判定技术条件.md#L2830-L2885)）**：
   - 创新设立 **“三级视同机制”**：
     1. **信息安全直接视同**：E/E 架构、中央网关、OTA 控制器、蜂窝通信模块（T-Box）软硬件版本（不影响信息安全除外）相同，无线通信协议/接口及外部接口数量相同或减少，车企云平台 IP/域名相同。
     2. **信息安全测试验证后视同（仅补测变更项）**：若网关/T-Box 等部件发生变更，只要体系有效、E/E 架构相同、无线及外部接口类型未新增，**仅需对变更参数相关的技术要求补充测试**即可扩展，无需全项重测！
     3. **车外人脸/车牌匿名化数据处理功能直接视同**：匿名化算法企业与版本、控制器软硬件（不影响策略除外）、摄像头分辨率/视场角/帧率及触发规则相同。
3. **汽车软件升级 OTA（[`附3.5.I2` `GB 44496—2024`](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_05_附3_汽车及挂车产品同一型式判定技术条件.md#L2886-L2935)）**：
   - 能被软件升级的电子控制系统未新增，车载软件升级系统控制器硬件型号与制造商相同（不影响软件升级控制策略时允许软件版本不同）。

---

## 五、 与 `GB 7258-2026` 的跨法规深度联动分析

通过 SQLite 图谱查询 `citation_relations`，本文件共有 **12 处核心条款直接锚定 `GB 7258`**，且与我们此前解析的 `GB 7258-2026` 124 项修订形成严密的业务闭环：

1. **强检项目 `5.99.1 机动车安全运行强制性项目D`（[`附3.5.99.1`](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/part_05_附3_汽车及挂车产品同一型式判定技术条件.md#L1668-L1679)）**：
   - **规则铁律**：`GB 7258` 整车安全运行强检项目原则上 **“无视同”**，但检验子项如与 `附3` 前述专项项目（如制动 `5.47`、转向 `5.48`、灯具 `5.8~5.27`、视野 `5.32~5.34`、反光标识 `5.94~5.95`、EDR `5.99.2` 等）重复且符合视同条件，可作子项视同处理；改装车只需检验变动部分。
   - **与 `GB 7258-2026` 的联动冲击**：
     - `GB 7258-2026` 新增且无独立专项视同代号的整车级强检项——如 **`11.2.10` 电动车门内外机械释放把手与车门自动解锁**、**`4.17.6` 组合驾驶辅助系统脱离检测与风险减缓激活核查**、**`8.6.9` 紧急制动信号（EBS）点亮逻辑**、**`12.15` 新能源乘用车底部刮底防护**——在 `GB 7258-2026` 生效后，由于属于 `5.99.1` 独有子项且原 2017 版报告未覆盖，根据 `附3.4.3` 原则，所有在产扩展与新申报车型**必须针对这些新增子项补做实车检验**！
2. **底盘线控化（EMB / SBW）的准入通道已全面打通**：
   - `GB 7258-2026` 在第 6 章（转向）与第 7 章（制动）正式解禁全动力转向（SBW）与电传输制动（ETBS/EMB），而 2026 版《同一型式判定条件》已在 `5.47.3`（`GB 21670-2025`）和 `5.48.1.2`（`GB 17675-2025`）中同步建立好了对应的视同扩展规则，标志着线控底盘从“国标放行”到“公告准入视同”的法规拼图已完全闭合。
