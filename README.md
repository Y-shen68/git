# granpack — 颗粒生成智能体 · 第 1 周底层引擎

在长方体箱体内生成**互不重叠**球形颗粒的最小可验收闭环（对应开发路线图第 1 周）。
重力弹道沉积（ballistic deposition）引擎，纯 Python + numpy；参数 JSON 进，颗粒 CSV / 统计 JSON 出。

## 目录

```
granpack/                 引擎包
  params.py               参数解析与校验（schema v0.1）
  geometry.py             落点高度、成对间隙、边界裕量、自检统计
  deposit.py              重力弹道沉积算法
  io.py                   particles.csv / summary.json 写出
  cli.py                  命令行入口
scripts/
  validate_csv.py         独立验收器（只读 CSV/JSON，不 import 引擎）
  render_preview.py       四格可视化预览（3D 斜视 + 俯视/前视/侧视 PNG）
  acceptance.py           第 1 周验收自动化（demo + 20 seeds + 1000 颗粒计时 + 预览）
examples/
  demo_params.json        300 颗粒演示参数
  bench_1000.json         1000 颗粒基准参数
tests/                    pytest 测试集（44 项）
docs/ENGINE_DECISION.md   引擎选型记录与实测数据
runs/                     运行产物（已 gitignore；示例：runs/acceptance/）
tools/pip_run.py          仅用于受限 Windows 沙箱下装包的 pip 包装器
```

## 安装

需要 Python 3.10+（本项目在 Windows + Python 3.13.14 上验证）。

```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
```

Linux/macOS 将 `.venv/Scripts/python.exe` 换成 `.venv/bin/python` 即可。

> 备注（仅针对受限环境）：若 `python -m venv .venv` 的 ensurepip 失败，或 pip 报
> `PermissionError ... Temp\\...`，可用仓库自带包装器安装（本项目环境即如此）：
> `.venv/Scripts/python.exe tools/pip_run.py install -r requirements.txt`；
> 先确保 `.venv` 内已有 pip（见 `tools/pip_run.py` 顶部注释）。

## 运行

```bash
.venv/Scripts/python.exe -m granpack --params examples/demo_params.json --out runs/demo
```

输出到 `runs/demo/`：

| 文件 | 内容 |
|------|------|
| `particles.csv` | `id,x,y,z,r`，id 从 0 按生成顺序编号 |
| `summary.json` | `schema_version, status, method, seed, requested_count, placed_count, failed_index, box_size, solid_fraction, min_gap, overlaps, min_boundary_margin, bbox, runtime_sec, params_file` |
| `params.json` | 本次输入参数快照 |

### 参数文件（schema v0.1）

```json
{
  "schema_version": "0.1",
  "box": { "size": [10.0, 10.0, 10.0] },
  "particles": {
    "count": 300,
    "radius": { "type": "uniform", "min": 0.4, "max": 0.6 }
  },
  "seed": 42,
  "method": "ballistic_deposition",
  "candidates": 50
}
```

- 坐标：箱体为 `[0,Lx]×[0,Ly]×[0,Lz]`，z 轴向上，长度/半径同单位（无量纲）。
- `particles.radius`：`{"type":"constant","value":0.5}` 或 `{"type":"uniform","min":0.4,"max":0.6}`。
- `schema_version` 可为空（默认 `0.1`）；`method` 默认且仅支持 `ballistic_deposition`。
- `candidates`（可选，默认 50）：每个颗粒的随机 XY 候选落点数；越大越容易找到低位落点，耗时线性增加。
- 校验：尺寸 > 0、count ≥ 1、半径 > 0 且 `min ≤ max`、最大粒径 `2·rmax ≤ min(Lx,Ly,Lz)`、seed ≥ 0。
- 退出码：`0` 成功；`2` 参数错误；`3` 容量不足（已写出部分结果，`summary.status="incomplete"` 并给出 `failed_index`）；`4` 内部自检失败（不写结果）。

## 校验

```bash
.venv/Scripts/python.exe scripts/validate_csv.py runs/demo/particles.csv
```

