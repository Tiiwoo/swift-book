import { defineWranglerConfig } from "wrangler/experimental-config";

// 纯静态站点：site/build.sh 生成的 DocC 输出
export default defineWranglerConfig({
  assetsDirectory: "dist",
});
