"""Surgical text edits of the supplied PPTX; preserve all original shape styling."""
from pathlib import Path
import copy
import hashlib
import html
import io
import json
import re
import zipfile
import xml.etree.ElementTree as ET

BASE = Path(__file__).resolve().parent
OUT = BASE.parent / 'outputs' / '九州文擎_文案填充'
OUT.mkdir(parents=True, exist_ok=True)
SOURCE = BASE / 'target.pptx'
FINAL = OUT / '九州文擎_原版式填写完成.pptx'

# Keys are original PowerPoint shape IDs, not positional indices.
COPY = {
 1: {
  '84': '州', '117': 'CULTURE CONTENT',
  '81': '多Agent文旅内容制作系统',
  '162': '参赛组别：', '193': '所在学校：', '228': '负责人：',
 },
 2: {
  '7': '推动智能体应用与文化内容生产',
  '11': '政策方向：智能体应用与AI辅助内容生产',
  '12': '国务院，2025年',
  '15': '文化资源整合', '21': '素材标准化',
  '23': '文旅融合与宣传创新', '28': '证据约束生成',
  '31': '多Agent\n任务编排\n人机协同',
  '35': '文化数字化与智能体应用',
  '34': '整合文化资源\n提供数字文化内容',
  '42': '项目设计', '38': '', '39': '来源存证与主题标注',
 },
 3: {'148': '项目概述', '17': '面向城市文旅场景的内容生产与证据链构建'},
 4: {
  '14': '国家政策支持文化数字化与智能体应用',
  '317': '文化资源整合与数字文化内容供给',
  '98': '国家文化数字化战略',
  '83': '素材标准化', '84': '来源存证与主题标注',
  '85': '智能体与人机协同', '53': '',
  '90': '资料来源：中国政府网、新华网',
  '69': '政策方向', '67': '文化资源整合\n数字内容供给\n文旅宣传创新',
  '59': '项目对应', '57': '智能体应用\n工具调用\n人机审核',
  '318': '政策提供方向性依据，资助与示范认定另行申报',
  '325': '', '326': '', '321': '',
 },
 5: {
  '180': '多源召回文化资料\n整理来源与候选素材',
  '2': '依据资料策划脚本\n生成候选方案与分镜',
  '181': '评审事实与内容表达\n定位问题与返工范围',
  '182': '适配各平台文案\n编排素材并调用渲染',
  '187': '四类专业Agent协作', '188': '成片与证据同步归档',
 },
 6: {
  '19': '文旅内容生产\n存在环节断点', '26': '', '235': '面临',
  '243': '来源与真伪缺乏验证', '244': '创作交接与返工链路冗长',
  '249': '素材发现与来源核验',
  '283': '多源异构\n检索成本高', '284': '来源不明\n难以核验',
  '285': '授权缺失\n影响素材复用',
  '250': '来源与素材记录关联，区分参考素材与可用素材',
  '290': '脚本、画面与证据衔接',
  '295': '脚本、画面与证据\n交接时容易脱节',
  '296': '定点退回修订', '297': '减少整链返工', '302': '',
  '291': '按素材或镜头ID定位问题，仅重跑受影响任务',
  '257': '', '258': '', '259': '', '260': '',
  '261': '', '262': '', '263': '', '264': '', '266': '',
  '310': '面向检索、核验、生成与评审，设计闭环工作流',
 },
 7: {'148': '技术方案及创新', '17': '多Agent架构与关键方法'},
 8: {
  '52': '输入城市与创作目标，输出文旅宣传短视频\n保留脚本、分镜与素材核验记录',
  '96': '输入：城市与文化主题\n设置：受众、时长与画幅\n选择：投放平台与目标',
  '106': '交付：宣传短视频MP4\n配套：脚本、分镜与字幕\n归档：素材与核验记录',
  '108': '核查：事实与内容表达\n定位：素材或镜头问题\n记录：评审与修订依据',
 },
 9: {
  '180': '多源召回文化资料\n整理来源与候选素材',
  '2': '依据资料策划脚本\n生成候选方案与分镜',
  '181': '评审事实与内容表达\n定位问题与返工范围',
  '182': '适配各平台文案\n编排素材并调用渲染',
  '187': '总控调度与任务交接', '188': '结构化输出与失败恢复',
 },
 10: {
  '13': '多视图传播潜力评估方案',
  '264': '检索差异感知的相似案例，按题材调整匹配权重，抑制表面相似。',
  '262': '分析开头、情绪、信息价值与叙事节奏，提供内容特征依据。',
  '260': '比较群体观看、互动与转发意愿，将受众分歧作为辅助信号。',
  '346': '区分依据不足与结果分歧，分别记录缺失信息和分支冲突。',
  '344': '案例少、匹配差或指标缺失时拒判，保留内容分析和补证提示。',
  '342': '拟以发布后数据离线校准检索、评分与门控参数。',
 },
 11: {
  '206': '多视图选择传播潜力分析',
  '365': '评估方案：三路信号互补，依据不足时拒判',
  '511': '证据不足', '356': '结果分歧',
  '509': '案例少、匹配差\n指标缺失',
  '354': '案例差异大\n分支冲突',
  '534': '可靠性门控', '490': '',
  '524': '输出潜力等级与依据', '494': '不可靠则拒判',
 },
 12: {
  '64': '缺口触发回溯',
  '67': '按批次保留资料、素材与来源版本，当前视图更新不影响历史记录。',
  '65': '当前检索无结果或素材不足时，按实体与镜头需求回溯历史库。',
  '63': '复用前校验时效、可用性与授权，存疑资料返回核验流程。',
  '13': '版本留存', '11': '按批次',
  '15': '知识沉淀', '14': '有来源',
  '17': '缺口回溯', '16': '按需求',
  '19': '复用复审', '18': '先核验',
 },
 13: {
  '204': '历史资料与素材的复用设计',
  '200': '检索留存与回溯', '201': '复用前核验',
  '37': '批次版本', '15': '地点实体', '16': '来源摘录',
  '17': '素材文件', '18': '主题标签', '19': '核验状态',
  '20': '授权范围', '21': '历史索引',
 },
 14: {
  '245': '出游需求与短视频入口',
  '90': '出游人次与用户规模', '91': '单位：亿',
  '63': '较2023年同比增长',
  '100': '国内出游统计来源', '97': '文化和旅游部年度统计公报',
  '95': '短视频用户统计来源', '207': 'CNNIC', '208': '互联网发展统计报告',
 },
 15: {
  '216': 'AI CONTENT LABELING', '235': 'EVIDENCE LINKING', '261': 'GATED FUSION',
  '221': '《人工智能生成合成内容标识办法》自2025年9月1日施行。设计中保留生成属性、素材来源与授权记录。',
  '241': '对比整体相似度检索与差异感知检索，观察有效案例识别率及困难负样本误收率。',
  '266': '对比单分支、固定权重与门控融合，评估排序相关性、等级一致性及拒判后误差。',
  '28': '来源', '27': '核验', '29': '交付', '17': '对照验证',
 },
 16: {'148': '社会价值与未来规划'},
 17: {
  '23': '文化表达的准确性与传播效能',
  '37': '价值', '42': '合规检查与人工终审',
  '50': '流程范式与校地育人', '53': '目标', '47': '',
 },
 18: {
  '23': '分阶段推进', '191': '原型验证',
  '192': '区域落地', '193': '平台开放',
 },
 19: {
  '178': '事实约束', '181': '脚本陈述绑定事实与来源\n证据不足的内容标记未决',
  '187': '', '188': '', '189': '', '190': '协同生成',
  '154': '', '155': '', '156': '', '161': '', '162': '', '163': '',
  '166': '', '167': '', '168': '',
  '173': '建立内容依赖\n支持定向修订',
  '193': '事实', '194': '脚本', '199': '镜头',
  '176': '拟沿依赖关系\n定位修订影响范围',
  '208': '核验', '202': '素材', '207': '生成',
 },
 20: {
  '22': '', '23': '', '24': '', '25': '', '26': '', '32': '', '33': '',
  '73': '', '75': '', '76': '', '77': '', '72': '',
 },
}


