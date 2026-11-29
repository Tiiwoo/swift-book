# 部署到 Cloudflare

双语版是纯静态的 DocC 站点，部署为一个只托管静态资源的 Cloudflare Worker（Workers Static Assets）。

## 本地构建与预览

```sh
site/build.sh                                  # 生成 site/dist（需要 python3 和 docc/Xcode）
cd site && npm install && npx wrangler dev --assets dist   # http://localhost:8787
```

`build.sh` 依次：临时生成“语法总结”一章 → `tspl_i18n.py build` 生成双语目录到 `site/build/` →
`docc convert` 输出静态站点 → 复制 `_headers`（缓存）、`_redirects`（`/` 跳转到目录页）和 `static/` 里的 Swift 图标。

## 首次部署（手动）

```sh
cd site
npm install
npx cf auth login                              # 浏览器登录 Cloudflare
npx cf deploy                                  # 部署为 swift-book-zh-hans.<你的子域>.workers.dev
```

自定义域名：在 Cloudflare 控制台 → Workers → swift-book-zh-hans → Settings → Domains & Routes 添加。

## 自动部署（GitHub Actions）

`.github/workflows/deploy-zh-hans.yml` 在 `zh-Hans-bilingual` 分支有推送时自动构建并部署。
需要在 GitHub 仓库 Settings → Secrets and variables → Actions 中添加：

- `CLOUDFLARE_API_TOKEN`：在 Cloudflare 控制台 → My Profile → API Tokens 创建，
  使用 “Edit Cloudflare Workers” 模板即可。
- `CLOUDFLARE_ACCOUNT_ID`：Cloudflare 控制台首页右侧的 Account ID。
