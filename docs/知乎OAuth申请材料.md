# Robinet 知乎 OAuth 申请材料（待填写）

知乎官方申请入口：[OAuth 应用集成文档](https://developer.zhihu.com/docs?key=zhihu_oauth_integrated)。申请邮箱为 `openplatform@zhihu.com`。**本文件是邮件草稿，尚未发送；请先确认 WorkBuddy 已公开部署回调路径。**

## 邮件主题

`Robinet 知更智能体申请接入知乎 OAuth 服务`

## 邮件正文草稿

您好，

我们希望为技术教程核验工具 Robinet 知更智能体接入知乎第三方登录，供用户自愿授权后建立站内登录会话。教程搜索使用单独的知乎开放平台 Access Secret，不通过用户 OAuth 令牌调用通用搜索接口。

- 应用名称：Robinet 知更智能体
- 应用简介：帮助读者和作者核对技术教程在指定版本或环境中的适用性，对照官方证据并导出修订报告。
- 产品链接：https://burneko.github.io/Robinet/
- 计划接入的 WorkBuddy 地址：https://robinet-workbench.app.workbuddy.host/?sharecode=JIVTD4AUQX
- 授权回调地址：`https://robinet-workbench.app.workbuddy.host/auth/zhihu/callback`
- 应用图标：附件 `Robinet-方形图标-1024.png`（1024×1024，见提交目录）
- 申请人姓名：【填写】
- 申请人手机号：【填写】
- 申请人知乎个人中心地址：【填写】
- 申请获取的用户权限：仅需完成基本身份确认；不申请邮箱、手机号或公开内容权限。如平台要求必须选择其一，请告知最小可用权限。

烦请提供 `app_id`、`app_key`，并确认授权请求中的 `state` 参数是否会在回调中原样返回。公开文档目前只展示 `authorization_code`；我们的服务端会验证一次性 `state` 后才接受回调。若平台有推荐的登录请求关联方式，也请说明。

谢谢。

## 获批后的配置清单

在 WorkBuddy **服务端 Secret** 设置 `ZHIHU_OAUTH_APP_ID`、`ZHIHU_OAUTH_APP_KEY`，并设置 `ZHIHU_OAUTH_REDIRECT_URI` 为上面完全一致的回调地址。`app_key` 不要放进 GitHub、静态网页、压缩包或聊天消息。先确认 `/api/session` 可访问，再进行一次真实知乎登录与退出测试。