# Text-only continuation: all artwork, bounds, fonts and paragraph styles stay intact.
# Keep unsupported personal details blank for the owner to complete.
COPY[2].update({'355': '政策解读'})
COPY[5].update({'187': '专业Agent协作', '188': '成片与证据归档'})
COPY[7].update({'148': '技术创新'})
COPY[9].update({
    '187': '总控调度与交接', '188': '结构化输出',
    '17': '测评Agent', '19': '脚本Agent', '21': '一体化Agent',
})
COPY[10].update({
    '13': '传播潜力评估方案',
    '264': '按题材检索相似案例\n抑制表面相似的误匹配',
    '262': '分析开头、情绪与叙事\n提供内容特征依据',
    '260': '比较群体观看与转发意愿\n将受众分歧作为辅助信号',
    '345': '不确定性分析',
    '346': '区分依据不足与结果分歧\n记录缺失信息与分支冲突',
    '344': '案例少或指标缺失时拒判\n保留内容分析与补证提示',
    '341': '离线校准',
    '342': '拟用发布后数据校准\n检索、评分与门控参数',
})
COPY[11].update({
    '365': '三路信号互补，证据不足时拒判',
    '494': '不足则拒判', '524': '等级与依据',
})
COPY[12].update({
    '67': '按批次留存资料、素材与来源\n当前视图更新保留历史版本',
    '65': '检索无结果或素材不足时\n按实体与镜头需求回溯历史库',
    '63': '复用前核验时效与授权\n存疑资料退回核验流程',
})
COPY[13].update({'200': '检索留存', '201': '复用核验'})
COPY[15].update({
    '125': '合规与实验设计',
    '221': '《人工智能生成合成内容标识办法》自2025年9月1日施行。保留生成属性与来源记录。',
    '241': '比较整体相似度与差异感知检索，评估案例识别率与负样本误收率。',
    '266': '比较单分支与门控融合，评估排序相关性、等级一致性与拒判后误差。',
})
COPY[16].update({'148': '价值与规划', '15': '社会价值与规划'})
COPY[17].update({
    '23': '文化表达与传播效能', '42': '合规检查与终审', '50': '校地协同育人',
})
COPY[14].update({'63': '较上年增长', '90': '需求规模', '208': '发展状况报告'})
COPY[15].update({'221': '《人工智能生成合成内容标识办法》自2025年9月1日施行。'})
COPY[18].update({'23': '阶段规划'})
COPY[20].update({'74': '', '125': '团队介绍'})


