"""Resolve draft fields against the lease text, retaining page-level provenance."""
import re
from collections import defaultdict
from datetime import date
from unicodedata import normalize

from mall_ops.extraction import HEADER


DATE = r'(?<!\d)(\d{4})[年./-](\d{1,2})[月./-](\d{1,2})日?(?!\d)'
MONEY = r'(?:人民币|RMB|CNY|[¥￥])?_*(\d[\d,]*(?:\.\d+)?)_*(万?)元'
UNIT = r'[A-Za-z0-9][A-Za-z0-9-]{0,39}'
AUTH = re.compile(r'^(?:(?:附件|附录)[一二三四五六七八九十\d]*[、:：]?)?(?:(?:商标(?:注册|使用)?|品牌)(?:授权|许可)(?:使用)?(?:协议|合同|书|证明)|授权委托书|营业执照|知识产权授权文件)')
AMEND = re.compile(r'^(?:(?:附件|附录)[一二三四五六七八九十\d]*[、:：]?)?(?:(?:房屋)?租赁合同)?补充(?:协议|条款)')
EVENTS = {'handover_date':r'(?:交付|交房|交铺)(?:日期|日|时间)', 'opening_date':r'(?:开业|开店)(?:日期|日|时间)'}


def compact(value):
    return re.sub(r'\s+', '', normalize('NFKC', value))


def dates(line):
    values = []
    for match in re.finditer(DATE, line):
        try:
            values.append(date(*map(int, match.groups())).isoformat())
        except ValueError:
            continue
    return values


