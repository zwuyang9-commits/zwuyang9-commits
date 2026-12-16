<h1 align="center">Zhang Wuyang</h1>
<p align="center"><strong>莫斯科国立大学空间系学生</strong><br>
Faculty of Space Research · Lomonosov Moscow State University</p>

<p align="center">Robotics &nbsp;·&nbsp; Artificial Intelligence &nbsp;·&nbsp; Raspberry Pi</p>

---

## 我在做什么

| 机器人 · Robotics | 人工智能 · AI | 树莓派 · Raspberry Pi |
| :--- | :--- | :--- |
| 用 ROS 2 和仿真环境学习机器人系统。 | 学习图像处理与计算机视觉，探索离线推理。 | 在树莓派上做传感采集、本地自动化和边缘部署。 |

## 公开项目

### [Orbit Inspector · 室内环境巡检平台](./projects/orbit-inspector)

一个串联 **机器人、AI 和树莓派** 的巡检演示。机器人绕过障碍访问四个站点，采集温湿度并用基线模型标出异常。网页看板支持编辑巡检地图、单步调试、模拟异常注入、设置站点温湿度告警范围、确认告警、按轮次自动停止并存档、导出巡检报告、回放历史路线和对比任务档案。

[运行指南](./projects/orbit-inspector/README.md) · [巡检与异常检测代码](./projects/orbit-inspector/mission.py)

### [Raspberry Pi 本地自动化笔记](https://github.com/zwuyang9-commits/raspberry-pi-mastery-cn)

一套中文树莓派实践项目。从 GPIO 和环境采集出发，逐步搭建局域网 API、离线视觉和自动化规则，再加入运行状态监控、审计和备份。多数模块可以先用模拟模式在电脑上运行。

[![CI](https://github.com/zwuyang9-commits/raspberry-pi-mastery-cn/actions/workflows/ci.yml/badge.svg)](https://github.com/zwuyang9-commits/raspberry-pi-mastery-cn/actions/workflows/ci.yml)
[![CodeQL](https://github.com/zwuyang9-commits/raspberry-pi-mastery-cn/actions/workflows/codeql.yml/badge.svg)](https://github.com/zwuyang9-commits/raspberry-pi-mastery-cn/actions/workflows/codeql.yml)

| 我想了解 | 从这里开始 |
| --- | --- |
| 手边没有树莓派 | [在电脑上运行演示](https://github.com/zwuyang9-commits/raspberry-pi-mastery-cn#先在电脑上跑起来) |
| 按顺序做实验 | [课程路线](https://github.com/zwuyang9-commits/raspberry-pi-mastery-cn/blob/main/docs/CURRICULUM.md) |
| 部署到树莓派 | [长期运行与局域网部署](https://github.com/zwuyang9-commits/raspberry-pi-mastery-cn/blob/main/docs/DEPLOYMENT.md) |
| 查看真机验证范围 | [树莓派 5 实机测试记录](https://github.com/zwuyang9-commits/raspberry-pi-mastery-cn/blob/main/docs/real-device-validation.md) |
| 下载发布版本 | [Releases](https://github.com/zwuyang9-commits/raspberry-pi-mastery-cn/releases) |

在项目记录的一次树莓派 5 软件回归中，266 项测试通过。USB 摄像头已跑通离线视觉链路，GPIO 和温湿度传感器仍使用模拟或替身测试。


<p align="center"><img src="./assets/workbench.svg" width="720" alt="树莓派工作台插画" /></p>

## 常用工具

`ROS 2` · `Python` · `FastAPI` · `pytest` · `Ruff` · `GitHub Actions` · `Linux` · `Raspberry Pi`
