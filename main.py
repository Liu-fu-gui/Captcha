import secrets
import time
import hashlib
import base64
import io
import os
import random
from typing import Optional
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from PIL import Image, ImageDraw

app = FastAPI(title="滑块验证服务")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 内存存储（生产环境应使用Redis）
captcha_store: dict[str, dict] = {}
ticket_store: dict[str, dict] = {}  # 存储已验证的ticket

# 配置
CAPTCHA_WIDTH = 300  # 背景宽度
CAPTCHA_HEIGHT = 150  # 背景高度
SLIDER_SIZE = 60  # 滑块尺寸
TOLERANCE = 5  # 位置容差(像素)
EXPIRE_SECONDS = 120  # 验证码过期时间
TICKET_EXPIRE = 300  # ticket有效期(秒)
BG_DIR = "static/backgrounds"


class CaptchaResponse(BaseModel):
    token: str
    bg_image: str  # 带缺口的背景图 base64
    slider_image: str  # 滑块图 base64
    y: int  # 滑块垂直位置


class VerifyRequest(BaseModel):
    token: str
    x: int
    track: Optional[list[dict]] = None


class VerifyResponse(BaseModel):
    success: bool
    ticket: Optional[str] = None
    message: str


class TicketCheckRequest(BaseModel):
    ticket: str


class TicketCheckResponse(BaseModel):
    valid: bool
    message: str


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def create_puzzle_mask(size: int, shape_type: int = 0) -> Image.Image:
    """创建经典拼图形状蒙版（抗锯齿）- 多种样式"""
    scale = 4
    s = size * scale
    mask = Image.new('L', (s, s), 0)
    draw = ImageDraw.Draw(mask)

    # 参数
    r = 8 * scale  # 凸起圆半径
    neck_w = 6 * scale  # 颈部半宽
    margin = r + 2 * scale

    # 主体区域
    left, top = margin, margin
    right, bottom = s - margin, s - margin
    cx, cy = s // 2, s // 2

    def tab_out(side):
        """画凸出"""
        if side == 'right':
            draw.rectangle([right, cy - neck_w, right + r, cy + neck_w], fill=255)
            draw.ellipse([right, cy - r, right + 2 * r, cy + r], fill=255)
        elif side == 'left':
            draw.rectangle([left - r, cy - neck_w, left, cy + neck_w], fill=255)
            draw.ellipse([left - 2 * r, cy - r, left, cy + r], fill=255)
        elif side == 'top':
            draw.rectangle([cx - neck_w, top - r, cx + neck_w, top], fill=255)
            draw.ellipse([cx - r, top - 2 * r, cx + r, top], fill=255)
        elif side == 'bottom':
            draw.rectangle([cx - neck_w, bottom, cx + neck_w, bottom + r], fill=255)
            draw.ellipse([cx - r, bottom, cx + r, bottom + 2 * r], fill=255)

    def tab_in(side):
        """画凹进"""
        if side == 'right':
            draw.rectangle([right - r, cy - neck_w, right, cy + neck_w], fill=0)
            draw.ellipse([right - 2 * r, cy - r, right, cy + r], fill=0)
        elif side == 'left':
            draw.rectangle([left, cy - neck_w, left + r, cy + neck_w], fill=0)
            draw.ellipse([left, cy - r, left + 2 * r, cy + r], fill=0)
        elif side == 'top':
            draw.rectangle([cx - neck_w, top, cx + neck_w, top + r], fill=0)
            draw.ellipse([cx - r, top, cx + r, top + 2 * r], fill=0)
        elif side == 'bottom':
            draw.rectangle([cx - neck_w, bottom - r, cx + neck_w, bottom], fill=0)
            draw.ellipse([cx - r, bottom - 2 * r, cx + r, bottom], fill=0)

    # 画主体
    draw.rectangle([left, top, right, bottom], fill=255)

    # 8种样式组合
    patterns = [
        [('out', 'right')],  # 右凸
        [('out', 'right'), ('in', 'left')],  # 右凸左凹
        [('out', 'right'), ('out', 'top')],  # 右凸上凸
        [('out', 'right'), ('in', 'top')],  # 右凸上凹
        [('out', 'right'), ('in', 'left'), ('out', 'top')],  # 右凸左凹上凸
        [('out', 'right'), ('in', 'left'), ('in', 'bottom')],  # 右凸左凹下凹
        [('out', 'right'), ('out', 'top'), ('in', 'bottom')],  # 右凸上凸下凹
        [('out', 'right'), ('in', 'left'), ('out', 'top'), ('in', 'bottom')],  # 四边
    ]

    for mode, side in patterns[shape_type % len(patterns)]:
        if mode == 'out':
            tab_out(side)
        else:
            tab_in(side)

    return mask.resize((size, size), Image.LANCZOS)