独立校验器只用标准库，不共享引擎代码；默认从同目录 `summary.json` 读箱体尺寸，也可 `--box Lx Ly Lz` 指定，`--tol` 默认 `1e-9`（绝对容差 = tol × max(box)）。
检查：表头/数值合法性、id 连续唯一、全对不重叠（`球心距 - r_i - r_j ≥ -tol`）、不越界；全部通过打印 `RESULT: PASS` 且退出码 0，否则退出码 1。

```bash
.venv/Scripts/python.exe -m pytest -q          # 44 项测试
.venv/Scripts/python.exe scripts/acceptance.py # 第 1 周 DoD 自动化，OVERALL: PASS
```

## 可视化验收（看图）

文字校验证明“不重叠、不越界”，预览图让你直接看到堆积形态。渲染器只读取 `particles.csv` / `summary.json`，复用独立校验器的几何检查，不 import 引擎：

```bash
.venv/Scripts/python.exe scripts/render_preview.py runs/acceptance/demo/particles.csv
# 生成 runs/acceptance/demo/preview.png；然后打开它（Windows PowerShell / cmd）：
start runs\acceptance\demo\preview.png
```

其他用法：`--out <png>` 指定输出路径；`--box LX LY LZ` 在缺少 `summary.json` 时指定箱体；`--summary` / `--tol` 与 `validate_csv.py` 含义相同。退出码：`0` 已生成且独立校验 PASS；`1` 已生成但校验 FAIL（图中红色 FAIL，便于排查）；`2` 输入错误（不写文件）。

预览图（1600×1120，四格）包含：

| 面板 | 内容 |
|------|------|
| 左上 `3D oblique view` | 正交斜视 3D 堆积，含箱体线框、球体高光与按深度排序的遮挡 |
| 右上 `Top view (XY)` | 从 +Z 俯视，x 向右、y 向上 |
| 左下 `Front view (XZ)` | 从 +Y 前视，x 向右、z 向上 |
| 右下 `Side view (YZ)` | 从 +X 侧视，y 向右、z 向上 |

球的**颜色表示高度 z**（底部深蓝 → 顶部橙色，右侧色条为 0…Lz），球的**大小正比于真实半径 r**；标题栏显示 `N`、箱体尺寸、密实度与 `status`，底部绿色/红色横幅显示独立校验的 `PASS/FAIL`、重叠数、越界数与最小间隙。

注意：3D 斜视采用按球心深度排序的近似遮挡，属“大概画面”的静态示意图；2D 面板里两个圆看起来相交可能只是视线方向重叠（不同深度），真实几何是否重叠以 `validate_csv.py` 的数值结果为准。`scripts/acceptance.py` 会自动为 demo 和 1000 颗粒基准各生成一张 `preview.png`。画图需要 `Pillow`（已列入 `requirements.txt`；引擎本体不依赖它）。

## 复现

- **同参数确定性**：固定 `seed` 与参数，重复运行生成的 `particles.csv` 逐字节一致（`summary.json` 中 `runtime_sec` 除外）。
- **一键复跑第 1 周验收**：`scripts/acceptance.py` 会重建 `runs/acceptance/`，依次执行 300 颗粒 demo、同参数复跑比对、20 个连续 seed、1000 颗粒 3 次计时，每项都过独立校验器，并为 demo 与 1000 颗粒生成 `preview.png`，打印 `PASS/FAIL` 汇总与退出码。
- **完整实测数据与选型结论**：见 [`docs/ENGINE_DECISION.md`](docs/ENGINE_DECISION.md)。

参考结果（本机 2026-12-31）：demo 300/300、密实度 0.160882、重叠 0、耗时 0.03 s；20/20 seeds PASS；1000 颗粒引擎 0.131–0.139 s、含启动与校验约 0.40 s；pytest 44 passed。

## 已知边界

- 弹道法只保证几何不重叠与在箱内；不做接触力/摩擦/滚动模拟，可能形成拱架悬空，密实度有限。
- 放不下时明确报错（退出码 3 + 部分结果），绝不静默输出重叠颗粒。
- 密实度增强（振动/重排/半径生长、目标固体体积分数反演）与 LLM/Agent 层为后续周次内容，不在第 1 周范围。
