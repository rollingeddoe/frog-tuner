# 🐸 呱呱调音器 FrogTuner

一只羊毛毡小青蛙抱着吉他，坐在荷叶上悬浮在你的桌面上，帮你调音。
和 [打字小猫](https://github.com/rollingeddoe/typing-cat) 是一家的：同一套羊毛毡画法，眼睛是戳出来的羊毛球，嘴巴是毛线绣的。

![四种状态](preview.png)

![调音的样子](tuning.gif)

| 你弹的音 | 小青蛙 |
| --- | --- |
| 没声音 | 坐在荷叶上轻轻晃，时不时眨眨眼 |
| 偏低 | 头往左歪、撇撇嘴，差得多会冒汗 |
| 偏高 | 头往右歪、嘴巴变成小圆圈，差得多会冒汗 |
| 调准了（±5 音分内保持 0.3 秒） | 眯眼笑、脸红、快速扫弦、冒出小音符，拨片变绿 |

眼睛会一直盯着上面的拨片指针看。

## 下载安装

在仓库的 **Releases** 页面下载：

- **Mac**（Apple 芯片和 Intel 都能用，macOS 12 以上）：`FrogTuner_版本_universal.dmg`
- **Windows**（10 / 11）：`FrogTuner_版本_x64-setup.exe`

不需要装任何开发工具。仓库是私有的，朋友看不到这个页面：你下载后直接发给她就行。

**Mac 第一次打开**：把 FrogTuner 拖进「应用程序」→ 双击打开，提示“无法验证”时点「完成」→ 系统设置 → 隐私与安全性，拉到最下面点 **「仍要打开」** → 允许麦克风。
（没有付费的苹果开发者签名，所以第一次要这样手动放行一次。找不到「仍要打开」的话，在终端运行
`xattr -dr com.apple.quarantine /Applications/FrogTuner.app`。）

**Windows 第一次打开**：蓝色提示框点「更多信息」→「仍要运行」。

## 使用

- **拨一根弦**：上面的圆牌显示音名，拨片指针显示偏多少
- **点顶上的 E A D G B e**：只看某一根弦差多少；再点一次回到自动识别
- **在圆牌上滚动鼠标滚轮**：调基准音 A4（415–466 Hz），双击恢复 440
- **按住小青蛙拖动** 挪位置（会记住，下次打开还在原地）；鼠标移上去，左上角是置顶开关，右上角是关闭

小青蛙只在本机分析声音的音高，不录音、不保存、不上传。

## 发新版本

1. 改 `src-tauri/tauri.conf.json` 里的 `version`（比如 `0.2.0`），提交
2. 在 GitHub 仓库页面点 **Actions → Build app → Run workflow**（或者推一个 `v0.2.0` 标签）
3. 十几分钟后 Releases 里就有新的 dmg 和 exe

## 自己改小青蛙

所有图片都在 `src/felt/`，由 `tools/draw_tuner.py` 画出来再“毡”一遍（`tools/felt.py` 是打字小猫同款的羊毛毡效果）。
颜色、形状、位置都写在 `draw_tuner.py` 里，改完重新生成：

```bash
pip install numpy opencv-python pillow
python3 tools/draw_tuner.py            # 全部重画（约 40 秒）
python3 tools/draw_tuner.py head eyes  # 只重画某几张
python3 tools/draw_icon.py             # 重画 App 图标 → app-icon.png
npx tauri icon app-icon.png            # 生成各个尺寸的图标
```

## 在自己电脑上编译（可选）

需要 Rust（`curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh`）、Node.js 18+，Mac 上还要 `xcode-select --install`。

```bash
npm install
npm run dev      # 开发模式，改了 src/ 里的文件会自动刷新
npm run build    # 打包，结果在 src-tauri/target/release/bundle/
```

只想在浏览器里看看界面：`npm run preview`，打开 <http://localhost:5173/?demo>（会播一段合成的调音过程，不需要麦克风）。

## 文件说明

```
src/                    界面（纯 HTML/CSS/JS，没有任何依赖）
  felt/                 羊毛毡图片（tools/draw_tuner.py 生成）
  sprites.js            每张图在小窗里的位置（也是生成的）
  scene.js              把图片摆好，负责表情切换
  pitch.js              音高检测（McLeod Pitch Method）和音名换算
  tuner.js              麦克风采集、读数平滑、偏高/偏低/准了的判断、演示模式
  main.js               串起来：拖动、置顶、关闭、选弦、调 A4
src-tauri/              Tauri 外壳：透明无边框小窗、启动时放到右下角、麦克风权限
tools/                  画图脚本
.github/workflows/      GitHub 自动编译发布
```

## 常见问题

- **小青蛙没反应**：Mac 去「系统设置 › 隐私与安全性 › 麦克风」确认 FrogTuner 已打开；Windows 去「设置 › 隐私和安全性 › 麦克风」打开“允许桌面应用访问麦克风”。离吉他近一点，一次拨一根弦效果最好。
- **更新版本后又要重新允许麦克风**：没有正式签名的 App，每次更新 macOS 都会当成新 App，再点一次允许就好。
- **耗电**：没声音时几乎不耗电；弹琴时每秒分析 25 次，每次几毫秒。图片都是预先毡好的，动画只是挪动图层。