TABLES = {
 17: {
  '11': [
   ['维度', '实现方式', '服务价值'],
   ['文化传承', '地方文化溯源表达', '减少文化信息错配'],
   ['公共信任', '核验与生成标识', '提供可核查依据'],
   ['产业赋能', '协作生产与素材复用', '降低中小景区门槛'],
   ['治理育人', '合规检查与校地合作', '培养复合型人才'],
  ],
  '34': [['证据链与合规约束', '可发布内容']],
  '35': [['来源与事实核验', '公共信任'], ['生成标识与人工终审', '发布依据']],
  '51': [['地方文化准确表达', '文化传承'], ['素材与流程复用', '产业赋能']],
 },
 18: {
  '227': [
   ['核心能力', '近期\n0—1年', '中期\n1—3年', '长期\n3—5年', '远景\n5年以上', '验收成果'],
   ['证据检索', '多源召回\n来源记录', '跨模态索引\n镜头关联', '实体图谱\n增量索引', '文化知识图谱\n开放索引', '测试报告'],
   ['知识复用', '批次留存\n历史回溯', '授权素材库\n跨任务复用', '城市数字\n资产目录', '跨区域\n资产网络', '交付规范'],
   ['事实生成', '陈述绑定\n事实编号', '依赖图驱动\n增量重算', '多模态校验\n修订建议', '事实校验\n自动修订', '样片验收'],
   ['潜力评估', '三路信号\n拒判机制', '真实反馈\n离线校准', '跨题材泛化\n行业基准', '行业基准\n预测服务', '对照实验'],
   ['里程碑', '第1年\n实验与样片', '第3年\n素材库规范', '第5年\n接口与草案', '5年以上\n生态运营', '独立验证'],
  ],
 },
}

