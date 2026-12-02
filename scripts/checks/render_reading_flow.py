"""Export the reviewed process flow as a local, dependency-free SVG."""
from pathlib import Path
from html import escape

NODES = {
 'input':(550,130,500,['上传 / 粘贴原文'],'normal'),
 'login':(550,230,500,['已登录？'],'decision'),
 'guest':(80,230,400,['登录后上传','游客仅体验示例'],'note'),
 'extract':(550,330,500,['提取正文、验证篇幅','保存完整原文'],'normal'),
 'duplicate':(550,430,500,['命中已有同文文章？'],'decision'),
 'reuse':(80,430,400,['复用原文章、解释与学习状态','不重生成历史解释'],'note'),
 'quota':(550,530,500,['今日上传名额可用？'],'decision'),
 'blocked':(1120,530,400,['每天一篇；北京时间 00:00 重置','已有阅读与复习仍可用'],'note'),
 'toggle':(550,630,500,['开启 AI text check？','默认关闭，可自行开启'],'decision'),
 'program':(80,760,400,['关闭：程序分句','短句阅读分组'],'normal'),
 'candidates':(1120,760,400,['开启：生成程序候选','每个候选对应原文范围'],'normal'),
 'model':(1120,870,400,['LLM 建议保留 / 页面杂项','短句分组、语言和问题标签'],'normal'),
 'validation':(1120,980,400,['后端校验范围、顺序和完整覆盖','分组上限；禁止改写原文'],'decision'),
 'checkError':(550,980,500,['检查失败：保留原文','重试检查或关闭开关'],'error'),
 'preview':(1120,1090,400,['展示保留与拟排除的内容','等待用户选择，不自动分析'],'normal'),
 'original':(550,1200,500,['保留原文并分析','不应用排除或 LLM 分组'],'normal'),
 'approved':(1120,1200,400,['使用检查结果并分析','记录绑定账号、原文和模式'],'normal'),
 'reserve':(550,1330,500,['原子占用每日上传名额','此时才开始正式分析'],'normal'),
 'race':(80,1330,400,['名额已被占用：明确提示','不创建第二篇文章'],'error'),
 'ids':(550,1440,500,['确定阅读单元 → 句子 ID','再创建 token 和原文定位'],'normal'),
 'analyze':(550,1550,500,['整篇 AI 选择知识点','生成通用解释、简单例句、原文锚点'],'normal'),
 'validate':(550,1660,500,['知识点与锚点校验','词汇 context 价值复核 / 语法例句解释'],'normal'),
 'failure':(80,1660,400,['分析失败：保留原文','释放上传名额，允许重试'],'error'),
 'save':(550,1770,500,['保存原文、检查记录和分析结果','成功后记为今日已上传'],'normal'),
 'language':(1120,1770,400,['解释使用生成时的 UI 语言','切换 UI 语言不重生成已有解释'],'note'),
 'study':(550,1880,500,['Preview → Reading → Article Review','按账号保存阶段与学习进度'],'normal'),
 'daily':(550,1990,500,['实际接触知识点后进入记忆排期','到期 Daily Review；评分更新排期'],'normal'),
}


def main():
    out=['<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="2150" viewBox="0 0 1600 2150" role="img" aria-labelledby="title desc">',
         '<title id="title">Analyze Text 处理流程</title><desc id="desc">可开关的 LLM 原文准备检查先于句子 ID、分词和知识点生成；排除内容须用户确认；每天一篇，不扣积分。</desc>',
         '<defs><marker id="arrow" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto"><path d="M0,0 L10,5 L0,10 Z" fill="#64748b"/></marker></defs>',
         '<style>text{font-family:"Microsoft YaHei","Segoe UI",sans-serif;fill:#1a1a2a} .edge{fill:none;stroke:#64748b;stroke-width:2;marker-end:url(#arrow)} .label{font-size:17px;fill:#526173} .node{stroke:#cbd5e1;stroke-width:1.5} .normal{fill:#fff} .decision{fill:#fff6e0;stroke:#e9ce8b} .note{fill:#e8f7f4;stroke:#a9dacf} .error{fill:#fff1f0;stroke:#ebc4bf}</style>',
         '<rect width="1600" height="2150" fill="#fafafa"/>',
         '<text x="800" y="52" text-anchor="middle" font-size="32" font-weight="600">Analyze Text：可开关的原文准备检查</text>',
         '<text x="800" y="89" text-anchor="middle" font-size="18">每天一篇 · 不扣积分 · 原文不改写 · 拟排除内容经用户确认</text>']
    def edge(path,label='',x=0,y=0,dashed=False):
        out.append(f'<path class="edge" d="{path}"'+(' stroke-dasharray="6 5"' if dashed else '')+'/>')
        if label:out.append(f'<text class="label" x="{x}" y="{y}">{escape(label)}</text>')
    for a,b in [('input','login'),('login','extract'),('extract','duplicate'),('duplicate','quota'),('quota','toggle')]:
        x,y,w,_,_=NODES[a];xb,yb,wb,_,_=NODES[b]
        edge(f'M{x+w/2} {y+64} V{yb}')
    edge('M550 262 H480','否',494,252);edge('M550 462 H480','命中',490,451)
    edge('M1050 562 H1120','已满',1064,552)
    edge('M800 694 V724 H280 V760','关闭',410,712)
    edge('M800 694 V724 H1320 V760','开启',1130,712)
    for a,b in [('candidates','model'),('model','validation'),('validation','preview'),('preview','approved')]:
        x,y,w,_,_=NODES[a];_,yb,_,_,_=NODES[b];edge(f'M{x+w/2} {y+64} V{yb}')
    edge('M1120 1012 H1050','失败',1068,1001)
    edge('M800 980 V694','重试 / 关闭',812,920,True)
    edge('M1120 1122 H800 V1200','保留原文',864,1112)
    edge('M480 792 H515 V1314 H800 V1330')
    edge('M800 1264 V1330')
    edge('M1320 1264 V1298 H800 V1330','使用检查结果',1090,1288)
    edge('M550 1362 H480','已满',490,1352)
    for a,b in [('reserve','ids'),('ids','analyze'),('analyze','validate'),('validate','save'),('save','study'),('study','daily')]:
        x,y,w,_,_=NODES[a];_,yb,_,_,_=NODES[b];edge(f'M{x+w/2} {y+64} V{yb}')
    edge('M550 1692 H480','失败',490,1682)
    edge('M1120 1802 H1050',dashed=True)
    for key,(x,y,w,lines,kind) in NODES.items():
        out.append(f'<rect class="node {kind}" x="{x}" y="{y}" width="{w}" height="64" rx="12"/>')
        top=y+(39 if len(lines)==1 else 25)
        for index,line in enumerate(lines):
            out.append(f'<text x="{x+w/2}" y="{top+index*25}" text-anchor="middle" font-size="18">{escape(line)}</text>')
    out.append('<text x="800" y="2120" text-anchor="middle" font-size="16" fill="#64748b">依据根目录 workflow 与 Daily Review PRD；完整节点与规则见 ANALYZE_TEXT_PROCESS_FLOW.md</text></svg>')
    target=Path('docs/diagrams/analyze-text-flow.svg');target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text('\n'.join(out)+'\n',encoding='utf-8')


if __name__=='__main__':main()
