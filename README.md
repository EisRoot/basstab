# basstab

## THERE THERE 贝斯跟弹谱

克隆后直接用浏览器打开 `output/Play-Bass.html`。七首视频、谱子和播放器已包含在仓库中，跟弹无需安装 Python。制谱脚本另需原始录音、模型和工作区数据。

[完整离线包](https://github.com/EisRoot/basstab/releases/download/v1.0.0/Bass-Set.zip) · [单曲谱与可编辑文件](https://github.com/EisRoot/basstab/releases/download/v1.0.0/Bass-Scores.zip) · [合订谱 PDF](output/pdf/Bass-Collection.pdf)

## 七首四弦校订版

在工作区打开 `output/pdf/Bass-Collection.pdf` 即可查看 28 页的 A4 五线谱与四线谱。目录按曲名跳转，分段书签带视频时间。七首各自的 PDF、GP5、MusicXML、MIDI 和逐音表也可通过上面的分谱压缩包下载。

要跟弹，可直接使用练习页，或将完整离线包 `Bass-Set.zip` 完整解压，打开其中的 `Play-Bass.html`。选择曲目，点「首音前一小节」听预备拍。输入小节号后可跳转或循环 4 小节。自选片段用起点 A、终点 B。播放器使用相对路径，离线使用时请保留解压后的目录结构。

四弦从低到高调为 E1、A1、D2、G2，E1 至 B1 全部在第 4 弦。谱面以十六分音符为主量化，保留附点、三连音、弱起和跨小节延音。七首使用各自的拍号与速度图，分曲视频保留原声，第一拍在视频 0.120 秒。可编辑文件从第 1 小节第 1 拍开始。录音中的低音延响、八度叠加和快速重复音有听辨误差，详见压缩包内的使用说明。

## 校订版的制作与核对

校订版使用本次录音专属的小节和速度信息。校订源数据、录音与成品保留在私有工作区。`work/score2/source.json` 指向最初导入的录音任务，谱面、指法和节拍在 `work/score2/charts`、`work/score2/results` 及 `studio.py` 中。另建自动识别稿会保留现有文件。

- `./runpy engrave.py` 与 `./runpy songbook.py` 依次完成 LilyPond 排版、分谱和合订本。`./runpy inspect_print.py --full` 逐行核对成品四线谱、奏法和时间标记。
- `./runpy editable.py` 输出 GP5、MIDI 与 CSV，`./runpy xmltab.py` 输出 MusicXML。`node verify_score.mjs` 用工作区内的 alphaTab 回读两种可编辑谱，逐音核对时值、弦号和品位。
- `./runpy release.py` 生成七首 MP4，附分段章节，并核对音频同步。`./runpy verify_render.py` 对实际解码画面的每个起音检查谱面和指板高亮。
- `./runpy deliver.py` 核对文件、生成练习页和两个压缩包。`./runpy verify_player.py` 用本地临时服务测试练习页和解压后的文件。`./runpy deliver.py --activate` 切换当前练习页，`./runpy verify_player.py --deployed --ui` 检查正在运行的版本。

## 自动识别与导入

在私有工作区的导入页选择整段排练录音。分段依据包括静音、数拍和截图中各片段的相对宽度。第七首保留至音频结尾。七首分别输出 1920 × 1080、25 帧每秒的 H.264 / AAC MP4。原速音频保留左右声道，开头直接进入的曲目另加两秒无声预备时间。

如果录音本来就是七个文件，可按演出顺序一起选中。多份连续音频可在设置里选“按选择顺序拼接”。如需通过聊天发送大文件，可用 `MP3-splitter.html` 在本机按 MP3 帧分段。所有分段按编号拼接后可恢复原始文件。

### 自动识别稿的读谱方式

- 谱面按时间比例排布。亮绿色标出正在弹奏的音，横线表示估计的延音范围。数字是品位，0 表示空弦。
- 第 1 弦在上方。默认优先 E A D G，按录音中的最低音选用 Drop D 或五弦调弦。相同音高可能对应多种按法。画面给出便于衔接的建议指法。
- 指板上的绿点是当前音，蓝圈是下一音。橙点提示听辨不确定。遇到节拍不稳定的段落，谱面可以用秒数定位。
- 页面播放器支持变速与 A–B 循环。每个视频另有逐音 CSV，表中时间已计入预备时间。
- 此流程提取主要的单音贝斯声部。混音串音、双音、滑音和极快的装饰音仍需对照原录音核实。纯节拍或无低音的录音无法据此还原缺失的贝斯。

## 工作区目录

- `work/inbox` 保存经私有页面明确选择的音频。
- `work/jobs` 保存分界、声道判断、音高与验证记录。
- `outputs` 存放每次制作的视频、逐音表与压缩包。
- `work/test` 只用于测试。版式示例使用人工构造的独立校准音和节拍，不含用户录音。

## 技术检查

处理在工作区内完成。推理使用本地的 Demucs、SwiftF0 和 Basic Pitch 模型。程序从连续音频按采样位置读取各段，使用逐帧音高证据和瞬态检测判断起音、持续与休止，并在同音异弦的候选位置间选择指法。输出后检查音视频时长、编码、解码和音频波形对齐。

用 `./runpy checks.py` 检查分曲、节拍、左右声道、音高与指法。用 `./runpy checks.py --preview` 重新制作校准音示例。导入页入口为 `server.py`。本地推理环境、模型、音频和生成物均不纳入 Git。
