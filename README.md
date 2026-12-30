# BJTU-Watch

北交大本科课余量提醒工具。用 Microsoft Edge 在教务系统查询指定课程，发现空位后通过 PushPlus 发微信提醒。程序不会自动登录、选课或退课。

[下载 Windows 版 v2.2](https://github.com/sunandy348/BJTU-Watch/releases/tag/v2.2) · [使用说明与常见问题](./使用说明.md)

## 快速开始

1. 在装有 Edge 的 64 位 Windows 电脑上运行 `BJTU-Watch-2.2.exe`。
2. 每行填写一个课程号。若只关注某个课堂，在课号后加空格和课序号，例如 `A124011B 01`。
3. 点击「打开 MIS」，在打开的 Edge 窗口中自行登录，进入「教务系统 → 课程选课 → 选课 → 选课课堂查询」。保留一个查询标签页。
4. 点击「检查余量」试查。确认结果后，填写个人 PushPlus 令牌，点「测试微信」，收到测试消息后再启动监控。

两个窗口均可最小化。请保持电脑联网、唤醒，并保留查询页。请遵守学校的查询时段和访问频率要求。

## 通知与隐私

首次发现余量或某个课堂从满员变为有空位时发送通知。持续有余量时不会重复推送。短暂空位可能发生在两次检查之间，最终结果以教务系统为准。

课程和间隔设置保存在本地 `courses.json`。PushPlus 令牌仅供本次运行使用，推送内容包含课程号、课序号、余量和时间。请勿上传个人配置、令牌或浏览器登录信息。

## 从源码运行

在 Windows、Python 3.13 和 Microsoft Edge 下测试。以下命令在仓库根目录的 PowerShell 中执行。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe diagnostics.py
.\.venv\Scripts\python.exe app.py
```

`diagnostics.py` 使用离线样例验证查询页识别、课余量读取和提醒去重，不登录真实教务系统，也不发送微信。
