# BJTU-Watch

北交大本科课余量提醒工具。发现新空位时，程序会尝试把专用 Edge 查询页切到前台，同时在电脑右下角弹窗，并通过 PushPlus 发微信提醒。登录、选课和退课均由你手动完成。

[下载 Windows 版 v2.4](https://github.com/sunandy348/BJTU-Watch/releases/tag/v2.4) · [使用说明与常见问题](./使用说明.md)

## 快速开始

1. 在装有 Edge 的 64 位 Windows 电脑上运行 `BJTU-Watch-2.4.exe`。点击「测试弹窗」可离线预览右下角通知。
2. 每行填写一个课程号。若只关注某个课堂，在课号后加空格和课序号，例如 `A124011B 01`。
3. 点击「打开 MIS」，在打开的 Edge 窗口中自行登录，进入「教务系统 → 课程选课 → 选课 → 选课课堂查询」。保留一个查询标签页。
4. 点击「检查余量」试查。确认结果后，填写个人 PushPlus 令牌，点「测试微信」，收到测试消息后再启动监控。

两个窗口均可最小化。请保持电脑联网、唤醒，并保留查询页。请遵守学校的查询时段和访问频率要求。

## 有新空位时弹出 Edge

此选项默认勾选。正式监控时，每轮发现新空位只唤起一次已有的查询标签页，不额外查询。程序会高亮当前页匹配的课堂并滚动到第一条，其他课程或分页的空位可在浏览器内的临时提示中查看。高亮和提示持续约 30 秒。

如果 Windows 限制前台切换，可从任务栏打开专用 Edge。取消勾选并保存设置后，仍会收到桌面和微信提醒。

## 通知与隐私

启动监控后，首次发现有余量的课堂，或某个课堂从满员变为有空位时，程序会同时提醒桌面和微信。持续有余量时不会反复通知。短暂空位可能发生在两次检查之间，最终结果以教务系统为准。

桌面弹窗默认开启，显示在 Windows 主屏幕右下角，15 秒后自动关闭。点击「查看记录」可还原主窗口。微信发送延迟或重试不影响本轮弹窗，也不会重复弹出同一个提醒。

课程和监控设置保存在本地 `courses.json`，可沿用 v2.3 的配置。PushPlus 令牌仅供本次运行使用，推送内容包含课程号、课序号、余量和时间。请勿上传个人配置、令牌或浏览器登录信息。

## 从源码运行

在 Windows、Python 3.13 和 Microsoft Edge 下测试。以下命令在仓库根目录的 PowerShell 中执行。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe diagnostics.py
.\.venv\Scripts\python.exe app.py
```

`diagnostics.py` 使用离线样例验证查询页识别、课余量读取、提醒去重和课堂高亮，不登录真实教务系统，也不发送微信。

在 Windows 上自行打包时，请把两个浏览器脚本一起打入 EXE。

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe -m PyInstaller --onefile --windowed --name BJTU-Watch-2.4 --add-data "collector.js:." --add-data "highlight.js:." app.py
```