SOURCE_SLIDES = {
 1:[1],2:[3],3:[4],4:[3],5:[4,6,9,15],6:[5],7:[6,7,8,9,10],8:[4,14,15],
 9:[4,6,9,15],10:[10],11:[10],12:[8],13:[8],14:[11],15:[12,13],
 16:[16,17,18,19],17:[16],18:[17,18,19],19:[9],20:[],
}
TABS = ['项目概述', '政策依据', '痛点分析', '技术创新', '社会价值', '未来规划']
LOG = []


def get_text(block):
    return ''.join(html.unescape(x) for x in re.findall(r'<a:t(?:\s[^>]*)?>(.*?)</a:t>', block, re.S))


def fill_runs(paragraph, text):
    matches = list(re.finditer(r'(<a:t(?:\s[^>]*)?>)(.*?)(</a:t>)', paragraph, re.S))
    if not matches:
        if not text:
            return paragraph
        run='<a:r><a:t>' + html.escape(text) + '</a:t></a:r>'
        if '<a:endParaRPr' in paragraph:
            return paragraph.replace('<a:endParaRPr',run+'<a:endParaRPr',1)
        return paragraph.replace('</a:p>',run+'</a:p>')
    weights = [max(1, len(html.unescape(m.group(2)))) for m in matches]
    total = sum(weights)
    cumulative = 0
    last = 0
    pieces = []
    for i, m in enumerate(matches):
        cumulative += weights[i]
        end = len(text) if i == len(matches)-1 else round(len(text)*cumulative/total)
        pieces.append(text[last:end])
        last = end
    index = 0
    def repl(m):
        nonlocal index
        part = pieces[index]
        index += 1
        run=m.group()
        # DrawingML breaks belong BETWEEN runs, never inside <a:r>.
        return '<a:br/>'.join(re.sub(r'(<a:t(?:\s[^>]*)?>)(.*?)(</a:t>)',
            lambda t:t.group(1)+html.escape(line)+t.group(3),run,flags=re.S)
            for line in part.split('\n'))
    return re.sub(r'<a:r\b[^>]*>.*?</a:r>', repl, paragraph, flags=re.S)


def replace_body(block, text):
    bodies = list(re.finditer(r'<p:txBody\b[^>]*>.*?</p:txBody>|<a:txBody\b[^>]*>.*?</a:txBody>', block, re.S))
    if len(bodies) != 1:
        raise ValueError('Expected one editable text body')
    body = bodies[0].group()
    paragraphs = list(re.finditer(r'<a:p\b[^>]*>.*?</a:p>', body, re.S))
    lines = text.split('\n')
    if len(lines) > len(paragraphs):
        # New soft breaks in a single existing paragraph, without resizing.
        lines = lines[:len(paragraphs)-1] + ['\n'.join(lines[len(paragraphs)-1:])]
    idx = 0
    def repl(m):
        nonlocal idx
        line = lines[idx] if idx < len(lines) else ''
        idx += 1
        return fill_runs(m.group(), line)
    filled = re.sub(r'<a:p\b[^>]*>.*?</a:p>', repl, body, flags=re.S)
    return block[:bodies[0].start()] + filled + block[bodies[0].end():]