def generate_captcha_images(bg_path: str, target_x: int, target_y: int):
    """生成带缺口的背景图和滑块图"""
    bg = Image.open(bg_path).convert('RGBA')

    # 随机选择一种形状
    shape_type = random.randint(0, 14)
    mask = create_puzzle_mask(SLIDER_SIZE, shape_type)

    # 切出滑块
    slider = Image.new('RGBA', (SLIDER_SIZE, SLIDER_SIZE), (0, 0, 0, 0))
    slider_region = bg.crop((target_x, target_y, target_x + SLIDER_SIZE, target_y + SLIDER_SIZE))
    slider.paste(slider_region, mask=mask)

    # 给滑块加边框（简单描边效果）
    for i in range(SLIDER_SIZE):
        for j in range(SLIDER_SIZE):
            if mask.getpixel((i, j)) > 128:
                # 检查边缘
                is_edge = False
                for di, dj in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
                    ni, nj = i + di, j + dj
                    if 0 <= ni < SLIDER_SIZE and 0 <= nj < SLIDER_SIZE:
                        if mask.getpixel((ni, nj)) < 128:
                            is_edge = True
                            break
                    else:
                        is_edge = True
                if is_edge:
                    slider.putpixel((i, j), (255, 255, 255, 255))

    # 在背景上画缺口（白色半透明）
    bg_with_hole = bg.copy()
    hole_overlay = Image.new('RGBA', (SLIDER_SIZE, SLIDER_SIZE), (255, 255, 255, 180))
    bg_with_hole.paste(hole_overlay, (target_x, target_y), mask=mask)

    # 转为base64
    def to_base64(img: Image.Image) -> str:
        buffer = io.BytesIO()
        img.save(buffer, format='PNG')
        return base64.b64encode(buffer.getvalue()).decode()

    return to_base64(bg_with_hole), to_base64(slider)


def analyze_track(track: list[dict]) -> bool:
    """简单的轨迹分析，检测是否为机器人"""
    if not track or len(track) < 5:
        return False
    intervals = []
    for i in range(1, len(track)):
        intervals.append(track[i].get('t', 0) - track[i - 1].get('t', 0))
    if not intervals:
        return False
    if len(set(intervals)) == 1 and len(intervals) > 3:
        return False
    return True


@app.get("/api/captcha", response_model=CaptchaResponse)
async def get_captcha():
    """生成滑块验证码"""
    # 随机选择背景图
    bg_files = [f for f in os.listdir(BG_DIR) if f.endswith(('.png', '.jpg', '.jpeg'))]
    if not bg_files:
        raise HTTPException(status_code=500, detail="没有可用的背景图片")
    bg_path = os.path.join(BG_DIR, random.choice(bg_files))

    # 随机生成目标位置
    target_x = secrets.randbelow(CAPTCHA_WIDTH - SLIDER_SIZE * 2) + SLIDER_SIZE
    target_y = secrets.randbelow(CAPTCHA_HEIGHT - SLIDER_SIZE - 20) + 10

    # 生成图片
    bg_base64, slider_base64 = generate_captcha_images(bg_path, target_x, target_y)

    token = generate_token()
    captcha_store[token] = {
        "target_x": target_x,
        "created_at": time.time(),
    }

    # 清理过期验证码
    current_time = time.time()
    expired = [k for k, v in captcha_store.items() if current_time - v["created_at"] > EXPIRE_SECONDS]
    for t in expired:
        del captcha_store[t]

    return CaptchaResponse(token=token, bg_image=bg_base64, slider_image=slider_base64, y=target_y)


@app.post("/api/verify", response_model=VerifyResponse)
async def verify_captcha(req: VerifyRequest):
    """验证滑块位置"""
    captcha = captcha_store.get(req.token)
    if not captcha:
        raise HTTPException(status_code=400, detail="验证码无效或已过期")

    if time.time() - captcha["created_at"] > EXPIRE_SECONDS:
        del captcha_store[req.token]
        raise HTTPException(status_code=400, detail="验证码已过期")

    target_x = captcha["target_x"]
    if abs(req.x - target_x) > TOLERANCE:
        return VerifyResponse(success=False, message="验证失败，请重试")

    if req.track and not analyze_track(req.track):
        return VerifyResponse(success=False, message="检测到异常行为")

    del captcha_store[req.token]
    ticket = hashlib.sha256(f"{req.token}{time.time()}".encode()).hexdigest()[:32]

    # 存储ticket供后续验证
    ticket_store[ticket] = {"created_at": time.time()}

    return VerifyResponse(success=True, ticket=ticket, message="验证成功")


@app.post("/api/check-ticket", response_model=TicketCheckResponse)
async def check_ticket(req: TicketCheckRequest):
    """验证ticket有效性（供客户后端调用）"""
    ticket_data = ticket_store.get(req.ticket)

    if not ticket_data:
        return TicketCheckResponse(valid=False, message="ticket无效")

    if time.time() - ticket_data["created_at"] > TICKET_EXPIRE:
        del ticket_store[req.ticket]
        return TicketCheckResponse(valid=False, message="ticket已过期")

    # ticket一次性使用，验证后删除
    del ticket_store[req.ticket]

    # 清理过期ticket
    current = time.time()
    expired = [k for k, v in ticket_store.items() if current - v["created_at"] > TICKET_EXPIRE]
    for t in expired:
        del ticket_store[t]

    return TicketCheckResponse(valid=True, message="验证通过")


@app.get("/")
async def index():
    return FileResponse("static/demo.html")


app.mount("/static", StaticFiles(directory="static"), name="static")

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=80)
