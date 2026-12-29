# 闲鱼智控 Android App

独立 Android 控制端，连接现有闲鱼监控生产控制台，不在手机本地运行爬虫或 AI 任务。

- HTTPS 访问现有生产控制台。
- Caddy Basic Auth 凭据使用 AndroidX Security Crypto 加密保存在设备本地。
- Web 控制台仍执行自身应用登录校验。
- 总览、监控任务、商品结果、系统设置快捷导航。
- 使用现有 Web API 和 WebSocket，不复制监控业务逻辑。
- 深色科技风原生外壳和 Web 控制台深色样式。
- 不修改服务器、Cookie、数据库或永续机器人服务。

构建命令：gradle --no-daemon :app:assembleDebug

APK 产物：app/build/outputs/apk/debug/app-debug.apk

首次运行需要输入控制台 Basic Auth 凭据，随后在控制台登录页使用应用账号登录。
