#!/usr/bin/env python3
"""把 particles.csv 渲染成四格 PNG 预览：3D 斜视 + 俯视 XY + 前视 XZ + 侧视 YZ。

只读取 CSV / summary.json，复用 validate_csv.py 的独立解析与几何校验，
不导入 granpack 引擎，不改变任何数据契约。

退出码：
  0  预览已生成且独立几何校验通过
  1  预览已生成但独立几何校验失败（图中红色 FAIL，便于排查）
  2  输入错误（未写出预览）
"""
from __future__ import annotations

import argparse
import io
import json
import math
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import validate_csv as validator  # noqa: E402

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

WIDTH = 1600
HEIGHT = 1120
MARGIN = 28
HEADER_H = 82
FOOTER_H = 40
PANEL_GAP = 16

BG = (244, 246, 250)
PANEL_BG = (255, 255, 255)
PANEL_BORDER = (226, 232, 240)
TEXT = (15, 23, 42)
MUTED = (71, 85, 105)
GRID = (226, 232, 240)
BOX_FAR = (203, 213, 225)
BOX_NEAR = (100, 116, 139)
AXIS = (100, 116, 139)
PASS_COLOR = (22, 163, 74)
FAIL_COLOR = (220, 38, 38)
HIGHLIGHT = (250, 204, 21)

# 3D 正交投影相机方向（从目标指向相机）
AZIMUTH_DEG = -55.0
ELEVATION_DEG = 25.0

# 按 z/Lz 着色：深蓝 → 青 → 琥珀 → 橙
COLOR_STOPS: list[tuple[float, tuple[int, int, int]]] = [
    (0.00, (37, 99, 235)),
    (0.33, (8, 145, 178)),
    (0.66, (234, 179, 8)),
    (1.00, (234, 88, 12)),
]


# --------------------------------------------------------------------------- 基础工具


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="颗粒堆积 CSV 四格可视化预览生成器")
    parser.add_argument("csv_path", help="particles.csv 路径")
    parser.add_argument("--summary", help="summary.json 路径（默认取同目录 summary.json）")
    parser.add_argument(
        "--box",
        nargs=3,
        type=float,
        metavar=("LX", "LY", "LZ"),
        help="箱体尺寸，覆盖 summary 中的 box_size",
    )
    parser.add_argument("--tol", type=float, default=1e-9, help="相对容差，默认 1e-9")
    parser.add_argument("--out", help="输出 PNG 路径（默认 CSV 同目录 preview.png）")
    return parser.parse_args(argv)


def _force_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    names = (
        ["arialbd.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf"]
        if bold
        else ["arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"]
    )
    candidates: list[str] = []
    if sys.platform == "win32":
        windir = Path("C:/Windows/Fonts")
        candidates.extend(str(windir / n) for n in names)
    candidates.extend(
        [
            f"/usr/share/fonts/truetype/dejavu/{n}" for n in names
        ]
    )
    candidates.extend(
        [
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        ]
    )
    for path in candidates:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # 老版本 Pillow
        return ImageFont.load_default()


def _fmt(value: float, digits: int = 3) -> str:
    if value is None or not math.isfinite(value):
        return "n/a"
    return f"{value:.{digits}g}"


def _hex(color: tuple[int, int, int]) -> tuple[int, int, int]:
    return color


def _lerp_color(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = min(1.0, max(0.0, t))
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))  # type: ignore[return-value]


def height_color(t: float) -> tuple[int, int, int]:
    t = min(1.0, max(0.0, t))
    for (t0, c0), (t1, c1) in zip(COLOR_STOPS, COLOR_STOPS[1:]):
        if t <= t1:
            return _lerp_color(c0, c1, (t - t0) / (t1 - t0) if t1 > t0 else 0.0)
    return COLOR_STOPS[-1][1]


def _blend_white(color: tuple[int, int, int], amount: float) -> tuple[int, int, int]:
    return _lerp_color(color, (255, 255, 255), amount)


def _darken(color: tuple[int, int, int], factor: float = 0.55) -> tuple[int, int, int]:
    return tuple(int(round(c * factor)) for c in color)  # type: ignore[return-value]