def edit_slide(number, raw):
    xml = raw.decode('utf-8')
    seen = set()
    def shape_repl(m):
        block = m.group()
        id_match = re.search(r'<p:cNvPr\b[^>]*\bid="(\d+)"', block)
        if not id_match or '<p:txBody' not in block:
            return block
        sid = id_match.group(1)
        old = get_text(block)
        if sid in COPY.get(number, {}):
            new = COPY[number][sid]
            seen.add(sid)
        elif re.fullmatch(r'标题([1-6])', old):
            new = TABS[int(old[-1])-1]
        elif re.search(r'点击.{0,8}(更换|添加)|更换文字|您的(内容|标题)|Please enter', old, re.I):
            new = ''
        else:
            return block
        if old != new:
            LOG.append({'slide':number,'shape':sid,'before':old,'after':new})
            return replace_body(block,new)
        return block
    xml = re.sub(r'<p:sp\b[^>]*>.*?</p:sp>',shape_repl,xml,flags=re.S)
    assert seen == set(COPY.get(number, {})), (number, set(COPY.get(number, {}))-seen)

    def frame_repl(m):
        block=m.group(); id_match=re.search(r'<p:cNvPr\b[^>]*\bid="(\d+)"',block)
        if not id_match or id_match.group(1) not in TABLES.get(number,{}):
            return block
        sid=id_match.group(1); rows=TABLES[number][sid]; ri=0
        def row_repl(r):
            nonlocal ri
            cells=rows[ri];ci=0
            def cell_repl(c):
                nonlocal ci
                value=cells[ci];ci+=1
                result=replace_body(c.group(),value)
                return result
            result=re.sub(r'<a:tc\b[^>]*>.*?</a:tc>',cell_repl,r.group(),flags=re.S)
            assert ci==len(cells)
            ri+=1
            return result
        result=re.sub(r'<a:tr\b[^>]*>.*?</a:tr>',row_repl,block,flags=re.S)
        assert ri==len(rows)
        LOG.append({'slide':number,'table':sid,'after':rows})
        return result
    xml=re.sub(r'<p:graphicFrame\b[^>]*>.*?</p:graphicFrame>',frame_repl,xml,flags=re.S)
    return xml.encode('utf-8')


def anonymize_example_chart(raw):
    """Keep the exact chart artwork; remove unsupported displayed text/values."""
    xml=raw.decode('utf-8')
    # Keep point values only as the original, unlabeled template illustration.
    # The fill-in checklist explicitly requires replacing this example data.
    xml=re.sub(r'<c:tx\b[^>]*>.*?</c:tx>',lambda m:re.sub(r'(<c:v>).*?(</c:v>)',r'\1\2',m.group(),flags=re.S),xml,flags=re.S)
    xml=re.sub(r'<c:cat\b[^>]*>.*?</c:cat>',lambda m:re.sub(r'(<c:v>).*?(</c:v>)',r'\1\2',m.group(),flags=re.S),xml,flags=re.S)
    xml=re.sub(r'(<c:show(?:Val|Percent|CatName|SerName)\s+val=")[^"]+("\s*/>)',r'\g<1>0\2',xml)
    xml=re.sub(r'<c:tickLblPos\s+val="[^"]+"\s*/>','<c:tickLblPos val="none"/>',xml)
    return xml.encode('utf-8')


def update_demand_chart(raw):
    xml=raw.decode('utf-8')
    series=list(re.finditer(r'<c:ser\b[^>]*>.*?</c:ser>',xml,re.S))
    assert len(series)==2
    replacement=[]
    for i,m in enumerate(series):
        block=m.group()
        if i==0:
            # Source has no 2020 short-video user figure: leave that point absent.
            vals={1:'9.34',2:'10.12',3:'10.53',4:'10.4'}
            def value_repl(v):
                section=v.group()
                def points(p):
                    idx=int(p.group(1))
                    if idx not in vals:return ''
                    return '<c:pt idx="'+str(idx)+'"><c:v>'+vals[idx]+'</c:v></c:pt>'
                return re.sub(r'<c:pt\s+idx="(\d+)"\s*>.*?</c:pt>',points,section,flags=re.S)
            block=re.sub(r'<c:val\b[^>]*>.*?</c:val>',value_repl,block,flags=re.S)
        replacement.append(block)
    for m,text in reversed(list(zip(series,replacement))):
        xml=xml[:m.start()]+text+xml[m.end():]
    return xml.encode('utf-8')


