---
title: 零自定义 .h 头文件写一个 C23 图书管理系统：DDD 分层与实战取舍
date: 2026-12-25
tags: [C, 架构, SQLite]
summary: 完整拆解 c-library-system 的四层结构：如何不写任何自定义头文件、用纯 C 和 SQLite 把领域规则、持久化与两套前端（CLI + Win32 GUI）彻底解耦。
---

最近把之前做的 C 语言图书借阅管理系统整理开源了：[c-library-system](https://github.com/monikalnbo/c-library-system)。

写这个项目时我给自己定了一个有点“反常规”的约束：**全程不写任何自定义 `.h` 头文件**，只允许 `#include` 编译器自带的头文件和 `<sqlite3.h>`，同时按 **DDD（领域驱动设计）四层结构** 拆成几个独立的 `.c` 文件，并且要求同一套业务内核同时驱动 **中文控制台版（CLI）** 和 **Windows 原生桌面版（Win32 GUI）**。

这篇文章不谈空洞概念，直接聊实际分层怎么落、有哪些容易踩的坑，以及这个设计在什么情况下好用、什么情况下反而是负担。

---

## 一、整体分层与文件职责

项目根目录 `src/` 里一共 7 个源文件，其中核心三层在 CLI 和 GUI 之间**字节级完全相同**：

| 文件 | 层级 | 职责与依赖边界 |
| :--- | :--- | :--- |
| `domain.c` | 领域层 | 实体、错误码、不变量校验、模糊查找、手写快排、馆藏统计。**零 `stdio.h`、零 `sqlite3.h`、零 Win32 API。** |
| `sqlite_repo.c` | 基础设施层 | 仅负责 SQLite 建表、开关库以及 `books` / `members` / `loans` 三张表的增删改查。 |
| `app.c` | 应用层 | 登录鉴权、权限校验，把领域规则和仓储操作串成完整用例。 |
| `cli.c` | 表现层（CLI） | 终端中文菜单、输入解析与格式化输出。 |
| `gui.c` | 表现层（GUI） | `<windows.h>` + `<commctrl.h>` 原生登录窗口与表格主界面。 |
| `main_cli.c` / `main_gui.c` | 装配入口 | 打开 `library.db`、写入演示种子数据、启动前端，以及支持 `--test` 跑内置自测。 |

这样做最爽的验证瞬间是做 GUI 版的时候：**把 `cli.c` 换成 `gui.c`，`domain.c`、`sqlite_repo.c`、`app.c` 一行代码都没有改**，连哈希值都完全一样。

![系统四层 DDD 架构图](/static/images/c-lib-arch.png)

*图：`c-library-system` 的四层依赖关系——表现层可自由替换，核心三层保持零 UI 耦合。*

---

## 二、领域层：把业务规则关在纯函数里

很多人写 C 语言管理系统，习惯把 `if (book.available_copies <= 0) printf("库存不足");` 和 `sqlite3_exec(...)` 混写在同一个 `borrow_book()` 函数里。那样写的后果是：

- 想换界面（从命令行改成 GUI），整份代码得复制重写；
- 想写单元测试，得先想办法模拟键盘输入；
- 想查某个业务规则（比如“单人最多借 3 本”“每笔借阅最多续借 1 次”），得在几百行打印语句里大海捞针。

在 `domain.c` 里，我把所有状态和失败原因都收口成一个统一的错误码枚举 `LibError` 和几个干净的结构体：

```c
typedef enum LibError {
    LIB_OK = 0,
    LIB_ERR_INVALID_ARG,
    LIB_ERR_NOT_FOUND,
    LIB_ERR_ALREADY_EXISTS,
    LIB_ERR_NO_COPIES,
    LIB_ERR_ALL_RETURNED,
    LIB_ERR_BORROW_LIMIT,
    LIB_ERR_ALREADY_RENEWED,
    LIB_ERR_IN_USE,
    LIB_ERR_AUTH,
    LIB_ERR_FORBIDDEN,
    LIB_ERR_DB
} LibError;
```

核心实体（`Book`、`Member`、`Loan`、`LibraryStats`、`AuthSession`）都配有专门的初始化与状态流转函数，并且用 `copy_str_safe()` 保证每一个定长字符串缓冲区永远以 `\0` 结尾、绝不越界：

```c
static void copy_str_safe(char *dst, size_t dst_size, const char *src) {
    if (dst_size == 0) {
        return;
    }
    strncpy(dst, src, dst_size - 1);
    dst[dst_size - 1] = '\0';
}
```

领域层也负责所有不依赖数据库的纯算法：

- **大小写不敏感模糊查找**（`book_search_by_keyword`）：同时匹配书名、作者、ISBN。
- **手写快速排序**（`book_sort_by_popularity`）：按累计借阅次数降序排出热门榜单，直接被 CLI 和 GUI 共同复用。
- **馆藏统计**（`book_compute_stats`）：一次遍历算出馆藏种数、总册数、可借册数、借出册数与累计借阅人次。

![手写快速排序流程图](/static/images/c-lib-quicksort-flow.png)

*图：领域层手写快速排序（QuickSort）按累计借阅次数降序排出热门图书榜。*

---

## 三、基础设施层：SQLite 与 `:memory:` 测试的威力

`sqlite_repo.c` 只对外暴露 `SqliteStore` 句柄以及 `db_open` / `db_close` / `db_save_*` / `db_find_*` / `db_delete_*` 这些读写函数，不夹带任何“能不能借”“最多借几本”的判断。

这么设计带来一个特别实用的副产物：**所有字符串和 SQL 交互都通过参数化 `sqlite3_prepare_v2` 完成，并且 `db_open` 直接接受路径参数。**

- 正常运行时传 `"library.db"`，自动落盘持久化；
- 跑 `--test` 自测时传 `":memory:"`，几毫秒就在内存里建好三张表，测试完关库即销毁，不留垃圾文件。

同时 `main_cli.c` 还额外保留了一段真实的文件持久化往返测试：写入 `build/test_persistence.db` → `db_close` → 重新 `db_open` → 校验读者登录、可借册数、续借后的 `days_limit == 45` 与 `renewed == true` → 删掉临时库文件。这样可以同时保证内存逻辑和落盘读写都没问题。

![内置自动化自测运行结果](/static/images/c-lib-cli-test.png)

*图：运行 `./build/library.exe --test` 一次跑完领域规则、鉴权、用例与 SQLite 往返自测。*

---

## 四、应用层：把规则、鉴权与数据库串成用例

`app.c` 是唯一同时“认识”领域层和仓储层的地方。以一次借书用例 `app_borrow_book` 为例，它负责按严格顺序执行：

1. 检查图书是否存在、读者是否存在；
2. 检查该读者是否已经借了这本书且尚未归还（返回 `LIB_ERR_ALREADY_EXISTS`）；
3. 统计该读者当前在借数量，超过上限直接返回 `LIB_ERR_BORROW_LIMIT`；
4. 调用领域函数扣减可借库存并增加累计借阅次数（库存不足返回 `LIB_ERR_NO_COPIES`）；
5. 创建 `Loan` 实体并写回 SQLite。

同样地，删除图书或读者时，会先校验是否存在未归还的在借记录，有则拒绝删除并返回 `LIB_ERR_IN_USE`。表现层只需要把 `LibError` 传给 `lib_error_str(err)`，就能在命令行打印提示或在 Win32 界面里弹窗，两套前端连错误文案都完全一致。

![借阅业务流程图](/static/images/c-lib-borrow-flow.png)

*图：一次借阅用例 `app_borrow_book` 的完整校验与状态流转。*

---

## 五、实际运行效果：CLI 版与 Win32 GUI 版

同一套核心代码在两套界面上的实际运行截图如下。

### 1. 控制台版（CLI）

普通读者登录、查看馆藏列表与交互菜单：

![CLI 登录与馆藏列表实拍](/static/images/c-lib-cli-login.png)

*图：Windows PowerShell 下 UTF-8 中文控制台登录与馆藏查看。*

管理员登录后的借书、热门图书排行（快排）与馆藏统计：

![CLI 借书、快排与统计实拍](/static/images/c-lib-cli-ops.png)

*图：管理员执行借书（ID=1）、手写快排热门排行与馆藏借出率统计。*

### 2. Win32 原生图形界面版（GUI）

先弹出原生登录窗口，支持普通读者登录、新用户注册与管理员登录：

![Win32 GUI 登录窗口实拍](/static/images/c-lib-gui-login.png)

*图：纯 `<windows.h>` + `<commctrl.h>` 构建的登录窗口。*

进入主界面后，左侧是支持搜索和快排的热门图书表格（点击某一行自动回填图书 ID），右侧集中放图书管理、读者管理与借还续借区，底部状态栏实时刷新馆藏统计：

![Win32 GUI 主界面实拍](/static/images/c-lib-gui-main.png)

*图：Win32 GUI 管理员主界面，实时展示可借/总计、累计借阅与借出率。*

---

## 六、聊聊“零自定义 `.h` 头文件”的真实取舍

平心而论，这个约束**最适合教学演示、课程设计和 2,000～3,000 行以内的中型 C 项目**。

- **优点**：
  - 打开任何一个 `.c` 文件，就能立刻看到它依赖了哪些结构体和外部函数，没有跳来跳去的 `#include` 迷宫；
  - 新手读代码门槛极低，非常适合做架构分层讲解；
  - 在 `gcc -std=c23 -Wall -Wextra -Werror -O2` 下配合 `Makefile`，编译非常干净直接。
- **代价**：
  - 同样的 `typedef struct Book` 和 `extern LibError ...` 需要在多个 `.c` 文件顶部重复声明；
  - 如果后续项目继续膨胀、字段经常变动，漏改某一个 `.c` 文件里的结构体定义会引发极其隐蔽的 ABI 不一致风险——那时候就应该老老实实抽出 `include/domain.h` 和 `include/repo.h` 让编译器统一做类型校验。

所以我的建议很简单：**理解分层思想时用零头文件非常直观；真正长期多人维护的生产级 C 工程，一定要把公共契约放进 `.h` 头文件。**

---

## 七、构建、CI 与跨平台运行

为了让仓库开箱即用，开源整理时顺手把构建和 CI 也补齐了：

- **统一 `Makefile`**：在 Windows（MSYS2 / MinGW-w64）下可同时编译 CLI（`build/library.exe`）与 Win32 GUI（`build/library_gui.exe`），在 Linux / macOS 下自动只构建 CLI 版。
- **严格编译选项**：全量开启 `-std=c23 -Wall -Wextra -Werror -O2`，任何警告直接视为错误。
- **GitHub Actions 双平台校验**：每次 push 自动在 `ubuntu-latest` 跑 CLI 构建与 `--test`，在 `windows-latest`（MSYS2 UCRT64）跑 CLI + Win32 GUI 双目标构建与 `--test`。

```powershell
# Windows (MSYS2 / MinGW)
mingw32-make cli       # 编译 CLI 版
mingw32-make gui       # 编译 Win32 GUI 版
mingw32-make test      # 运行 CLI + GUI 全部内置自测

# Linux / macOS (仅 CLI 版)
make cli && make test
```

> 仓库里的默认账号 `admin / admin123` 和演示用户仅用于本地学习与测试。如果打算改造成真正对外使用的系统，务必加上密码哈希（如 Argon2 / scrypt）和事务回滚保护。

---

## 下一步想做的事

目前 SQLite 里还没有对多表更新显式包裹 `BEGIN IMMEDIATE` / `COMMIT` 事务，密码也是明文存储，后续如果再迭代，打算先补上**事务封装**和**命令行参数化的数据库路径**，顺便把这份架构笔记也补充进仓库文档里。