def _draw_sphere(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    r: float,
    base: tuple[int, int, int],
) -> None:
    """用实心圆 + 两层偏移高光模拟球体，全部是 O(1) 的 Pillow 图元。"""
    r = max(r, 0.8)
    # 底座圆
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=base)
    if r >= 3.0:
        # 大高光（偏左上）
        r1 = r * 0.52
        c1x, c1y = cx - r * 0.32, cy - r * 0.32
        draw.ellipse([c1x - r1, c1y - r1, c1x + r1, c1y + r1], fill=_blend_white(base, 0.38))
        # 小高光
        r2 = r * 0.24
        c2x, c2y = cx - r * 0.40, cy - r * 0.40
        draw.ellipse([c2x - r2, c2y - r2, c2x + r2, c2y + r2], fill=_blend_white(base, 0.72))
    outline = _darken(base, 0.55)
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=outline, width=max(1, int(round(r * 0.045))))


# --------------------------------------------------------------------------- 投影与面板


class Projection:
    """把一个视图的 3D 坐标映射到 2D 像素，并给出用于画家算法的深度。"""

    def __init__(self, right: tuple[float, float, float], up: tuple[float, float, float],
                 view: tuple[float, float, float]):
        self.right = right
        self.up = up
        self.view = view  # 从目标指向相机

    def project(self, p: tuple[float, float, float]) -> tuple[float, float, float]:
        return (
            p[0] * self.right[0] + p[1] * self.right[1] + p[2] * self.right[2],
            p[0] * self.up[0] + p[1] * self.up[1] + p[2] * self.up[2],
            p[0] * self.view[0] + p[1] * self.view[1] + p[2] * self.view[2],
        )


def _camera_basis() -> Projection:
    az = math.radians(AZIMUTH_DEG)
    el = math.radians(ELEVATION_DEG)
    view = (math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el))
    # right = normalize(cross(world_up, view))
    rx, ry, rz = -view[1], view[0], 0.0
    rn = math.sqrt(rx * rx + ry * ry + rz * rz)
    right = (rx / rn, ry / rn, rz / rn)
    # up = cross(view, right)
    ux = view[1] * right[2] - view[2] * right[1]
    uy = view[2] * right[0] - view[0] * right[2]
    uz = view[0] * right[1] - view[1] * right[0]
    un = math.sqrt(ux * ux + uy * uy + uz * uz)
    up = (ux / un, uy / un, uz / un)
    return Projection(right, up, view)


def _box_corners(box: tuple[float, float, float]) -> list[tuple[float, float, float]]:
    lx, ly, lz = box
    return [
        (0.0, 0.0, 0.0),
        (lx, 0.0, 0.0),
        (lx, ly, 0.0),
        (0.0, ly, 0.0),
        (0.0, 0.0, lz),
        (lx, 0.0, lz),
        (lx, ly, lz),
        (0.0, ly, lz),
    ]


BOX_EDGES = [
    (0, 1), (1, 2), (2, 3), (3, 0),
    (4, 5), (5, 6), (6, 7), (7, 4),
    (0, 4), (1, 5), (2, 6), (3, 7),
]


def _draw_panel_frame(draw: ImageDraw.ImageDraw, rect: tuple[int, int, int, int]) -> None:
    draw.rounded_rectangle(rect, radius=12, fill=PANEL_BG, outline=PANEL_BORDER, width=1)


def _draw_tick_labels_2d(
    draw: ImageDraw.ImageDraw,
    font: ImageFont.ImageFont,
    left: float,
    top: float,
    width: float,
    height: float,
    horizontal_len: float,
    vertical_len: float,
    horizontal_name: str,
    vertical_name: str,
) -> None:
    # 水平轴：0、中点、全长
    for frac in (0.0, 0.5, 1.0):
        x = left + width * frac
        draw.line([(x, top + height), (x, top + height + 4)], fill=AXIS, width=1)
        label = _fmt(horizontal_len * frac)
        draw.text((x, top + height + 6), label, font=font, fill=MUTED, anchor="ma")
    # 垂直轴：0、中点、全长
    for frac in (0.0, 0.5, 1.0):
        y = top + height - height * frac
        draw.line([(left - 4, y), (left, y)], fill=AXIS, width=1)
        label = _fmt(vertical_len * frac)
        draw.text((left - 8, y), label, font=font, fill=MUTED, anchor="rm")
    draw.text((left + width / 2, top - 18), horizontal_name, font=font, fill=MUTED, anchor="ma")
    draw.text((left - 40, top - 18), vertical_name, font=font, fill=MUTED, anchor="ma")


