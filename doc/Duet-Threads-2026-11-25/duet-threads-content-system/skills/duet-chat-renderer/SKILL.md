---
name: duet-chat-renderer
description: 将已确认的左右对话以固定的 Duet 聊天气泡样式确定性渲染为普通 PNG，不调用生成式图片模型。用于制作或修改 Duet 聊天截图、无头像无时间的聊天气泡图、聊天 mockup，或要求沿用已确认的 Duet 紫色、字体、居中方式和抗锯齿效果时。
---

# Duet 聊天气泡渲染

把最终确认的对话排版为 Duet 聊天气泡图。此 Skill 只负责视觉渲染，不自行编造对话内容。

## 使用顺序

1. 如果用户尚未提供最终对话，先通过 `$brand-first-content` 读取品牌策略和案例库，生成文案后再调用 `$threads-humanizer`。
2. 对话确认后，把消息写成 JSON；`side` 只允许 `left` 或 `right`。
3. 运行 `scripts/render_chat.py`。
4. 检查文字、换行、位置、画布尺寸和是否溢出，再交付普通分辨率 PNG。需要后续编辑或印刷时，一并提供 4× PNG。

## 输入格式

```json
{
  "messages": [
    {"side": "right", "text": "are we still on for friday"},
    {"side": "left", "text": "yes"}
  ]
}
```

运行方式：

```bash
python3 scripts/render_chat.py \
  --input /absolute/path/dialogue.json \
  --output-dir /absolute/path/output \
  --name duet-chat
```

输出：

- `duet-chat.png`：1080 × 1350，发布预览版，不附加 Logo 或品牌水印。
- `duet-chat-4x.png`：4320 × 5400，高分辨率母版，不附加 Logo 或品牌水印。

## 已确认样式

以下参数来自用户确认的最终版本，不得自行改成 Instagram 风格或重新猜测：

- 只保留左右聊天气泡；不显示头像、名字、状态栏、时间、通知栏或输入框。
- 白色背景。
- 右侧气泡为纯色 `#7742EA`，不得使用渐变。
- 左侧气泡为 `#F2F1F7`。
- 右侧文字为白色；左侧文字为 `#19191D`。
- 字体使用 `/System/Library/Fonts/HelveticaNeue.ttc` 的 Helvetica Neue Light（font index 7）。
- 字号 43 px；文字按可见字形边界垂直居中，不能只按字体 baseline 对齐。
- 先以 4× 分辨率绘制，再使用 LANCZOS 缩小，避免气泡边缘和文字锯齿。
- 固定布局：左右边距 52 px、最大气泡宽度 790 px、水平内边距 36 px、垂直内边距 24 px、行高 55 px、圆角 42 px、换边间距 24 px、同侧连续消息间距 12 px。
- 2026-11-10 用户更新：不叠加图形 Logo、Duet 文字署名或品牌水印。保留已确认的气泡、字体和颜色；历史 Logo 资产不再是运行依赖，不影响原帖存档中的真实视觉内容。

除非用户明确要求修改视觉规范，否则保持这些参数不变。

## 质量与真实性规则

- 不调用生成式图片模型；使用确定性程序绘制，确保每次输出一致。
- 对话过长导致画布放不下时必须报错，不得裁掉内容或缩小到难以阅读。
- 当前稳定版不支持彩色 emoji；检测到 emoji 或字体无法可靠覆盖的字符时，先提醒用户并改用纯文本，不能输出方框乱码。
- 虚构对话必须称为“概念 mockup”或“示意聊天”，不得冒充真实用户聊天记录。
- 使用真实聊天内容时，删除姓名、头像、联系方式等可识别信息，并确保已有使用权限。
