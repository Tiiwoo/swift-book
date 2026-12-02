# 仓库说明（给 AI agent）

这是 Apple 官方《The Swift Programming Language》（swiftlang/swift-book）的 fork，
额外维护一份中英双语版。

- `TSPL.docc/`：英文原文，**必须与上游完全一致，不要修改**。
- `translations/zh-Hans/*.po`：中文译文（gettext PO，每个英文段落一个条目）。
- `translations/tspl_i18n.py`：提取、合并、检查、生成工具（只依赖 Python 3 标准库）。
- `site/build/`、`site/dist/`：生成的双语目录和静态站点，不纳入版本控制，不要手动编辑。
- `site/`：部署到 Cloudflare 的配置。

## 常见任务

- **翻译新内容 / 复核**：先读 `translations/TRANSLATING.md` 和 `translations/glossary.md`，
  然后按其中的 todo → apply → check 流程操作。提交前 `check` 必须报告 0 个问题（它会检查英文残留、坏链接、术语和强调样式；fuzzy 条目不计入）。
- **同步上游**：见 `translations/README.md` 的“与上游同步”。
- **构建与部署**：见 `site/README.md`。

不要直接编辑 `.po` 文件的 `msgid`，它们由 `update` 从英文原文生成。
