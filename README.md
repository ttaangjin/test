# Chrome inspect `serve_rev` 404 修复

当你在 `chrome://inspect/#devices` 点击调试后看到类似错误：

```
devtools://devtools/remote/serve_rev/@2d64ccbb0716a9c780633f2f193d3cef31637892/inspector.html?remoteVersion=138.0.7204.179&remoteFrontend=true
HTTP/1.1 404 Not Found
```

一般是 **DevTools 前端版本映射失配**（`serve_rev` 对应资源不存在）或中间代理拦截导致。

本仓库提供一个诊断脚本，可自动给出可用的替代调试链接（`inspector.html?ws=...`），通常可绕过该问题。

## 使用方法

```bash
python3 scripts/devtools_inspect_fix.py --host 127.0.0.1 --port 9222 \
  --failing-url "devtools://devtools/remote/serve_rev/@2d64ccbb0716a9c780633f2f193d3cef31637892/inspector.html?remoteVersion=138.0.7204.179&remoteFrontend=true"
```

脚本会输出：

1. 当前调试端点的 Browser / Protocol 信息  
2. 推荐打开的 URL：`http://<host>:<port>/devtools/inspector.html?ws=...`  
3. `serve_rev` 资源探测结果（是否 404）

## 常见修复动作

1. **优先使用脚本输出的 `inspector.html?ws=...` 链接**，不要依赖报错的 `serve_rev` 链接。  
2. 确保本机 Chrome 与目标（Android WebView / Chrome）主版本尽量接近。  
3. Android 调试前执行端口转发：

   ```bash
   adb forward tcp:9222 localabstract:chrome_devtools_remote
   ```

4. 避免让代理/网关改写调试端口（9222）的请求和响应。  
5. 若仍异常，重启 Chrome 与 adb server，再重新获取 `/json/list`。