def _render_2d_panel(
    draw: ImageDraw.ImageDraw,
    rect: tuple[int, int, int, int],
    title: str,
    spheres: list[tuple[float, float, float, float]],
    box: tuple[float, float, float],
    axes: tuple[int, int, int],
    horizontal_name: str,
    vertical_name: str,
    fonts: dict[str, ImageFont.ImageFont],
) -> None:
    _draw_panel_frame(draw, rect)
    x0, y0, x1, y1 = rect
    draw.text((x0 + 18, y0 + 12), title, font=fonts["panel"], fill=TEXT)

    lx, ly, lz = box
    lengths = (lx, ly, lz)
    h_len = lengths[axes[0]]
    v_len = lengths[axes[1]]
    view_axis = axes[2]  # 剩余轴，用于深度排序

    pad_left, pad_right, pad_top, pad_bottom = 62, 26, 58, 46
    area_w = (x1 - x0) - pad_left - pad_right
    area_h = (y1 - y0) - pad_top - pad_bottom
    scale = min(area_w / h_len, area_h / v_len)
    box_w = h_len * scale
    box_h = v_len * scale
    left = (x0 + pad_left + x1 - pad_right) / 2 - box_w / 2
    bottom = (y0 + pad_top + y1 - pad_bottom) / 2 + box_h / 2
    top = bottom - box_h

    # 箱体底板 + 边界
    draw.rectangle([left, top, left + box_w, bottom], fill=(248, 250, 252))
    draw.rectangle([left, top, left + box_w, bottom], outline=AXIS, width=2)

    _draw_tick_labels_2d(
        draw, fonts["tick"], left, top, box_w, box_h,
        h_len, v_len, horizontal_name, vertical_name,
    )

    # 远 → 近排序（view_axis 越大越靠近相机时取负号亦可，这里统一按坐标小→大）
    order = sorted(
        spheres,
        key=lambda s: (s[view_axis], s[3], s[0]),  # 深度、半径、x 作为稳定次序
    )
    # 三个 2D 视图中，剩余坐标轴增大方向都指向相机（俯视从 +Z、前视从 +Y、侧视从 +X），
    # 因此按剩余坐标升序排列后绘制，后画的大坐标球会正确覆盖先画的小坐标球。
    for x, y, z, r in order:
        c = (x, y, z)
        u = c[axes[0]]
        v = c[axes[1]]
        px = left + u * scale
        py = bottom - v * scale
        t = z / lz if lz > 0 else 0.0
        _draw_sphere(draw, px, py, r * scale, height_color(t))


