---
title: 这几天在 Blood 生态里折腾了什么：索引、五个包，和一款恐怖游戏
date: 2026-12-28
tags: [Blood, 开源, 游戏, 随笔]
summary: 给一门为 AI Agent 而生的新语言做生态索引和基础包，又顺手用它写了一款能在浏览器里玩的第一人称恐怖游戏。
---

这几天主要在折腾一门新语言：[Blood](https://github.com/anomalyco/blood)。它的定位有点特别——代码主要由 AI Agent 来写、来维护，人更多是定方向和验收。语言本身还很早期（pre-alpha），版本迭代很快，几乎一天一个小版本。围绕它，我做了三件事。

---

## 一、awesome-blood：把全网的 Blood 项目收进一个索引

新语言最缺的不是又一个库，而是「到底已经有什么了」。所以我做了一个全网索引：[awesome-blood](https://github.com/monikalnbo/awesome-blood)。

- 每天两次同步：扫 GitHub 上打了 `blood` / `blood-lang` 标签的仓库、带 `package.blood` 的项目、社区清单和 blood.supply 注册表，收进来并按 12 个分类归类；
- 机器可读的 `index.yaml`（不用 JSON），Agent 可以直接消费；
- 每个仓库的星数逐仓核实、跟随改名；
- 版本分类只认显式声明：包里声明了兼容哪个 Blood 版本才标，没声明的一律 `unknown`，不猜；
- 中文版条目描述已经全部译完，未经证实的条目逐个查过 `.blood` 源码证据，证实的标出来，查实无关的移除。

到今天索引里有 2463 条。已经有三位外部贡献者给索引提 PR 并合并了，也和另一位做兼容性验证的朋友互链了——他那边做深度（逐包 CI 实测），我这边做广度（全网收录分类），正好互补。

## 二、五个基础包

生态早期，通用能力最缺。我发了五个包，全部按 Blood 版本逐版对齐、CI 矩阵全绿后才发对应 release：

- [blood-kit](https://github.com/monikalnbo/blood-kit)：通用库，数学/字符串/集合/JSON/时间/加密等按模块导出；
- [blood-graphics](https://github.com/monikalnbo/blood-graphics)：软件图形，渲染/建模/UI；
- [blood-net](https://github.com/monikalnbo/blood-net)：网络层，HTTP/MCP/LLM 协议；
- [blood-agent](https://github.com/monikalnbo/blood-agent)：Agent 应用层，工具/记忆/RAG/工作流；
- [blood-pip](https://github.com/monikalnbo/blood-pip)：pip 形状的包管理器。

目前对齐到 Blood 0.0.24；0.0.25 刚发布，明天跟进（今晚先休息备考）。

## 三、《停电档案馆》：用 Blood 写的 3D 恐怖游戏

索引里收录了一款叫 hell-house 的恐怖游戏，Blood 写逻辑、WebGPU 绘制，我玩过之后决定自己也做一款：[《停电档案馆 Blackout Archive》](https://monikalnbo.github.io/blackout-archive/)，浏览器打开就能玩（需要支持 WebGPU 的 Chrome/Edge）。

玩法：凌晨停电的地下档案馆，第一人称找 5 份档案带回出口。书架间有个东西巡逻，听得见跑步声、看得见手电光，它越近手电闪得越厉害、心跳越快。

技术上学了 hell-house 的架构（素材、剧情、代码全原创）：建模、布置、怪物动画、光源筛选、音频合成全部写在 Blood 里，编译成一个 wasm；网页端只剩最薄的 WebGPU 渲染壳。环境和道具是逐件建模的——书架、目录柜、梯子、吊灯、怪物，没有贴图，材质靠程序化着色。

---

这门语言还很早期，生态也远谈不上成熟，但正因为早期，每补一块都看得见。接下来：跟进 0.0.25、继续每天同步索引、把游戏再打磨一下。先去备考了。
