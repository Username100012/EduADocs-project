"""Gráfico do efeito de C2 (C2 − C1, em pontos percentuais, com IC 95%) por modelo.

Gera SVG diretamente, sem matplotlib, para não exigir dependências extras.
Modelos ordenados pelo número de parâmetros (H2).
"""

from html import escape
import math


def _num(v):
    return v is not None and not (isinstance(v, float) and math.isnan(v))


def grafico_efeitos(wilcoxon, modelos, caminho, rotulo, subtitulo="Efeito de C2 − C1 em % de requisitos atendidos (J1), IC 95% bootstrap"):
    params = dict(zip(modelos["modelo"], modelos["parametros"]))
    linhas = [w for w in wilcoxon if _num(w.get("diferenca_media_pp"))]
    largura, margem_esq, margem_dir, topo, passo = 760, 230, 40, 70, 34
    altura = topo + passo * max(len(wilcoxon), 1) + 60
    valores = [v for w in linhas for v in [w["diferenca_media_pp"], *(w.get("ic95_diferenca_pp") or [])] if _num(v)]
    limite = max([10.0, *[abs(v) for v in valores]]) * 1.1
    escala = (largura - margem_esq - margem_dir) / (2 * limite)
    x = lambda v: margem_esq + (v + limite) * escala
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{largura}" height="{altura}" font-family="sans-serif" font-size="13">',
           '<rect width="100%" height="100%" fill="white"/>',
           f'<text x="{largura / 2}" y="24" text-anchor="middle" font-size="15" font-weight="bold">{escape(rotulo)}</text>',
           f'<text x="{largura / 2}" y="46" text-anchor="middle">{escape(subtitulo)}</text>',
           f'<line x1="{x(0)}" y1="{topo - 10}" x2="{x(0)}" y2="{altura - 50}" stroke="#888" stroke-dasharray="4 3"/>']
    for i, w in enumerate(wilcoxon):
        y = topo + i * passo
        p = params.get(w["modelo"])
        legenda = f"{w['modelo']} ({p / 1e9:.1f} B)" if _num(p) else f"{w['modelo']} (parâmetros n/d)"
        svg.append(f'<text x="{margem_esq - 10}" y="{y + 4}" text-anchor="end">{escape(legenda)}</text>')
        if not _num(w.get("diferenca_media_pp")):
            svg.append(f'<text x="{x(0) + 6}" y="{y + 4}" fill="#888">sem dados</text>')
            continue
        lo, hi = w.get("ic95_diferenca_pp") or [None, None]
        if _num(lo) and _num(hi):
            svg.append(f'<line x1="{x(lo):.1f}" y1="{y}" x2="{x(hi):.1f}" y2="{y}" stroke="#1f4e79" stroke-width="2"/>')
        svg.append(f'<circle cx="{x(w["diferenca_media_pp"]):.1f}" cy="{y}" r="5" fill="#1f4e79"/>')
    base = altura - 40
    svg.append(f'<line x1="{margem_esq}" y1="{base}" x2="{largura - margem_dir}" y2="{base}" stroke="#333"/>')
    for t in (-limite, -limite / 2, 0, limite / 2, limite):
        svg.append(f'<text x="{x(t):.1f}" y="{base + 18}" text-anchor="middle">{t:+.0f}</text>')
    svg.append(f'<text x="{largura / 2}" y="{altura - 4}" text-anchor="middle">pontos percentuais (C2 − C1)</text>')
    svg.append("</svg>")
    caminho.write_text("\n".join(svg) + "\n", encoding="utf-8")
