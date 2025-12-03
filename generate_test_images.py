"""生成测试用背景图片（抗锯齿）"""
from PIL import Image, ImageDraw
import random

WIDTH, HEIGHT = 300, 150
SCALE = 2  # 2倍超采样抗锯齿

def generate_gradient_bg(filename, colors):
    """生成渐变背景（抗锯齿）"""
    w, h = WIDTH * SCALE, HEIGHT * SCALE
    img = Image.new('RGB', (w, h))
    draw = ImageDraw.Draw(img)
    for x in range(w):
        r = int(colors[0][0] + (colors[1][0] - colors[0][0]) * x / w)
        g = int(colors[0][1] + (colors[1][1] - colors[0][1]) * x / w)
        b = int(colors[0][2] + (colors[1][2] - colors[0][2]) * x / w)
        draw.line([(x, 0), (x, h)], fill=(r, g, b))
    # 添加一些随机形状增加复杂度
    for _ in range(15):
        x, y = random.randint(0, w), random.randint(0, h)
        r = random.randint(10, 40)
        color = (random.randint(100, 255), random.randint(100, 255), random.randint(100, 255))
        draw.ellipse([x-r, y-r, x+r, y+r], fill=color)
    # 缩小到目标尺寸实现抗锯齿
    img = img.resize((WIDTH, HEIGHT), Image.LANCZOS)
    img.save(filename)

# 生成5张不同颜色的测试背景
color_schemes = [
    [(66, 133, 244), (15, 82, 186)],    # 蓝色
    [(52, 168, 83), (27, 94, 50)],       # 绿色
    [(251, 188, 5), (200, 120, 0)],      # 黄色
    [(234, 67, 53), (150, 30, 30)],      # 红色
    [(142, 68, 173), (90, 40, 110)],     # 紫色
]

for i, colors in enumerate(color_schemes, 1):
    generate_gradient_bg(f'static/backgrounds/bg{i}.png', colors)
    print(f'Generated bg{i}.png')

print('Done!')