def _render_3d_panel(
    draw: ImageDraw.ImageDraw,
    rect: tuple[int, int, int, int],
    spheres: list[tuple[float, float, float, float]],
    box: tuple[float, float, float],
    fonts: dict[str, ImageFont.ImageFont],
) -> None:
    _draw_panel_frame(draw, rect)
    x0, y0, x1, y1 = rect
    draw.text((x0 + 18, y0 + 12), "3D oblique view (orthographic)", font=fonts["panel"], fill=TEXT)

    lx, ly, lz = box
    center = (lx / 2, ly / 2, lz / 2)
    proj = _camera_basis()
    corners = _box_corners(box)
    rel = [(c[0] - center[0], c[1] - center[1], c[2] - center[2]) for c in corners]
    proj_corners = [proj.project(p) for p in rel]

    # 右侧留给颜色条
    bar_reserve = 66
    pad_left, pad_right, pad_top, pad_bottom = 26, 20 + bar_reserve, 54, 26
    area_w = (x1 - x0) - pad_left - pad_right
    area_h = (y1 - y0) - pad_top - pad_bottom
    min_u = min(p[0] for p in proj_corners)
    max_u = max(p[0] for p in proj_corners)
    min_v = min(p[1] for p in proj_corners)
    max_v = max(p[1] for p in proj_corners)
    scale = min(area_w / (max_u - min_u), area_h / (max_v - min_v))
    mid_u = (min_u + max_u) / 2
    mid_v = (min_v + max_v) / 2
    area_cx = (x0 + pad_left + x1 - pad_right) / 2
    area_cy = (y0 + pad_top + y1 - pad_bottom) / 2

    def to_px(p: tuple[float, float, float]) -> tuple[float, float, float]:
        u, v, depth = proj.project(p)
        return (area_cx + (u - mid_u) * scale, area_cy - (v - mid_v) * scale, depth)

    corners_px = [to_px(p) for p in rel]

    # 深度朝向：pa > pb 表示 a 更靠近相机
    def edge_depth(a: int, b: int) -> float:
        return (proj_corners[a][2] + proj_corners[b][2]) / 2

    edge_depths = [edge_depth(a, b) for a, b in BOX_EDGES]
    median_depth = sorted(edge_depths)[len(edge_depths) // 2]

    # 先画更远的棱边
    for (a, b), d in zip(BOX_EDGES, edge_depths):
        if d <= median_depth:
            draw.line(
                [(corners_px[a][0], corners_px[a][1]), (corners_px[b][0], corners_px[b][1])],
                fill=BOX_FAR, width=2,
            )

    # 球体：按相机深度从远到近（深度小的先画）
    ordered = []
    for x, y, z, r in spheres:
        p_rel = (x - center[0], y - center[1], z - center[2])
        px, py, depth = to_px(p_rel)
        t = z / lz if lz > 0 else 0.0
        ordered.append((depth, r, px, py, height_color(t)))
    ordered.sort(key=lambda item: (item[0], item[2], item[3], item[1]))
    for depth, r, px, py, color in ordered:
        _draw_sphere(draw, px, py, r * scale, color)

    # 再画更近的棱边
    for (a, b), d in zip(BOX_EDGES, edge_depths):
        if d > median_depth:
            draw.line(
                [(corners_px[a][0], corners_px[a][1]), (corners_px[b][0], corners_px[b][1])],
                fill=BOX_NEAR, width=2,
            )

    # 颜色条（z: 0 → Lz）
    bar_x = x1 - bar_reserve + 22
    bar_top = y0 + 92
    bar_bottom = y1 - 66
    bar_w = 16
    steps = max(1, int(bar_bottom - bar_top))
    for i in range(steps):
        t = 1.0 - i / max(1, steps - 1)
        y = bar_top + (bar_bottom - bar_top) * i / max(1, steps - 1)
        draw.line([(bar_x, y), (bar_x + bar_w, y)], fill=height_color(t))
    draw.rectangle([bar_x, bar_top, bar_x + bar_w, bar_bottom], outline=AXIS, width=1)
    draw.text((bar_x + bar_w / 2, bar_top - 18), "z", font=fonts["tick"], fill=MUTED, anchor="ma")
    draw.text((bar_x - 4, bar_top), _fmt(lz), font=fonts["tick"], fill=MUTED, anchor="rm")
    draw.text((bar_x - 4, bar_bottom), "0", font=fonts["tick"], fill=MUTED, anchor="rm")

    # 左下方小坐标轴指示
    ax_origin = (x0 + 34, y1 - 30)
    axis_len = 30.0
    basis = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}
    axis_colors = {"x": (220, 38, 38), "y": (22, 163, 74), "z": (37, 99, 235)}
    for name, vec in basis.items():
        u, v, _ = proj.project(vec)
        end = (ax_origin[0] + u * axis_len, ax_origin[1] - v * axis_len)
        draw.line([ax_origin, end], fill=axis_colors[name], width=2)
        draw.text((end[0] + 3, end[1] - 7), name, font=fonts["tick"], fill=axis_colors[name])


# --------------------------------------------------------------------------- 主渲染


