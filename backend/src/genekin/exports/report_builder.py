"""Apple HIG 风格单文件自包含离线 HTML 总结报告生成器（零外链、可折叠侧边目录、2x2 四要素溯源、灯箱放大、>5 行自动翻页）。"""

from __future__ import annotations

import base64
import html
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from genekin import __version__
from genekin.contracts.pipeline import StepId, StepRunRecord
from genekin.contracts.plot import PlotSpec
from genekin.contracts.workspace import ProjectMetadata
from genekin.exports.manuscript_draft import _deterministic_manuscript
from genekin.plotting import (
    render_composite_figure,
    render_kaks_figure,
    render_promoter_figure,
    render_synteny_figure,
)


def _img_data_uri(png_path: Path) -> str:
    b64 = base64.b64encode(png_path.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def _esc(val: Any) -> str:
    return html.escape(str(val), quote=True)


def export_apple_hig_html_report(
    project: ProjectMetadata,
    steps: dict[StepId, StepRunRecord],
    plot_specs: dict[str, PlotSpec],
    out_path: Path,
) -> Path:
    """渲染全部核心图件为内联 PNG 并打包成单一离线 Apple HIG HTML 分析报告。"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ws = Path(project.workspace_dir)
    plots_dir = ws / "plots"
    plots_dir.mkdir(parents=True, exist_ok=True)

    # 渲染并内联 4 张核心高清 PNG 图（300 DPI 用于报告体积均衡清晰）
    fig_defs = [
        (
            "fig1_composite",
            "Fig 1. 系统发育树、Pfam 结构域与 5'→3' 基因结构复合图",
            ws / "cache" / "M5_structure" / "composite_data.json",
            render_composite_figure,
            {
                "data": f"{project.species_name} 规范去冗余蛋白（M1）+ GFF3 基因结构模型 + Pfam 模型",
                "method": "pyhmmer (--cut_ga) 确权 + MAFFT 比对 + FastTree 2 最大似然建树 + GFF3 5'→3' 外显子归一化",
                "analysis": "按全局权威 id_map.tsv 将系统发育叶序、亚家族分群、结构域边界与外显子/UTR 精确联动对齐",
                "conclusion": "同一进化枝成员在结构域数量与外显子结构上呈现保守规律；纯计算结构域定位建议结合功能验证",
            },
        ),
        (
            "fig3_circos",
            "Fig 3. 染色体物理分布与五类基因复制模式",
            ws / "cache" / "M6_synteny" / "synteny_plot_data.json",
            render_synteny_figure,
            {
                "data": "M2 染色体物理坐标表（id_map.tsv）+ 家族确权蛋白集",
                "method": "DIAMOND/BLAST+ 家族内自比对（E <= 1e-10）+ 物理距离与同源覆盖度五类复制判定",
                "analysis": "统计家族在各染色体的物理分布，并将扩张机制拆解为 WGD/Segmental、TD、PD、DSD 与 Singleton",
                "conclusion": f"主导扩张模式为 {steps[StepId.M6_SYNTENY].summary.get('dominant_duplication_mode', '-')}；未引入外群时暂未拆分转座复制 TRD",
            },
        ),
        (
            "fig5_kaks",
            "Fig 5. 选择压力（Ka/Ks）与共线性锚定对 Ks 分布",
            ws / "cache" / "M7_selection" / "kaks_plot_data.json",
            render_kaks_figure,
            {
                "data": "M6 高置信同源基因对 + 物种规范 CDS 序列",
                "method": "纯 Python 蛋白引导密码子回译 + Nei-Gojobori (1986) JC 校正 + G5 护栏过滤 Ks > 2.0",
                "analysis": "分离 WGD/Segmental 锚定对与近端重复，剔除同义替换饱和失真对后评估纯化/正选择比例",
                "conclusion": f"有效非饱和对 Ka/Ks 中位数 = {steps[StepId.M7_SELECTION].summary.get('kaks_median', '-')}，WGD 锚定 Ks 中位数 = {steps[StepId.M7_SELECTION].summary.get('wgd_anchor_ks_median', '-')}",
            },
        ),
        (
            "fig6_promoter_expr",
            "Fig 6. 上游 2 kb 启动子四大类顺式调控元件图谱",
            ws / "cache" / "M8_promoter" / "promoter_plot_data.json",
            render_promoter_figure,
            {
                "data": "家族成员 5' 上游 2,000 bp 真实启动子序列",
                "method": "G6 低复杂度/简单重复掩蔽 + 物种启动子实测 GC 校准 + 开放植物四大类顺式元件双链扫描",
                "analysis": "按光响应、激素响应、逆境胁迫与生长发育四大功能维度汇总顺式元件富集特征",
                "conclusion": f"实测启动子 GC = {steps[StepId.M8_PROMOTER].summary.get('gc_content_pct', '-')}%；顺式元件仅代表序列结合潜能，需结合转录组或湿实验确认活性",
            },
        ),
    ]

    figure_sections: list[str] = []
    toc_links: list[str] = [
        '<a href="#sec-overview">01 核心结论与项目概览</a>',
        '<a href="#sec-guardrails">02 7 道自动化质控护栏</a>',
    ]

    for fig_id, title, data_file, renderer, bento in fig_defs:
        if not data_file.is_file() or fig_id not in plot_specs:
            continue
        payload = json.loads(data_file.read_text(encoding="utf-8"))
        spec_copy = plot_specs[fig_id].model_copy(deep=True)
        spec_copy.canvas.dpi = 300
        png_path = plots_dir / f"{fig_id}_report.png"
        renderer(payload, spec_copy, png_path, fmt="png")
        uri = _img_data_uri(png_path)
        sec_id = f"sec-{fig_id}"
        toc_links.append(f'<a href="#{sec_id}">{_esc(title)}</a>')
        figure_sections.append(
            f"""
            <section id="{sec_id}" class="card">
              <h2>{_esc(title)}</h2>
              <div class="bento-grid">
                <div class="bento-cell"><span class="bento-tag">01 用了什么数据</span><p>{_esc(bento['data'])}</p></div>
                <div class="bento-cell"><span class="bento-tag">02 软件与统计方法</span><p>{_esc(bento['method'])}</p></div>
                <div class="bento-cell"><span class="bento-tag">03 做了什么分析</span><p>{_esc(bento['analysis'])}</p></div>
                <div class="bento-cell"><span class="bento-tag">04 结论与边界</span><p>{_esc(bento['conclusion'])}</p></div>
              </div>
              <figure class="fig-frame">
                <img src="{uri}" alt="{_esc(title)}" class="zoomable-img" />
                <figcaption>点击图片可放大查看高清细节（真矢量 PDF/SVG 同步保存在项目 plots/ 目录）。</figcaption>
              </figure>
            </section>
            """
        )

    toc_links.append('<a href="#sec-table">成员与理化性质汇总表</a>')
    toc_links.append('<a href="#sec-manuscript">中英文 Methods &amp; Results 初稿</a>')

    # 读取 M3 全量理化表用于自动翻页数据表（>5 行默认每页 5 行）
    m3_tsv = ws / "cache" / "M3_properties" / "physicochemical_properties.tsv"
    table_rows_html = ""
    if m3_tsv.is_file():
        lines = [ln for ln in m3_tsv.read_text(encoding="utf-8").splitlines() if ln.strip()]
        for ln in lines[1:]:
            cols = ln.split("\t")
            tds = "".join(f"<td>{_esc(c)}</td>" for c in cols)
            table_rows_html += f"<tr>{tds}</tr>\n"

    # 护栏表
    guardrail_rows = ""
    for sid in StepId:
        for g in steps[sid].guardrails:
            guardrail_rows += (
                f"<tr><td>{_esc(g.guardrail_id)}</td><td>{_esc(g.title)}</td>"
                f"<td><span class='badge badge-{_esc(g.level.value)}'>{_esc(g.level.value.upper())}</span></td>"
                f"<td>{_esc(g.summary)}</td></tr>\n"
            )

    draft_zh = _deterministic_manuscript(project, steps, language="zh")
    draft_en = _deterministic_manuscript(project, steps, language="en")
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    m2s = steps[StepId.M2_IDENTIFY].summary
    m6s = steps[StepId.M6_SYNTENY].summary
    m7s = steps[StepId.M7_SELECTION].summary
    m8s = steps[StepId.M8_PROMOTER].summary

    html_doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>GeneKin 分析报告 — {_esc(project.species_name)} {_esc(project.family_name)}</title>
<style>
:root {{
  color-scheme: light dark;
  --bg: #F5F5F7; --card: #FFFFFF; --subtle: #EFEFF4; --border: rgba(0,0,0,0.08);
  --text: #1D1D1F; --muted: #6E6E73; --accent: #0066CC; --ok: #1B8A5A; --warn: #B45309;
}}
@media (prefers-color-scheme: dark) {{
  :root {{
    --bg: #000000; --card: #1C1C1E; --subtle: #2C2C2E; --border: rgba(255,255,255,0.12);
    --text: #F5F5F7; --muted: #98989D; --accent: #2997FF; --ok: #30D158; --warn: #FFD60A;
  }}
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0; background: var(--bg); color: var(--text);
  font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "PingFang SC", Arial, sans-serif;
  line-height: 1.6;
}}
.layout {{ display: flex; min-height: 100vh; }}
.sidebar {{
  width: 260px; flex-shrink: 0; position: sticky; top: 0; height: 100vh; overflow-y: auto;
  padding: 20px 16px; border-right: 1px solid var(--border);
  background: color-mix(in srgb, var(--card) 82%, transparent);
  backdrop-filter: blur(18px);
}}
.sidebar.collapsed {{ width: 52px; padding: 16px 8px; }}
.sidebar.collapsed .toc-list, .sidebar.collapsed .brand-meta {{ display: none; }}
.toggle-btn {{
  width: 100%; padding: 6px 10px; border: 1px solid var(--border); border-radius: 8px;
  background: var(--card); color: var(--text); cursor: pointer; font-size: 12px;
}}
.toc-list {{ display: flex; flex-direction: column; gap: 6px; margin-top: 14px; }}
.toc-list a {{
  color: var(--muted); text-decoration: none; font-size: 13px; padding: 6px 8px; border-radius: 8px;
}}
.toc-list a:hover {{ background: var(--subtle); color: var(--accent); }}
.main {{ flex: 1; min-width: 0; max-width: 1120px; margin: 0 auto; padding: 28px 24px 64px; }}
.hero {{ margin-bottom: 20px; }}
.hero h1 {{ margin: 0; font-size: 26px; letter-spacing: -0.02em; }}
.hero p {{ margin: 6px 0 0; color: var(--muted); font-size: 13px; }}
.kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin: 16px 0 24px; }}
.kpi {{ background: var(--card); border: 1px solid var(--border); border-radius: 14px; padding: 14px 16px; }}
.kpi .label {{ font-size: 12px; color: var(--muted); }}
.kpi .value {{ font-size: 22px; font-weight: 700; font-variant-numeric: tabular-nums; margin-top: 4px; color: var(--accent); }}
.card {{ background: var(--card); border: 1px solid var(--border); border-radius: 16px; padding: 20px 22px; margin-bottom: 20px; }}
.card h2 {{ margin: 0 0 14px; font-size: 17px; }}
.bento-grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin-bottom: 16px; }}
.bento-cell {{ background: var(--subtle); border-radius: 10px; padding: 10px 12px; font-size: 13px; }}
.bento-tag {{ display: block; font-size: 11px; font-weight: 700; color: var(--accent); margin-bottom: 4px; }}
.bento-cell p {{ margin: 0; }}
.fig-frame {{ margin: 0; background: #FFFFFF; border-radius: 12px; padding: 12px; border: 1px solid var(--border); text-align: center; }}
.fig-frame img {{ max-width: 100%; height: auto; cursor: zoom-in; border-radius: 6px; }}
.fig-frame figcaption {{ margin-top: 8px; font-size: 12px; color: #6E6E73; }}
table {{ width: 100%; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }}
th, td {{ text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border); }}
th {{ font-size: 12px; color: var(--muted); font-weight: 600; }}
.badge {{ display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; }}
.badge-pass {{ background: rgba(27,138,90,0.14); color: var(--ok); }}
.badge-warn {{ background: rgba(180,83,9,0.14); color: var(--warn); }}
.pager {{ display: flex; align-items: center; justify-content: space-between; margin-top: 10px; font-size: 12px; color: var(--muted); }}
.pager button {{ padding: 4px 10px; border-radius: 6px; border: 1px solid var(--border); background: var(--subtle); color: var(--text); cursor: pointer; margin-left: 4px; }}
.prose-box {{ background: var(--subtle); border-radius: 10px; padding: 12px 14px; font-size: 13px; margin-bottom: 12px; }}
.lightbox {{ display: none; position: fixed; inset: 0; background: rgba(0,0,0,0.82); z-index: 999; align-items: center; justify-content: center; padding: 24px; }}
.lightbox.open {{ display: flex; }}
.lightbox img {{ max-width: 94vw; max-height: 92vh; background: #FFF; padding: 12px; border-radius: 10px; }}
.meta-paths {{ font-family: ui-monospace, "SF Mono", Menlo, monospace; font-size: 12px; color: var(--muted); }}
@media (max-width: 860px) {{
  .layout {{ flex-direction: column; }}
  .sidebar {{ width: 100%; height: auto; position: static; border-right: none; border-bottom: 1px solid var(--border); }}
  .bento-grid {{ grid-template-columns: 1fr; }}
}}
@media print {{
  .sidebar, .pager {{ display: none !important; }}
  tr {{ display: table-row !important; }}
}}
</style>
</head>
<body>
<div class="layout">
  <aside id="sidebar" class="sidebar">
    <button type="button" class="toggle-btn" id="toggle-nav">目录折叠 / 展开</button>
    <div class="brand-meta" style="margin-top:12px;">
      <div style="font-weight:700;font-size:15px;">GeneKin v{_esc(__version__)}</div>
      <div style="font-size:12px;color:var(--muted);">{_esc(project.species_name)} · {_esc(project.family_name)}</div>
    </div>
    <nav class="toc-list">
      {"".join(toc_links)}
    </nav>
  </aside>

  <main class="main">
    <header id="sec-overview" class="hero">
      <h1>{_esc(project.species_name)} <em>{_esc(project.family_name)}</em> 基因家族自动化分析报告</h1>
      <p>生成时间：{_esc(now_str)} · 引擎版本：GeneKin v{_esc(__version__)} · 本地优先确定性计算与零幻觉溯源</p>
      <p class="meta-paths">本地工作父目录：{_esc(project.workspace_dir)} ｜ 超算工作父目录：不适用（本机执行）</p>
    </header>

    <section class="kpi-grid">
      <div class="kpi"><div class="label">确权家族成员数</div><div class="value">{_esc(m2s.get('confirmed_count', 0))}</div></div>
      <div class="kpi"><div class="label">主导复制模式</div><div class="value">{_esc(m6s.get('dominant_duplication_mode', '-'))}</div></div>
      <div class="kpi"><div class="label">有效 Ka/Ks 中位数</div><div class="value">{_esc(m7s.get('kaks_median', '-'))}</div></div>
      <div class="kpi"><div class="label">启动子实测 GC%</div><div class="value">{_esc(m8s.get('gc_content_pct', '-'))}%</div></div>
    </section>

    <section id="sec-guardrails" class="card">
      <h2>自动化质控护栏审计（G1–G7）</h2>
      <table data-paginate="true" data-page-size="5">
        <thead><tr><th>护栏</th><th>质控项</th><th>状态</th><th>实测摘要</th></tr></thead>
        <tbody>{guardrail_rows}</tbody>
      </table>
    </section>

    {"".join(figure_sections)}

    <section id="sec-table" class="card">
      <h2>全家族理化性质汇总表（M3 ProtParam）</h2>
      <table data-paginate="true" data-page-size="5">
        <thead><tr><th>Gene ID</th><th>Length (aa)</th><th>MW (kDa)</th><th>pI</th><th>Instability</th><th>Stable</th><th>GRAVY</th></tr></thead>
        <tbody>{table_rows_html}</tbody>
      </table>
    </section>

    <section id="sec-manuscript" class="card">
      <h2>中英文 Materials &amp; Methods 与 Results 初稿（锚定真实统计值）</h2>
      <div class="prose-box"><strong>中文方法学初稿：</strong><p>{_esc(draft_zh['methods'])}</p></div>
      <div class="prose-box"><strong>中文结果初稿：</strong><p>{_esc(draft_zh['results'])}</p></div>
      <div class="prose-box"><strong>English Materials &amp; Methods:</strong><p>{_esc(draft_en['methods'])}</p></div>
      <div class="prose-box"><strong>English Results:</strong><p>{_esc(draft_en['results'])}</p></div>
    </section>
  </main>
</div>

<div id="lightbox" class="lightbox" title="点击任意处关闭"><img id="lightbox-img" alt="Zoomed figure" /></div>

<script>
(function() {{
  var sb = document.getElementById("sidebar");
  var btn = document.getElementById("toggle-nav");
  if (btn && sb) {{
    btn.addEventListener("click", function() {{ sb.classList.toggle("collapsed"); }});
  }}
  var lb = document.getElementById("lightbox");
  var lbImg = document.getElementById("lightbox-img");
  document.querySelectorAll(".zoomable-img").forEach(function(img) {{
    img.addEventListener("click", function() {{
      lbImg.src = img.src;
      lb.classList.add("open");
    }});
  }});
  if (lb) {{
    lb.addEventListener("click", function() {{ lb.classList.remove("open"); }});
  }}
  document.querySelectorAll("table[data-paginate='true']").forEach(function(tbl) {{
    var tbody = tbl.querySelector("tbody");
    if (!tbody) return;
    var rows = Array.from(tbody.querySelectorAll("tr"));
    var pageSize = parseInt(tbl.getAttribute("data-page-size") || "5", 10);
    if (rows.length <= pageSize) return;
    var page = 0;
    var expanded = false;
    var pager = document.createElement("div");
    pager.className = "pager";
    var info = document.createElement("span");
    var ctrls = document.createElement("div");
    var prev = document.createElement("button"); prev.textContent = "上一页";
    var next = document.createElement("button"); next.textContent = "下一页";
    var allBtn = document.createElement("button"); allBtn.textContent = "展开全部";
    ctrls.append(prev, next, allBtn);
    pager.append(info, ctrls);
    tbl.parentNode.insertBefore(pager, tbl.nextSibling);
    function render() {{
      var totalPages = Math.ceil(rows.length / pageSize);
      rows.forEach(function(r, idx) {{
        r.style.display = (expanded || (idx >= page * pageSize && idx < (page + 1) * pageSize)) ? "" : "none";
      }});
      info.textContent = expanded ? ("已显示全部 " + rows.length + " 行") : ("第 " + (page + 1) + " / " + totalPages + " 页（共 " + rows.length + " 行）");
      prev.disabled = expanded || page === 0;
      next.disabled = expanded || page >= totalPages - 1;
      allBtn.textContent = expanded ? "恢复翻页" : "展开全部";
    }}
    prev.addEventListener("click", function() {{ if (page > 0) {{ page--; render(); }} }});
    next.addEventListener("click", function() {{ if ((page + 1) * pageSize < rows.length) {{ page++; render(); }} }});
    allBtn.addEventListener("click", function() {{ expanded = !expanded; render(); }});
    render();
  }});
}})();
</script>
</body>
</html>
"""
    out_path.write_text(html_doc, encoding="utf-8")
    return out_path