def resolve_sources(result, pages):
    """Prefer explicit lease labels and amendments. Equal-priority conflicts stay open."""
    choices = defaultdict(list)
    allowed = {}
    mall_names = set()
    unit_rows = defaultdict(list)
    sections = []
    scope = 'lease'
    for p in pages:
        number = p['page']
        lines = [compact(s) for s in p['text'].splitlines() if s.strip()]
        title = ''.join(lines[:2])
        if AUTH.match(title):
            scope = 'authorization'
        elif AMEND.match(title):
            scope = 'amendment'
        elif re.match(r'^(附件|附表|附录|房屋租赁合同|商铺租赁合同|安全生产协议)', title):
            scope = 'lease'
        # Also handle an annex starting partway through a page.
        kept = []
        for line in lines:
            if AUTH.match(line) and not re.search(r'\.{3}|…',line):
                scope = 'authorization'
            elif AMEND.match(line) and not re.search(r'\.{3}|…',line):
                scope = 'amendment'
            if scope == 'authorization' or re.search(r'商标.{0,8}(?:授权期限|许可期限|有效期)|(?:商标|品牌)(?:注册)?许可[方人]',line):
                continue
            kept.append(line)
            sections.append((number,scope,line))
        allowed[number] = '\n'.join(kept)

    def add(key,value,rank,page,quote):
        choices[key].append((rank,value,page,quote))

    for i,(page,scope,line) in enumerate(sections):
        priority = 10 if scope=='amendment' else 0
        m = re.search(r'(?:乙方\(承租[人方]\)|承租[人方](?:\(乙方\))?|乙方|租户名称)[:：]_*[【「]?([^:：,，。;；【】()]{2,70}?(?:公司|企业|商行|经营部|工作室|事务所|合作社))(?=$|[)（(,，。;；】])',line)
        if m:
            add('merchant_name',m[1],4+priority,page,line)
        m = re.search(r'(?:经营_+([^_]+)_+品牌|(?:商铺名称|门店名称|经营品牌|品牌名称)[:：]_*(.{1,48}?)(?:_|$))',line)
        if m:
            add('brand_name',m[1] or m[2],4+priority,page,line)
        for pat in (r'[“「"]([^“”「」"]{2,60})[”」"]商场',r'^(?:商场(?:名称)?|项目名称|购物中心名称)[:：]([^。;；]{2,60})$',r'^([^:：。]{2,40}(?:中心|广场|商场|购物城))项目$'):
            m=re.search(pat,line)
            if m: mall_names.add(m[1])
        for key,pattern in EVENTS.items():
            for label in re.finditer(pattern,line):
                tail = re.split(r'[。;；]',line[label.end():],maxsplit=1)[0]
                # A clause giving both events on one line belongs to each label separately.
                tail = re.split('|'.join(EVENTS.values()),tail,maxsplit=1)[0]
                changed = re.split(r'(?:变更|调整|修改|顺延|延期|更改|改)(?:为|至|到)',tail)
                segment = changed[-1]
                if re.search(r'另行(?:书面)?(?:约定|通知|确定)|尚未确定|待定',segment) or (
                        len(changed)>1 and not dates(segment)) or (
                        scope=='amendment' and re.search(r'顺延|延期|推迟|提前',tail) and not dates(segment)):
                    add(key,None,6+priority,page,line)
                    continue
                if re.search(r'如|若|假设|例如',line[:label.start()] + tail[:8]):
                    continue
                if not re.match(r'^(?:[:：为自于_【(]|\d|由|从|定于|确定为|调整|变更|修改|改为|延期|顺延|更改)',tail):
                    continue
                ds=dates(segment)
                if len(ds)==1:
                    rank=6 if '实际' in line[max(0,label.start()-2):label.start()] else 4
                    add(key,ds[0],rank+priority,page,line)
        if re.search(r'租赁期(?:限)?[:：为自从]|租期[:：为自从]|租赁期限自',line):
            span=line
            if len(dates(span))<2 and i+1<len(sections) and sections[i+1][0]==page:
                span+=sections[i+1][2]
            amended=re.split(r'(?:变更|调整|修改)(?:为|至)',span)[-1]
            ds=dates(amended)
            if len(ds)==2 and ds[0]<=ds[1]:
                for key,value in zip(('lease_start','lease_end'),ds):
                    add(key,value,4+priority,page,span)
        if re.search(r'履约保证金|租赁(?:保证金|押金)|(?:^|[。;；])押金',line):
            clause=line
            end=page
            for n,sc,nextline in sections[i+1:i+5]:
                if n>page+1 or sc!=scope or re.search(r'^(?:第|装修|施工|煤气|燃气|水电|附件|附表)',nextline): break
                if re.search(r'(?:合计|总计|共计|之和[,，]?即)(?:为)?'+MONEY,clause): break
                if '。' in clause: break
                if re.fullmatch(r'\d+/\d+',nextline): continue
                clause+=nextline
                end=n
            total=re.search(r'(?:合计|总计|共计|之和[,，]?即)(?:为)?'+MONEY,clause)
            direct=re.search(r'(?:履约保证金|租赁保证金|押金)(?:为|[:：]|金额为|共计)*'+MONEY,line)
            m=total or direct
            if m:
                amount=float(m[1].replace(',',''))*(10000 if m[2] else 1)
                add('deposit_amount',amount,5+priority,f'{page}–{end}' if total and end!=page else page,clause[:450])
        m=re.search(r'(?:商铺号码|铺位编号|商铺编号|铺位号|铺号|铺位)[:：]('+UNIT+r')(?:室|号)?(?:$|[,，;；。])',line)
        if m:
            code=m[1]
            area=None
            for n,_,near in sections[i:i+6]:
                if n!=page or (near!=line and re.search(r'铺位号|商铺号码|铺号',near)): break
                a=re.search(r'(?:合同计租面积|计租面积|租赁面积|面积)[:：为]*(\d+(?:\.\d+)?)(?:平方米|m2|㎡)',near,re.I)
                if a: area=float(a[1]);break
            unit_rows[code].append((page,area,line))

    for evidence in result['evidence']:
        page=evidence['page']
        text=allowed.get(page,'')
        if not text: continue
        h=evidence['header']
        quote=compact(h.get('_quote',''))
        for key in ('merchant_name','brand_name','lease_start','lease_end','deposit_amount',*EVENTS):
            value=h.get(key)
            if value is None: continue
            if key in ('merchant_name','brand_name'):
                backed=compact(str(value)) in text and compact(str(value)) in quote
            elif key=='deposit_amount':
                backed=any(re.search(r'押金|履约保证金|securitydeposit',ln,re.I) and
                           not re.search(r'装修|施工证|门禁|煤气',ln) and
                           re.search(r'(?<![\d.])'+re.escape(format(value,'f').rstrip('0').rstrip('.') if isinstance(value,float) else str(value))+r'(?![\d.])',ln.replace(',','')) for ln in text.splitlines())
            else:
                marker={'lease_start':r'租期|租赁期|leaseterm|leaseperiod','lease_end':r'租期|租赁期|leaseterm|leaseperiod',**EVENTS}[key]
                backed=any(re.search(marker,ln,re.I) and value in dates(ln) for ln in text.splitlines())
            if backed: add(key,value,1,page,h.get('_quote','')[:220])
        for row in evidence['units']:
            code=str(row.get('unit') or '').strip()
            if not re.fullmatch(UNIT,code) or not re.search(r'(?<![A-Za-z0-9])'+re.escape(code)+r'(?![A-Za-z0-9])',text): continue
            if not re.search(r'(?:层|铺位|铺号|房号|号码|室|房屋|平面图|unit|shop)',text,re.I): continue
            if re.search(re.escape(code)+r'(?:平方米|m2|㎡)',text,re.I) and code.isdigit(): continue
            area=row.get('leased_area')
            if area and not re.search(re.escape(f'{area:g}')+r'(?:平方米|m2|㎡)',text,re.I): area=None
            unit_rows[code].append((page,area,row.get('_quote','')[:220]))

    notes=[]
    header=result['header']
    for key in ('merchant_name','brand_name','lease_start','lease_end','deposit_amount',*EVENTS):
        header.pop(key,None)
        candidates=choices[key]
        if not candidates: continue
        rank=max(c[0] for c in candidates)
        best=[c for c in candidates if c[0]==rank]
        values={c[1] for c in best}
        refs='、'.join(dict.fromkeys(str(c[2]) for c in best))
        if len(values)==1 and best[0][1] is not None:
            header[key]=best[0][1]
            notes.append(f'{HEADER[key]}：{best[0][1]}（PDF第{refs}页）。')
            result['warnings']=[w for w in result['warnings'] if w!=f'{HEADER[key]}存在不同提取值，已留空，请查原件。']
        else:
            notes.append(f'{HEADER[key]}待核对：PDF第{refs}页有不同取值或另行确定的约定。')
    result['units']=[]
    for code,entries in unit_rows.items():
        areas={a for _,a,_ in entries if a is not None and a>0}
        chosen=next((e for e in entries if e[1] in areas),entries[0])
        result['units'].append({'unit':code,'leased_area':areas.pop() if len(areas)==1 else None,
                                'clause_ref':f'PDF第{chosen[0]}页','notes':chosen[2]})
    result['mall_name']=next(iter(mall_names)) if len(mall_names)==1 else None
    result['draft_sources']=notes
    return result
