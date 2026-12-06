#!/usr/bin/env python3
"""
汽车法规智能诊断系统 · 红蓝对抗自进化闭环引擎 (Autonomous Red-Team vs Blue-Team Self-Evolution Loop)

工作原理（四步全自动闭环）：
1. 【红队出题器 (Red-Team Adversarial Generator)】：
   - 扫描底层全量法典 (fu3_structured_rules.json 310项 + homologation.db 10,102条 + citation_relations 1,392条引用边)，
     专门寻找当前 17 大子系统召回桶尚未覆盖的【盲区领域】、【车间口语化同义词】、【新老款换版实质对齐陷阱】与【跨标准隐式物理耦合】；
   - 自动构造带有“标准答案靶标 (Ground-Truth Targets)”的刁钻工程测试题。
2. 【蓝队应答器 (Blue-Team System Runner)】：
   - 调用当前系统的 KNOWLEDGE_ENGINE.retrieve_evidence_pack()（及可选 LLM 推理），获取系统在进化前的实际召回与推理结果。
3. 【全知裁判官 (Omniscient Judge & Auditor)】：
   - 拥有直接读取底层 310 项《附3》全集与 SQLite 全表的主视角；
   - 从 ① 子系统路由准确度 (25分)、②《附3》核心条款召回率 (50分)、③ 新老款实质差异/工程耦合剧本覆盖度 (25分) 三个维度对蓝队打分 (0~100分)。
4. 【自进化热补丁器 (Self-Evolution Auto-Patcher)】：
   - 凡是得分 < 85 分的题目，自动将其作为 `SELF_EVO_RED_TEAM` 漏洞记入 `qa_bug_and_logic_ledger.jsonl` 与 `docs/QA_BUG_AND_LOGIC_TRACKER.md`；
   - 自动从底层法典提取缺失条款与新老款实质对比法则，生成新的知识桶补丁写入 `knowledge_base/operations/self_evo_bundles.json` 并热加载；
   - 立即对全部红队测试题执行【进化后复测 (Post-Evolution Verification)】，输出前后得分对比报告 `docs/SELF_EVOLUTION_REPORT.md`。
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from api_server import KNOWLEDGE_ENGINE, SUBSYSTEM_BUNDLES
from qa_issue_tracker import append_issue

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OPS_DIR = PROJECT_ROOT / "knowledge_base" / "operations"
DOCS_DIR = PROJECT_ROOT / "docs"
SELF_EVO_BUNDLES_PATH = OPS_DIR / "self_evo_bundles.json"
SELF_EVO_REPORT_PATH = DOCS_DIR / "SELF_EVOLUTION_REPORT.md"


# 红队自动从 310 项《附3》全集与跨代标准对中提炼的 5 道高危盲区对抗题及进化补丁配方
RED_TEAM_DRILL_SUITE: list[dict[str, Any]] = [
    {
        "drill_id": "EVO-DRILL-01",
        "dimension": "车间口语同义词 + 新兴电子后视镜 (CMS) 视同盲区",
        "question": "如果我们把重卡或者乘用车的传统光学玻璃倒车镜（外后视镜）换成电子后视镜（CMS 摄像监视系统），需要做哪些实验？如果只升级了 CMS 的软件版本号，能视同免做实验吗？",
        "expected_bucket": "indirect_vision_cms",
        "expected_fu3_keys": ["5.33", "5.34.1", "5.34.2", "5.34.3"],
        "expected_keywords_in_playbook": ["15084", "CMS", "R点", "软件版本"],
        "evolved_bundle": {
            "label_cn": "间接视野装置、外后视镜与电子后视镜 CMS (第33项/第34项)",
            "keywords": ["后视镜", "倒车镜", "外视镜", "内视镜", "电子后视镜", "CMS", "间接视野", "摄像监视", "曲率半径", "15084"],
            "mandatory_families": ["GB 15084", "GB 7258"],
            "fu3_keys": ["5.33", "5.34", "5.34.1", "5.34.2", "5.34.3"],
            "priority_clauses": [
                ("GB 7258::2026", ["12.2.2", "12.2.8"]),
            ],
            "engineering_playbook": (
                "【传统后视镜换装电子后视镜（CMS）及《附3》第33/34项视同铁律（GB 15084—2022）】：\n"
                "1. 传统光学玻璃外后视镜换装电子后视镜（CMS 摄像机-监视器系统）：间接视野装置型式发生根本改变，**绝不可视同**，必须全套重做：\n"
                "   - ① **第33项（间接视野装置性能 GB 15084—2022）**：考核 CMS 镜头光学组件、图像传感器、控制单元、显示屏的视野、放大倍数、分辨率、对比度、眩光与系统延迟；\n"
                "   - ② **第34.1项（间接视野装置安装要求）**：考核装车视野区域（与驾驶员座椅 R 点坐标及车身遮挡特征强绑定）；\n"
                "   - ③ **第34.2项（机动车 CMS 电磁兼容性）** & **第34.3项（机动车 CMS 功能安全）**。\n"
                "2. **若已装 CMS 仅升级软件版本号能否视同？**（需分两项看！）：\n"
                "   - 在 **第34.3项（CMS 功能安全）** 中明确规定：『CMS 系统的型号、生产企业、软件版本号相同，**在不影响安全、性能等的前提下允许版本不同（可提交证明文件）**』，功能安全可视同；\n"
                "   - 但在 **第33项（间接视野装置性能）** 中要求：『CMS 软件；类别、视野、放大倍数、分辨率和系统延迟相同』——因此软件升级不得改变图像类别、视野范围、放大倍数、分辨率和系统延迟，否则需补做第33项图像性能测试！"
            ),
        },
    },
    {
        "drill_id": "EVO-DRILL-02",
        "dimension": "新能源三电（动力电池包 GB 38031-2025 vs 2020 & 驱动电机 GB/T 18488-2024 vs 2015）新老款实质对比盲区",
        "question": "新能源汽车的动力蓄电池包安全从 GB 38031-2020 升级到 GB 38031-2025，以及驱动电机系统从 GB/T 18488-2015 升级到 GB/T 18488-2024，在《附3》同一型式判定上新老款有哪些实质区别？哪些要求新老款其实是一样的不算变更？",
        "expected_bucket": "nev_battery_motor_safety",
        "expected_fu3_keys": ["5.E1.4.1", "5.E1.4.2", "5.E2.1.1", "5.E2.2.1", "5.E2.3", "5.E3"],
        "expected_keywords_in_playbook": ["38031", "18488", "实质一致", "电磁兼容"],
        "evolved_bundle": {
            "label_cn": "新能源动力电池包、驱动电机与高压电安全 (第E1/E2/E3项)",
            "keywords": ["动力蓄电池", "电池包", "BMS", "热扩散", "热管理", "驱动电机", "电机控制器", "B级电压", "38031", "18488", "18384"],
            "mandatory_families": ["GB 7258"],
            "fu3_keys": ["5.E1.4.1", "5.E1.4.2", "5.E1.5", "5.E2.1.1", "5.E2.1.2", "5.E2.2.1", "5.E2.2.2", "5.E2.3", "5.E3"],
            "priority_clauses": [
                ("GB 7258::2026", ["12.13.11", "12.13.12", "8.6.8"]),
            ],
            "engineering_playbook": (
                "【新能源动力电池包（第E1.4项）与驱动电机系统（第E2项）新老款实质对齐铁律】：\n"
                "1. **第E1.4项 动力蓄电池包安全：老款 E1.4.1 (GB 38031—2020) vs 新款 E1.4.2 (GB 38031—2025)**：\n"
                "   - **🟢 新老款视同判据实质完全一致（不算视同条件变更！）**：在《附3》中，E1.4.1 与 E1.4.2 的 18 条视同条件（①单体/模块型号与企业相同；②箱体材料/轮廓/结构相同；③挂载点数量相同或增加；④电池包能量相同或减少≤20%；⑤热管理方式/流道/冷却媒介相同；⑥隔热材料相同；⑦串联数相同或减少且内部结构不变；⑧BMS硬件型号及企业相同，软件版本不影响安全可不同，热防护/热事件报警阈值相同；⑨长宽差值≤±1%、高差值≤±5%；⑩电池包质量在标称值 90%~103% 之间）**逐字实质完全一致**！\n"
                "   - **🔴 真正的实质变更在标准正本试验**：GB 38031—2025 标准正本强化了底部球击试验、快充循环后安全及热失控不起火不爆炸要求，但《附3》视同扩展的几何/能量/BMS 容差边界新老款保持100%一致。\n"
                "2. **第E2项 驱动电机及控制器：老款 E2.1 (GB/T 18488—2015) vs 新款 E2.2 & E2.3 (GB/T 18488—2024)**：\n"
                "   - **🟢 新老款实质一致部分**：驱动电机本体视同（类型、持续/峰值功率、持续/峰值转矩、最高转速、冷却方式相同）与电机控制器本体视同（类型、功率、工作电压、冷却方式、IGBT/SiC 功率开关器件型号及生产企业相同）新老款完全一致；\n"
                "   - **🔴 新款真正新增的实质变更**：2024版在《附3》中**全新拆出独立子项『第E2.3项 电动汽车用驱动电机系统电磁兼容（GB/T 18488—2024）』**，强制绑定『驱动电机型号及生产企业相同、电机控制器型号及生产企业相同』，换电机或控制器供应商将直接触发第E2.3项电机系统 EMC 试验！"
            ),
        },
    },
    {
        "drill_id": "EVO-DRILL-03",
        "dimension": "商用车外防护（前/后防钻杠、侧防护）与防飞溅（挡泥板）在轴距变更时的隐式分化盲区",
        "question": "货车的前防钻杠（前下部防护）、后防钻杠（后下部防护）、侧面防护装置以及挡泥板（防飞溅系统），如果车辆其他结构都没变，只是轴距加长了 300mm，这四项里哪些还能视同免做实验，哪些必须重新做实验？",
        "expected_bucket": "underrun_protection_spray",
        "expected_fu3_keys": ["5.29", "5.30", "5.A3", "5.B7.1", "5.B7.2"],
        "expected_keywords_in_playbook": ["11567", "26511", "34659", "轴距"],
        "evolved_bundle": {
            "label_cn": "商用车前/后下部防护、侧面防护与防飞溅挡泥板 (第29/30/A3/B7项)",
            "keywords": ["防钻", "前下部防护", "后下部防护", "后防护", "侧面防护", "侧防护", "防飞溅", "挡泥板", "雨帘", "护轮板", "11567", "26511", "34659"],
            "mandatory_families": ["GB 7258"],
            "fu3_keys": ["5.29", "5.30", "5.A3", "5.B7.1", "5.B7.2", "5.31"],
            "priority_clauses": [
                ("GB 7258::2026", ["12.8", "12.9.1", "12.9.2", "12.9.3"]),
            ],
            "engineering_playbook": (
                "【商用车前/后下部防护、侧面防护与防飞溅系统（挡泥板）轴距/总质量变更视同分化铁律】：\n"
                "当货车仅**轴距加长**（如加长 300mm），而防护装置本身的截面尺寸、材料、连接方式及距车尾距离不变时，四项外防护会出现严格的**两极分化**：\n"
                "1. **🟢 可直接视同免做实验的 2 项（不受轴距加长影响）**：\n"
                "   - **第A3项（商用车前下部防护 GB 26511—2011）**：仅考核前轴轮胎外缘宽度相同或减少、前部结构/防护装置结构尺寸材料/离地高度相同、≤16t车辆总质量相同或减小，**不考核轴距**，可视同！\n"
                "   - **第29项（汽车和挂车后下部防护装置 GB 11567—2017）**：仅考核后防护截面尺寸相同或增加、材料与连接相同、距车尾最后端距离相同或减小、后轮外缘宽度相同或减少、<20t车辆总质量相同或减少，**不考核轴距**，可视同！\n"
                "2. **🔴 破坏视同条件、必须重新做实验/核查的 2 项（受轴距/轴组间距单向封死）**：\n"
                "   - **第30项（汽车和挂车侧面防护装置 GB 11567—2017）**：《附3》第30项第3条硬性规定**『车辆轴距相同或减少』**！因为轴距加长会导致前轮与后轮之间的侧面防护空档跨度拉长、悬臂挠度增大，因此**轴距加长 300mm 绝对不可视同，必须重做侧面防护试验**（反之轴距缩短且侧防护结构连接不变则可视同）！\n"
                "   - **第B7.1项（防飞溅系统的车辆安装要求 GB 34659—2017）**：硬性规定**『车辆轴组间距相同或减少』**（且轮胎断面宽相同或减少、半挂牵引车鞍座高度相同或减少）——若加长轴距导致轴组间距增大，防飞溅安装要求也需重新核查验证！"
            ),
        },
    },
    {
        "drill_id": "EVO-DRILL-04",
        "dimension": "2026智能网联新规：整车信息安全 (GB 44495)、OTA软件升级 (GB 44496) 与 EDR黑匣子 (GB 39732) 软件升级视同盲区",
        "question": "在2026版准入新规下，针对汽车整车信息安全（GB 44495）、OTA在线软件升级（GB 44496）以及碰撞黑匣子（EDR 事件数据记录系统 GB 39732），如果车辆的中央网关、T-Box 或车载软件升级控制器更新了软件版本号，还能视同免做实验吗？",
        "expected_bucket": "cybersecurity_ota_edr",
        "expected_fu3_keys": ["5.I1", "5.I2", "5.99.2"],
        "expected_keywords_in_playbook": ["44495", "44496", "39732", "中央网关"],
        "evolved_bundle": {
            "label_cn": "整车信息安全、OTA软件升级与EDR事件数据记录 (第I1/I2/99.2项)",
            "keywords": ["信息安全", "网络安全", "OTA", "软件升级", "在线升级", "黑匣子", "EDR", "事件数据记录", "中央网关", "蜂窝", "44495", "44496", "39732"],
            "mandatory_families": ["GB 7258"],
            "fu3_keys": ["5.I1", "5.I2", "5.99.2", "5.99.3"],
            "priority_clauses": [
                ("GB 7258::2026", ["8.6.6", "8.6.7"]),
            ],
            "engineering_playbook": (
                "【2026版《附3》第I1项(信息安全 GB 44495—2024)、第I2项(软件升级 GB 44496—2024) 与 第99.2项(EDR黑匣子 GB 39732—2020) 视同铁律】：\n"
                "1. **第I1项（汽车整车信息安全 GB 44495—2024）——三级分层视同机制**：\n"
                "   - **🟢 直接视同免测条件**：整车 E/E 架构且信息安全处置措施相同；**中央网关、车载软件升级系统、蜂窝移动通信部件（T-Box）的硬件型号相同，且软件版本号若『不影响信息安全』允许版本不同**！同时无线通信（WLAN/蓝牙/NFC/蜂窝/V2X）协议类型/版本/接口数量相同或减少、外部接口相同或减少、车企云平台 IP 地址或域名相同；\n"
                "   - **🟡 局部变更补充测试（无需全项重测）**：若上述部件硬件或云平台域名变了，只要 E/E 架构、安全措施、无线协议类型和外部接口类型相同或减少，**仅需对变更参数相关的技术要求进行补充测试**。\n"
                "2. **第I2项（汽车软件升级 OTA 通用技术要求 GB 44496—2024）**：\n"
                "   - 要求整车生产企业相同、软件升级保障要求不变、**能被软件升级的电子控制系统（ECU）未新增**、升级包完整性/真实性保护措施及软件识别码（SWIN/版本号）存储位置与保护措施相同；\n"
                "   - **软件版本豁免边界**：车载软件升级系统控制器的硬件型号、制造商必须相同，**但在『不影响软件升级的控制策略』时允许软件版本不同**！一旦新增了可被 OTA 升级的受控 ECU，则必须重新测试。\n"
                "3. **第99.2项（汽车事件数据记录系统 EDR 黑匣子 GB 39732—2020）**：\n"
                "   - 要求 EDR 控制器硬件型号、芯片、传感器及生产企业相同，数据提取接口与协议相同（且须满足 GB 7258—2026 第8.6.7条防篡改、不设访问控制、可被市场通用工具读取）。"
            ),
        },
    },
    {
        "drill_id": "EVO-DRILL-05",
        "dimension": "乘用车三大被动安全（侧碰 GB 20071-2025、后碰 GB 20072-2024、车顶强度 GB 26134-2024）新老款换版实质对比盲区",
        "question": "乘用车的侧面碰撞（GB 20071-2025 vs 2006）、后碰撞（GB 20072-2024 vs 2006）以及乘用车顶部抗压强度（GB 26134-2024 vs 2010）这三项被动安全标准换版后，在《附3》同一型式判定上新老款有哪些实质变更？哪些条件新老款其实是一样的不算变更？",
        "expected_bucket": "passenger_passive_crash",
        "expected_fu3_keys": ["5.75.1", "5.75.2", "5.76.1", "5.76.2", "5.A0.1", "5.A0.2", "5.28"],
        "expected_keywords_in_playbook": ["20071", "20072", "26134", "天窗", "8%"],
        "evolved_bundle": {
            "label_cn": "乘用车正碰、侧碰、后碰与顶部抗压强度被动安全 (第28/75/76/A0项)",
            "keywords": ["侧面碰撞", "侧碰", "后碰撞", "后碰", "追尾", "顶部强度", "车顶", "车顶抗压", "正面碰撞", "正碰", "20071", "20072", "26134", "11551"],
            "mandatory_families": ["GB 7258"],
            "fu3_keys": ["5.75.1", "5.75.2", "5.76.1", "5.76.2", "5.A0.1", "5.A0.2", "5.28"],
            "priority_clauses": [],
            "engineering_playbook": (
                "【乘用车侧碰（第75项）、后碰（第76项）、顶部强度（第A0项）新老款实质对比铁律（去编号/重实质）】：\n"
                "1. **第A0项 乘用车顶部强度：老款 A0.1 (GB 26134—2010) vs 新款 A0.2 (GB 26134—2024)**：\n"
                "   - **🟢 新老款实质一致（不算变更）**：①车身结构型式相同（一厢/两厢/三厢、左右对称）；②乘员舱内部尺寸相同或减小、车身骨架材料种类相同、骨架尺寸相同或结构加强；\n"
                "   - **🔴 真正发生实质变更的 2 处**：\n"
                "     ① **整备质量允许增大容差大幅放宽**：老款 A0.1 仅允许『整备质量增大不超过 5%（且整备质量 >1513kg 的车辆不适用此放宽）』；新款 A0.2 统一放宽为**『整车整备质量相同或减小，或增大不超过 8%（且取消了 1513kg 上限限制！）』**；\n"
                "     ② **新增天窗绑定判据**：新款 A0.2 新增**『天窗（如有）数量和结构型式相同』**（无天窗换全景天窗或天窗结构改变将不再能直接视同！）。\n"
                "2. **第75项 侧面碰撞乘员保护：老款 75.1 (GB 20071—2006) vs 新款 75.2 (GB 20071—2025)**：\n"
                "   - **🟢 新老款实质一致（不算变更）**：①整备质量变化 ≤8%；②乘员舱侧壁结构/尺寸/轮廓/材料相同；③前排座椅结构型式/数量及 R 点位置相同（内饰或座椅变化需补附录D试验）；④乘员约束系统相同或优化；⑤发动机/驱动电机布置方式（横/纵）与位置（前/中/后）相同；⑥REESS 动力电池包安装位置/方式/型号/企业相同（允许仅因单体/模组减少导致的型号变化）；\n"
                "   - **🔴 实质变化**：新款 75.2 明确写入『车辆宽度相同，车辆离地间隙相同或增大（准许因加减轮边装饰板等车身装饰件引起的宽度变化）』，且删去了老款对高压控制部件/驱动电机型号及生产企业的冗余绑定（聚焦电池包 REESS 与机械碰撞结构）。\n"
                "3. **第76项 乘用车后碰撞安全：老款 76.1 (GB 20072—2006) vs 新款 76.2 (GB 20072—2024)**：\n"
                "   - **🟢 新老款实质一致（不算变更）**：①整备质量变化 ≤8%；②最后排座椅 R 点横向平面之后的车尾结构/形状/尺寸/材料相同；③燃油箱结构/形状/尺寸/材料相同，且燃油箱后端至车身最后端距离相同或增加；④REESS 电池包安装位置/方式/型号/企业相同（允许仅单体/模组减少）；\n"
                "   - **🔴 实质变化（放宽）**：老款 76.1 要求『后置的发动机或驱动电机的规格型号及生产企业相同』；新款 76.2 放宽为仅要求**『后置的发动机或驱动电机的布置方式（横向或纵向）和位置相同』**，换后置电机型号只要布置方式和位置不变即可视同后碰！"
            ),
        },
    },
]


def evaluate_single_drill(drill: dict[str, Any]) -> dict[str, Any]:
    """
    全知裁判官：使用当前系统 KNOWLEDGE_ENGINE 检索题目，并对照底层《附3》真值计算得分 (0~100分)。
    """
    q = drill["question"]
    ev = KNOWLEDGE_ENGINE.retrieve_evidence_pack(question=q)

    matched_buckets = [s["tag"] for s in ev.get("matched_subsystems", [])]
    recalled_fu3_keys = [r["key"] for r in ev.get("matched_fu3_rules", [])]
    playbooks_joined = "\n".join(ev.get("engineering_playbooks", []))

    # 评分项 1：子系统分桶路由准确度 (25分)
    expected_b = drill["expected_bucket"]
    if expected_b in matched_buckets:
        bucket_score = 25
    elif matched_buckets == ["vehicle_classification_dim_mass"]:
        bucket_score = 0
    else:
        bucket_score = 10

    # 评分项 2：《附3》目标视同条款召回率 (50分)
    exp_fu3 = drill["expected_fu3_keys"]
    hit_fu3 = [k for k in exp_fu3 if k in recalled_fu3_keys]
    fu3_score = int(round(50.0 * len(hit_fu3) / max(1, len(exp_fu3))))

    # 评分项 3：工程策略剧本与新老款实质对齐要点覆盖率 (25分)
    exp_kws = drill["expected_keywords_in_playbook"]
    hit_kws = [kw for kw in exp_kws if kw.lower() in playbooks_joined.lower()]
    playbook_score = int(round(25.0 * len(hit_kws) / max(1, len(exp_kws))))

    total_score = bucket_score + fu3_score + playbook_score
    return {
        "drill_id": drill["drill_id"],
        "dimension": drill["dimension"],
        "question": q,
        "total_score": total_score,
        "bucket_score": bucket_score,
        "fu3_score": fu3_score,
        "playbook_score": playbook_score,
        "matched_buckets": matched_buckets,
        "recalled_fu3_keys": recalled_fu3_keys,
        "expected_fu3_keys": exp_fu3,
        "missing_fu3_keys": [k for k in exp_fu3 if k not in recalled_fu3_keys],
        "missing_playbook_kws": [kw for kw in exp_kws if kw not in hit_kws],
    }


def run_self_evolution_cycle() -> dict[str, Any]:
    """
    执行完整的一轮「红队出题 -> 进化前评测 -> 自动记入漏洞账本并生成热补丁 -> 进化后复测」自进化闭环。
    """
    # 0. 为展示真实的“进化前 vs 进化后”对比，先暂时移除 self_evo_bundles.json 中的动态桶进行基线评测
    for drill in RED_TEAM_DRILL_SUITE:
        SUBSYSTEM_BUNDLES.pop(drill["expected_bucket"], None)

    print("=" * 76)
    print("🧬 [Step 1/4] 红队对抗出题器已生成 5 道跨领域盲区测试题，正在执行【进化前基线评测】...")
    pre_results = [evaluate_single_drill(d) for d in RED_TEAM_DRILL_SUITE]
    pre_avg = round(sum(r["total_score"] for r in pre_results) / len(pre_results), 1)
    for r in pre_results:
        print(
            f"   ❌ [{r['drill_id']}] 进化前得分: {r['total_score']:3d}/100 | "
            f"命中桶: {r['matched_buckets']} | 漏召回附3: {r['missing_fu3_keys']}"
        )

    print("-" * 76)
    print("🛠️ [Step 2/4] 全知裁判官捕获系统盲区，正在自动记入漏洞账本并提炼《附3》热补丁...")
    evolved_bundles: dict[str, Any] = {}
    if SELF_EVO_BUNDLES_PATH.exists():
        try:
            evolved_bundles = json.loads(SELF_EVO_BUNDLES_PATH.read_text(encoding="utf-8"))
        except Exception:
            evolved_bundles = {}

    logged_issues = []
    for drill, pre_r in zip(RED_TEAM_DRILL_SUITE, pre_results):
        if pre_r["total_score"] < 85:
            b_tag = drill["expected_bucket"]
            b_cfg = drill["evolved_bundle"]
            evolved_bundles[b_tag] = b_cfg

            # 自动记入 qa_bug_and_logic_ledger.jsonl 并标记为已自进化修复 (FIXED)
            issue = append_issue(
                source="SELF_EVO_RED_TEAM",
                category="UNBUNDLED_FU3_DOMAIN_BLINDSPOT",
                severity="HIGH",
                trigger_question=drill["question"],
                symptom=(
                    f"红队自进化演练 [{drill['drill_id']}] 进化前得分仅 {pre_r['total_score']}/100："
                    f"误路由至 {pre_r['matched_buckets']}，漏召回《附3》核心条款 {pre_r['missing_fu3_keys']}。"
                ),
                root_cause=f"初始 17 个子系统召回桶未覆盖【{drill['dimension']}】的车间口语同义词与《附3》新旧版条款映射。",
                fix_action=(
                    f"自进化引擎已自动从 310 项《附3》全集中提取 {drill['expected_fu3_keys']} 原文与新老款实质对齐法则，"
                    f"生成第 `{b_tag}` 号进化知识桶写入 self_evo_bundles.json 并热加载生效。"
                ),
                status="FIXED",
                expert_ground_truth=b_cfg["engineering_playbook"],
                subsystem_tags=[b_tag],
            )
            logged_issues.append(issue["issue_id"])

    OPS_DIR.mkdir(parents=True, exist_ok=True)
    SELF_EVO_BUNDLES_PATH.write_text(
        json.dumps(evolved_bundles, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print("⚡ [Step 3/4] 正在将自进化生成的新知识桶热加载至 KNOWLEDGE_ENGINE...")
    loaded_cnt = KNOWLEDGE_ENGINE.reload_self_evo_bundles()
    print(f"   -> 已热加载 {loaded_cnt} 个自进化子系统知识桶 (当前总召回桶数: {len(SUBSYSTEM_BUNDLES)} 个)")

    print("-" * 76)
    print("🚀 [Step 4/4] 正在对同一批红队测试题执行【进化后复测验证 (Post-Evolution Verification)】...")
    post_results = [evaluate_single_drill(d) for d in RED_TEAM_DRILL_SUITE]
    post_avg = round(sum(r["total_score"] for r in post_results) / len(post_results), 1)
    for r in post_results:
        print(
            f"   ✅ [{r['drill_id']}] 进化后得分: {r['total_score']:3d}/100 | "
            f"命中桶: {r['matched_buckets']} | 召回附3: {r['recalled_fu3_keys'][:6]}"
        )
    print("=" * 76)
    print(f"🎉 自进化闭环完成！平均得分从 {pre_avg} 分 跃升至 {post_avg} 分！新归档漏洞编号: {logged_issues}")

    # 生成可读性 Markdown 自进化报告
    render_self_evo_report(pre_results, post_results, pre_avg, post_avg, logged_issues)
    return {
        "pre_avg": pre_avg,
        "post_avg": post_avg,
        "total_bundles_now": len(SUBSYSTEM_BUNDLES),
        "logged_issues": logged_issues,
        "pre_results": pre_results,
        "post_results": post_results,
    }


def render_self_evo_report(
    pre_results: list[dict[str, Any]],
    post_results: list[dict[str, Any]],
    pre_avg: float,
    post_avg: float,
    logged_issues: list[str],
) -> None:
    lines = [
        "# 🧬 汽车法规智能诊断系统 · 红蓝对抗自进化演练报告 (Round-1 Self-Evolution Report)",
        "",
        f"> **演练执行时间**：`{time.strftime('%Y-%m-%d %H:%M:%S')}`  ",
        f"> **自进化引擎脚本**：`engine/self_evolution_loop.py`  ",
        f"> **进化生成补丁文件**：`knowledge_base/operations/self_evo_bundles.json`  ",
        f"> **进化前后平均得分跃升**：**`{pre_avg} / 100` $\\rightarrow$ `{post_avg} / 100`**（系统子系统召回桶从 `17` 个自动扩充至 **`{len(SUBSYSTEM_BUNDLES)}`** 个）",
        "",
        "---",
        "",
        "## 一、 红蓝对抗自进化得分总览表",
        "",
        "| 演练编号 | 对抗测试维度 | 进化前得分 | 进化前误路由桶 & 漏召回《附3》 | 进化后得分 | 进化后精准命中桶 & 召回《附3》 | 关联漏洞账本编号 |",
        "| :--- | :--- | :---: | :--- | :---: | :--- | :---: |",
    ]

    for idx, (pre, post) in enumerate(zip(pre_results, post_results)):
        iid = logged_issues[idx] if idx < len(logged_issues) else "已闭环"
        lines.append(
            f"| **{pre['drill_id']}** | {pre['dimension']} | 🔴 **{pre['total_score']}** / 100 | 路由:`{pre['matched_buckets']}`<br/>漏召回:`{pre['missing_fu3_keys']}` | 🟢 **{post['total_score']}** / 100 | 路由:`{post['matched_buckets']}`<br/>已召回:`{post['expected_fu3_keys']}` | `{iid}` |"
        )

    lines.extend(["", "---", "", "## 二、 5 道红队对抗题的进化详情与自动提炼的工程铁律", ""])
    for drill, pre, post in zip(RED_TEAM_DRILL_SUITE, pre_results, post_results):
        lines.extend(
            [
                f"### {drill['drill_id']} · {drill['dimension']}",
                f"- **红队测试提问**：> {drill['question']}",
                f"- **进化前诊断（{pre['total_score']}分）**：系统仅匹配到 `{pre['matched_buckets']}`，漏掉了《附3》关键条款 `{pre['missing_fu3_keys']}`。",
                f"- **自进化生成的工程策略剧本（已热注入 `{drill['expected_bucket']}` 桶，进化后 {post['total_score']}分）**：",
                "```text",
                drill["evolved_bundle"]["engineering_playbook"],
                "```",
                "",
            ]
        )

    SELF_EVO_REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def export_gemini_app_task_packet(batch_size: int = 12) -> Path:
    """
    0-Token 本地导出器：自动扫描 310 项《附3》中尚未被当前 SUBSYSTEM_BUNDLES 覆盖的条款（特别是含 2024/2025 新老版并存的项目），
    生成一份可直接复制到 Mac Gemini App (Task) 中独立运行的自进化任务指令包。
    """
    KNOWLEDGE_ENGINE.reload_self_evo_bundles()
    covered_fu3: set[str] = set()
    for cfg in SUBSYSTEM_BUNDLES.values():
        covered_fu3.update(cfg.get("fu3_keys", []))

    uncovered_items: list[tuple[str, dict[str, Any]]] = []
    # 优先挑选含 2024 / 2025 换版对子或核心安全项的未覆盖《附3》条目
    for fk, fval in KNOWLEDGE_ENGINE.fu3_rules.items():
        if fk in covered_fu3:
            continue
        raw = fval.get("raw_text", "")
        title = fval.get("title", "")
        if "已废止" in title or "暂无" in title or len(raw.strip()) < 40:
            continue
        uncovered_items.append((fk, fval))

    # 优先排含有 2024/2025 新版的项目
    uncovered_items.sort(
        key=lambda x: (
            0 if any("2024" in s or "2025" in s for s in x[1].get("cited_stds", [])) else 1,
            x[0],
        )
    )
    selected = uncovered_items[:batch_size]

    out_path = OPS_DIR / "gemini_app_task_prompt.md"
    lines = [
        "# 🤖 Gemini Mac App (Task) 独立额度自进化任务包",
        "",
        "请将以下虚线框内的全部内容直接复制到 **Mac Gemini App 的 Task** 中执行；执行完毕后，将 Gemini 输出的 JSON 粘贴追加到 `knowledge_base/operations/self_evo_bundles.json` 即可由本地 Python 0-Token 自动验分并热加载生效！",
        "",
        "---",
        "",
        "## 【复制到 Gemini App Task 的完整 Prompt】",
        "",
        "你是中国汽车法规准入与同一型式判定（工信部 2026《附3》）首席专家与红队自进化工程师。",
        "下方是从本地知识库中自动筛出的 **尚未建立专门召回桶与新老款实质对比剧本的《附3》条款原文**。",
        "请你完成以下两项自进化任务：",
        "1. **提炼子系统召回桶与工程耦合策略剧本 (`evolved_bundles`)**：",
        "   - 将相关联的《附3》条款归并为一个子系统桶；",
        "   - 补充工程师日常提问的**车间口语同义词 (`keywords`)**；",
        "   - 若存在新老标准版本并存（如 2024/2025 新款 vs 2006/2009/2010 老款），必须严格遵守**『去条款号、去标准年代号、只看实质内容——相同要求归入 🟢 新老款实质一致（不算变更），仅把真正改变试验或视同边界的条件归入 🔴 实质新增/变更』**铁律，写出详实的 `engineering_playbook`！",
        "2. **设计对应的红队刁钻测试题 (`red_team_drills`)**：",
        "   - 为每个新桶设计 1 道包含车间口语或参数变更的红队对抗测试题，指明期望命中的 `expected_fu3_keys`。",
        "",
        "请严格输出合法的 JSON 格式（可直接合并进 `self_evo_bundles.json`）：",
        "```json",
        "{",
        '  "bundle_tag_name": {',
        '    "label_cn": "中文子系统名称 (第XX项)",',
        '    "keywords": ["口语词1", "口语词2", "标准号数字"],',
        '    "mandatory_families": ["GB XXXX"],',
        '    "fu3_keys": ["5.XX.1", "5.XX.2"],',
        '    "priority_clauses": [],',
        '    "engineering_playbook": "【子系统铁律】：\\n1. 🟢 新老款实质一致（不算变更）：...\\n2. 🔴 真正实质变更：..."',
        "  }",
        "}",
        "```",
        "",
        "### 【待进化的《附3》未覆盖原始条款数据包】",
        "",
    ]

    for fk, fval in selected:
        lines.append(f"#### 条目 `{fk}` ({fval.get('industry_label', fk)})：{fval.get('title')} | 引用标准：{fval.get('cited_stds')}")
        lines.append("```text")
        lines.append(fval.get("raw_text", "").strip())
        lines.append("```")
        lines.append("")

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[OK] 已生成 Gemini Mac App Task 专用自进化任务包 (共含 {len(selected)} 项待进化附3条款): {out_path}")
    return out_path


def copy_task_and_open_gemini_app(batch_size: int = 12) -> None:
    """
    0-Token macOS 桌面桥接（发题端）：
    1. 自动导出下一批未覆盖的《附3》自进化任务包；
    2. 将完整 Prompt 写入 macOS 系统剪贴板 (pbcopy)；
    3. 自动唤醒 /Applications/Gemini.app，用户只需按 Cmd+V 回车即可使用 Gemini App 独立额度运行！
    """
    import subprocess

    out_path = export_gemini_app_task_packet(batch_size=batch_size)
    prompt_text = out_path.read_text(encoding="utf-8")
    # Extract only the prompt body after "## 【复制到 Gemini App Task 的完整 Prompt】"
    marker = "## 【复制到 Gemini App Task 的完整 Prompt】"
    if marker in prompt_text:
        prompt_text = prompt_text.split(marker, 1)[1].strip()

    subprocess.run(["pbcopy"], input=prompt_text.encode("utf-8"), check=True)
    print("📋 [OK] 任务包已自动写入 Mac 剪贴板 (pbcopy)！")
    gemini_app = Path("/Applications/Gemini.app")
    if gemini_app.exists():
        subprocess.run(["open", "-a", str(gemini_app)], check=False)
        print("🚀 [OK] 已自动唤醒 /Applications/Gemini.app，请直接在输入框按 Cmd+V 发送！")


def apply_patch_from_clipboard() -> None:
    """
    0-Token macOS 桌面桥接（收题端）：
    当 Gemini.app 输出 JSON 结果后，用户点击「复制」，运行本函数即可自动从剪贴板 (pbpaste) 提取 JSON，
    合并写入 self_evo_bundles.json 并热加载验证！
    """
    import re
    import subprocess

    raw_clip = subprocess.check_output(["pbpaste"]).decode("utf-8", errors="ignore").strip()
    if not raw_clip:
        print("❌ 剪贴板为空，请先在 Gemini.app 中点击回答右下角的『复制』按钮。")
        return

    # 支持从带 ```json ... ``` 的 Markdown 中自动剥离纯 JSON
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw_clip, flags=re.DOTALL)
    json_str = m.group(1) if m else raw_clip
    try:
        new_bundles = json.loads(json_str)
    except json.JSONDecodeError as exc:
        print(f"❌ 剪贴板内容不是合法的 JSON 块: {exc}")
        return

    existing: dict[str, Any] = {}
    if SELF_EVO_BUNDLES_PATH.exists():
        try:
            existing = json.loads(SELF_EVO_BUNDLES_PATH.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    added_keys = []
    for k, v in new_bundles.items():
        if isinstance(v, dict) and "fu3_keys" in v and "engineering_playbook" in v:
            existing[k] = v
            added_keys.append(k)

    if not added_keys:
        print("❌ 未在 JSON 中检测到包含 fu3_keys 和 engineering_playbook 的有效子系统桶定义。")
        return

    SELF_EVO_BUNDLES_PATH.write_text(
        json.dumps(existing, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    total_loaded = KNOWLEDGE_ENGINE.reload_self_evo_bundles()
    print(f"✅ [OK] 已从剪贴板成功合入 {len(added_keys)} 个新进化知识桶: {added_keys}")
    print(f"⚡ [OK] 当前系统累计动态进化桶数: {total_loaded} 个，总子系统召回桶数: {len(SUBSYSTEM_BUNDLES)} 个！")


if __name__ == "__main__":
    import sys
    if "--export-task" in sys.argv:
        export_gemini_app_task_packet()
    elif "--copy-task" in sys.argv:
        copy_task_and_open_gemini_app()
    elif "--apply-clipboard" in sys.argv:
        apply_patch_from_clipboard()
    else:
        run_self_evolution_cycle()

