---
title: 零自定义 .h 头文件写一个 C23 图书管理系统
date: 2026-12-25
tags: [C, 架构]
summary: 分享把 DDD 分层搬进纯 C 项目的做法：CLI 与 Win32 GUI 共享核心三层。
---

最近把之前写的 C 语言图书借阅管理系统整理开源了：[c-library-system](https://github.com/monikalnbo/c-library-system)。

一个比较有意思的约束是：**全程不用任何自定义 `.h` 头文件**，只用编译器自带头文件和 `sqlite3`。

## 分层方式

整个项目拆成几个自包含的 `.c` 文件：

| 文件 | 层级 | 职责 |
| :--- | :--- | :--- |
| `domain.c` | 领域层 | 实体、借还/续借规则、模糊查找、手写快排 |
| `sqlite_repo.c` | 基础设施层 | SQLite 建表与增删改查 |
| `app.c` | 应用层 | 登录鉴权与业务用例编排 |
| `cli.c` / `gui.c` | 表现层 | 控制台菜单 vs Win32 原生窗口 |

这样做最直接的好处是：**把 CLI 换成 Win32 图形界面时，核心三层一行代码都不用动**，两份前端直接复用同一个内核。

## 编译与自测

```powershell
mingw32-make cli       # 编译 CLI 版
mingw32-make gui       # 编译 Win32 GUI 版
mingw32-make test      # 跑 SQLite 内存模式与持久化自测
```

后续如果有时间，打算再补一篇关于写小型编译器和视觉小说引擎模块拆分的笔记。