def render_preview(
    spheres: list[tuple[float, float, float, float]],
    box: tuple[float, float, float],
    report: dict,
    status_text: str | None = None,
) -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img)
    fonts = {
        "title": _load_font(28, bold=True),
        "subtitle": _load_font(16),
        "panel": _load_font(18, bold=True),
        "tick": _load_font(13),
        "legend": _load_font(14, bold=False),
        "footer": _load_font(16, bold=True),
    }

    passed = report["overlaps"] == 0 and report["boundary_violations"] == 0
    lx, ly, lz = box
    n = report["count"]
    header_y = 18
    draw.text((MARGIN, header_y), "granpack  |  particle packing preview", font=fonts["title"], fill=TEXT)
    status_word = "PASS" if passed else "FAIL"
    status_color = PASS_COLOR if passed else FAIL_COLOR
    # 右上角状态徽章
    badge_w, badge_h = 104, 34
    bx1 = WIDTH - MARGIN
    bx0 = bx1 - badge_w
    by0 = 16
    draw.rounded_rectangle([bx0, by0, bx1, by0 + badge_h], radius=17, fill=status_color)
    draw.text(((bx0 + bx1) / 2, by0 + badge_h / 2), status_word, font=fonts["subtitle"], fill=(255, 255, 255), anchor="mm")

    parts = [
        f"N={n}",
        f"box={_fmt(lx)} x {_fmt(ly)} x {_fmt(lz)}",
        f"solid fraction={report['solid_fraction']:.4f}",
    ]
    if status_text:
        parts.append(status_text)
    subtitle = "   |   ".join(parts)
    draw.text((MARGIN + 2, 54), subtitle, font=fonts["subtitle"], fill=MUTED)

    # 2x2 面板几何
    grid_top = HEADER_H + 4
    grid_bottom = HEIGHT - FOOTER_H - 6
    panel_w = (WIDTH - 2 * MARGIN - PANEL_GAP) // 2
    panel_h = (grid_bottom - grid_top - PANEL_GAP) // 2
    left_x = MARGIN
    right_x = MARGIN + panel_w + PANEL_GAP
    top_y = grid_top
    bottom_y = grid_top + panel_h + PANEL_GAP
    rects = {
        "3d": (left_x, top_y, left_x + panel_w, top_y + panel_h),
        "top": (right_x, top_y, right_x + panel_w, top_y + panel_h),
        "front": (left_x, bottom_y, left_x + panel_w, bottom_y + panel_h),
        "side": (right_x, bottom_y, right_x + panel_w, bottom_y + panel_h),
    }

    _render_3d_panel(draw, rects["3d"], spheres, box, fonts)
    _render_2d_panel(
        draw, rects["top"], "Top view (XY, looking down -Z)",
        spheres, box, (0, 1, 2), "x", "y", fonts,
    )
    _render_2d_panel(
        draw, rects["front"], "Front view (XZ, looking along -Y)",
        spheres, box, (0, 2, 1), "x", "z", fonts,
    )
    _render_2d_panel(
        draw, rects["side"], "Side view (YZ, looking along -X)",
        spheres, box, (1, 2, 0), "y", "z", fonts,
    )

    min_gap = report.get("min_gap")
    gap_text = _fmt(min_gap, 3) if min_gap is not None else "n/a"
    footer = (
        f"Independent check: {status_word}   |   overlaps={report['overlaps']}   |   "
        f"out-of-box={report['boundary_violations']}   |   min gap={gap_text}   |   "
        "colors = height z; 2D views: apparent overlap may just be line-of-sight"
    )
    draw.text((MARGIN, HEIGHT - FOOTER_H + 6), footer, font=fonts["legend"], fill=status_color if not passed else MUTED)
    return img


def main(argv: list[str] | None = None) -> int:
    _force_utf8_stdio()
    args = parse_args(argv)
    csv_path = Path(args.csv_path)
    out_path = Path(args.out) if args.out else csv_path.with_name("preview.png")

    try:
        box = validator.load_box(args)
        pts = validator.load_particles(csv_path)
        report = validator.validate(pts, box, args.tol)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"输入错误: {exc}", file=sys.stderr)
        return 2

    # 读取 summary 的附加元信息（存在则用于标题，不存在不影响渲染）
    status_text: str | None = None
    summary_path = Path(args.summary) if args.summary else csv_path.with_name("summary.json")
    if summary_path.exists():
        try:
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            status = summary.get("status")
            placed = summary.get("placed_count")
            requested = summary.get("requested_count")
            if status:
                status_text = f"status={status}"
            if placed is not None and requested is not None:
                status_text = (status_text + " " if status_text else "") + f"placed={placed}/{requested}"
        except (OSError, ValueError, KeyError):
            status_text = None

    spheres = [(x, y, z, r) for x, y, z, r in pts]
    img = render_preview(spheres, box, report, status_text=status_text)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(buf.getvalue())
    except OSError as exc:
        print(f"写出失败: {exc}", file=sys.stderr)
        return 2

    passed = report["overlaps"] == 0 and report["boundary_violations"] == 0
    word = "PASS" if passed else "FAIL"
    print(f"预览已生成: {out_path}")
    print(
        f"独立校验: {word} | N={report['count']} | solids={report['solid_fraction']:.4f} | "
        f"overlaps={report['overlaps']} | out-of-box={report['boundary_violations']}"
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
