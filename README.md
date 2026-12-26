# monikalnbo.github.io

基于 **Flask** 的极简纯白个人博客，托管于 **GitHub Pages**：<https://monikalnbo.github.io>

- 本地直接用 `python app.py` 启动 Flask 实时预览；
- 推送 `main` 后，GitHub Actions 运行 `python build.py`（通过 Flask `test_client()` 自动导出静态 HTML 到 `dist/`）并部署到 GitHub Pages。
- 只依赖一个包：`Flask`。不用 Jekyll，不用 Django，不用 Node。

## 如何写新文章

在 `posts/` 目录新建一个 `.md` 文件（推荐命名 `YYYY-MM-DD-slug.md`）：

```markdown
---
title: 文章标题
date: 2026-12-27
tags: [随笔, Rust]
summary: 一句话摘要（可选）
---

正文直接写 Markdown，支持标题、粗体、斜体、引用、列表、表格、代码块和图片。
```

保存后提交推送即可自动发布：

```powershell
git add posts/
git commit -m "post: 文章标题"
git push
```

## 本地预览与构建

```powershell
pip install -r requirements.txt
python app.py      # 本地 Flask 预览 http://127.0.0.1:5000
python build.py    # 导出静态站点到 dist/
```

## 目录结构

```text
├── app.py                   # Flask 主程序（路由 + Markdown 解析 + Jinja2）
├── build.py                 # 通过 Flask test_client() 冻结静态站到 dist/
├── config.json              # 站点标题、副标题、域名
├── requirements.txt         # 仅 Flask
├── posts/                   # Markdown 文章
├── templates/               # Jinja2 模板
├── static/style.css         # 样式表
└── .github/workflows/pages.yml
```