def update_chart_workbook(raw):
    data={
        'A1':'年份','B1':'短视频用户规模（亿人）','C1':'国内出游人次（亿人次）',
        'A2':'2020','B2':None,'C2':28.79,
        'A3':'2021','B3':9.34,'C3':32.46,
        'A4':'2022','B4':10.12,'C4':25.3,
        'A5':'2023','B5':10.53,'C5':48.91,
        'A6':'2024','B6':10.4,'C6':56.15,
    }
    out=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as src,zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            content=src.read(info.filename)
            if info.filename=='xl/worksheets/sheet1.xml':
                xml=content.decode('utf-8')
                def cell(m):
                    original=m.group();ref=re.search(r'\br="([A-Z]+\d+)"',original).group(1)
                    if ref not in data:return original
                    value=data[ref];opening=re.match(r'<c\b[^>]*>',original).group()
                    opening=re.sub(r'\s+t="[^"]*"','',opening)
                    if value is None:return opening+'</c>'
                    if isinstance(value,str):return opening[:-1]+' t="inlineStr"><is><t>'+html.escape(value)+'</t></is></c>'
                    return opening+'<v>'+str(value)+'</v></c>'
                xml=re.sub(r'<c\b[^>]*>.*?</c>',cell,xml,flags=re.S)
                content=xml.encode('utf-8')
            dst.writestr(info,content)
    return out.getvalue()


def add_source_notes(parts):
    existing_numbers=[int(re.search(r'notesSlide(\d+)\.xml$',n).group(1)) for n in parts if re.match(r'ppt/notesSlides/notesSlide\d+\.xml$',n)]
    next_number=max(existing_numbers,default=0)+1
    content_types=parts['[Content_Types].xml'].decode('utf-8')
    relns='http://schemas.openxmlformats.org/package/2006/relationships'
    for slide in range(1,21):
        numbers=SOURCE_SLIDES[slide]
        text=('文案来源：九州文擎_挑战杯_v4(1).pptx，第'+ '、'.join(map(str,numbers))+'页。按原版式压缩、分配文案。') if numbers else '第二份文案没有团队姓名、履历和成果材料。本页相关字段留空。'
        if slide in [4,6,11]:
            text+=' 本页图表保留原模板造型，清空示例标签，底层数值仍是模板示例，不能作为项目数据。请替换真实数据后使用。'
        if slide in [10,11,12,13,18,19]:
            text+=' 涉及方案设计、规划或待验证能力，不表示已经完成实证验证。'
        rp=f'ppt/slides/_rels/slide{slide}.xml.rels';rels=parts[rp].decode('utf-8')
        found=re.search(r'<Relationship\b[^>]*Type="[^"]*/notesSlide"[^>]*Target="([^"]+)"[^>]*/>',rels)
        if found:
            name='ppt/'+found.group(1).replace('../','')
            xml=parts[name].decode('utf-8')
            blocks=list(re.finditer(r'<p:sp\b[^>]*>.*?</p:sp>',xml,re.S))
            body=next(b for b in blocks if re.search(r'<p:ph\b[^>]*type="body"',b.group()))
            new=replace_body(body.group(),get_text(body.group())+'\n'+text)
            parts[name]=(xml[:body.start()]+new+xml[body.end():]).encode('utf-8')
            continue
        note_num=next_number;next_number+=1
        name=f'ppt/notesSlides/notesSlide{note_num}.xml'
        note=f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:notes xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/><p:sp><p:nvSpPr><p:cNvPr id="2" name="资料来源"/><p:cNvSpPr/><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:t>{html.escape(text)}</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>'''
        parts[name]=note.encode('utf-8')
        parts[f'ppt/notesSlides/_rels/notesSlide{note_num}.xml.rels']=(f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="{relns}"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster" Target="../notesMasters/notesMaster1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="../slides/slide{slide}.xml"/></Relationships>''').encode('utf-8')
        rid='rId'+str(max(map(int,re.findall(r'Id="rId(\d+)"',rels)),default=0)+1)
        rel=f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide{note_num}.xml"/>'
        parts[rp]=rels.replace('</Relationships>',rel+'</Relationships>').encode('utf-8')
        content_types=content_types.replace('</Types>',f'<Override PartName="/{name}" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/></Types>')
    parts['[Content_Types].xml']=content_types.encode('utf-8')


