"""Render a self-contained, printable mission report."""
from html import escape

from limits import REASON_LABELS


def render_report(report):
    rows = []
    for name, metrics in report["stations"].items():
        peak = metrics["max_score"]
        rows.append(
            f'<tr><th scope="row">{escape(name)}</th><td>{metrics["samples"]}</td>'
            f'<td>{metrics["alerts"]}</td><td>{metrics.get("failures", "—")}</td><td>{peak if peak is not None else "—"}</td></tr>'
        )
    incidents = report["incidents"]
    incident_rows = []
    for item in incidents["active"] + incidents["recently_resolved"]:
        if item["resolved_at"]:
            status = "已恢复"
        else:
            status = "已确认" if item["acknowledged"] else "待确认"
        causes = "、".join(escape(REASON_LABELS.get(code, code)) for code in item.get("reasons", []))
        incident_rows.append(
            f'<tr><th scope="row">{escape(item["station"])}</th><td>{status}</td>'
            f'<td>{item["observations"]}</td><td>{item["peak_score"]}</td>'
            f'<td>{escape(item["opened_at"])}</td><td>{causes or "—"}</td></tr>'
        )
    mode = "全模拟" if report["mode"] == "simulation" else "BME280 采集 · 模拟移动"
    title = escape(report.get("title") or "室内环境巡检报告")
    target = report.get("round_target")
    finished = report.get("target_reached_at")
    target_status = '已达成' if finished else '进行中'
    target_summary = f'<p>目标轮数 {escape(str(target))} · {target_status}</p>' if target else ''
    reasons = " · ".join(
        f"{escape(REASON_LABELS.get(code, code))} {escape(str(count))} 次"
        for code, count in report.get("alert_reasons", {}).items()
    )
    reason_summary = f"<p>{reasons}</p>" if reasons else ""
    recent = "".join(incident_rows) or '<tr><td colspan="6">没有异常事件。</td></tr>'
    return f"""<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Orbit Inspector · 巡检报告</title>
<style>
body {{ max-width:860px; padding:24px; margin:24px auto; font:16px/1.5 system-ui,sans-serif; color:#152e33; }}
h1 {{ font-size:clamp(2rem,4vw,3rem); margin:0; }}
p {{ margin:8px 0 16px; }}
table {{ width:100%; border-collapse:collapse; }}
th,td {{ text-align:left; padding:8px; border-bottom:1px solid #cbd9db; }}
thead {{ background:#e9f2f1; }}
.table-wrap {{ overflow:auto; }}
@media print {{ body {{ margin:0; padding:0; }} }}
</style>
<body>
<h1>{title}</h1>
<p>Orbit Inspector · {mode}</p>
<p>任务 {escape(report["session"])} · 开始时间 {escape(report["started_at"])}</p>
<p>完成 <strong>{report["completed_patrols"]}</strong> 轮 · 采样 <strong>{report["samples"]}</strong> 次
 · 采样失败 <strong>{report.get("failures", "—")}</strong> 次
 · 异常读数 <strong>{report["alerts"]}</strong> 条 · 分数阈值 {report["threshold"]}</p>
{target_summary}
<h2>站点统计</h2>
<div class="table-wrap"><table>
<thead><tr><th>站点</th><th>采样</th><th>异常读数</th><th>采样失败</th><th>最高分</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table></div>
<h2>异常事件</h2>
{reason_summary}
<p>共 {incidents["total"]} 条事件 · 已恢复 {incidents["resolved"]} 条</p>
<div class="table-wrap"><table>
<thead><tr><th>站点</th><th>状态</th><th>异常采样</th><th>峰值</th><th>首次发现</th><th>触发原因</th></tr></thead>
<tbody>{recent}</tbody></table></div>
</body>
</html>
"""