def validate(parts,original):
    ns={'a':'http://schemas.openxmlformats.org/drawingml/2006/main','p':'http://schemas.openxmlformats.org/presentationml/2006/main'}
    for name,raw in parts.items():
        if name.endswith('.xml') or name.endswith('.rels'):
            ET.fromstring(raw)
    for name,raw in original.items():
        if name.startswith(('ppt/media/','ppt/theme/','ppt/slideMasters/','ppt/slideLayouts/')):
            assert parts[name]==raw, 'Artwork/theme/layout changed: '+name
        if re.match(r'ppt/slides/slide\d+\.xml$',name):
            # Every visual/text formatting property must match. Only text nodes
            # and soft breaks may differ; presentation geometry stays exact.
            def structure(data):
                text=data.decode('utf-8')
                # Preserve all geometry and text-frame/paragraph properties.
                text=re.sub(r'<a:r\b[^>]*>.*?</a:r>','',text,flags=re.S)
                text=re.sub(r'<a:br\s*/>','',text)
                return text
            if structure(parts[name]) != structure(raw):
                a,b=structure(raw),structure(parts[name])
                i=next((i for i,(x,y) in enumerate(zip(a,b)) if x!=y),min(len(a),len(b)))
                print('STYLE DIFF',name,'OLD:',a[max(0,i-250):i+350],'NEW:',b[max(0,i-250):i+350])
                raise AssertionError('Non-text slide change: '+name)
            old_styles=set(re.findall(r'<a:rPr\b[^>]*(?:/>|>.*?</a:rPr>)',raw.decode('utf-8'),re.S))
            new_styles=set(re.findall(r'<a:rPr\b[^>]*(?:/>|>.*?</a:rPr>)',parts[name].decode('utf-8'),re.S))
            assert new_styles==old_styles,'Text run styles changed: '+name
            text=get_text(parts[name].decode('utf-8'))
            assert not re.search(r'点击.{0,8}(更换|添加)|更换文字|您的(内容|标题)|Please enter|标题[1-6]',text,re.I),name
    assert parts['ppt/presentation.xml']==original['ppt/presentation.xml']


with zipfile.ZipFile(SOURCE) as src:
    original={i.filename:src.read(i.filename) for i in src.infolist()}
    infos={i.filename:i for i in src.infolist()}
parts=dict(original)
for slide in range(1,21):
    name=f'ppt/slides/slide{slide}.xml'
    parts[name]=edit_slide(slide,parts[name])
for chart in range(1,5):
    name=f'ppt/charts/chart{chart}.xml'
    parts[name]=anonymize_example_chart(parts[name])
parts['ppt/charts/chart5.xml']=update_demand_chart(parts['ppt/charts/chart5.xml'])
# Correct the source measure in the existing chart annotation, text only.
parts['ppt/drawings/drawing1.xml']=parts['ppt/drawings/drawing1.xml'].replace('国人出游人数'.encode('utf-8'),'国内出游人次'.encode('utf-8'))
wb='ppt/embeddings/Microsoft_Excel_Worksheet4.xlsx'
parts[wb]=update_chart_workbook(parts[wb])
add_source_notes(parts)
validate(parts,original)
with zipfile.ZipFile(FINAL,'w',zipfile.ZIP_DEFLATED) as out:
    for name,raw in parts.items():
        out.writestr(infos.get(name,name),raw)
with zipfile.ZipFile(FINAL) as check:
    assert check.testzip() is None
(BASE/'edits.json').write_text(json.dumps(LOG,ensure_ascii=False,indent=2),encoding='utf-8')
(BASE/'validation.json').write_text(json.dumps({
    'slides':20,'text_changes':len(LOG),'all_original_media_unchanged':True,
    'all_original_shape_styles_and_geometry_unchanged':True,
    'original_sha256':hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
    'final_sha256':hashlib.sha256(FINAL.read_bytes()).hexdigest(),
},ensure_ascii=False,indent=2),encoding='utf-8')
import shutil
shutil.copy2(FINAL,BASE/'filled.pptx')
print(str(FINAL))
print('Text/table edits:',len(LOG))
print('All original media, slide geometry, font/paragraph styles, masters and layouts preserved.')
