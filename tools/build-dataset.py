#!/usr/bin/env python3
"""Build the site dataset: classify places, expand service rules, add pinyin.

Reads data/routes.json (raw parse) and writes data/bus.json (site payload)
plus data/places.json is inlined into bus.json.
"""
from __future__ import annotations

import json
import pathlib
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from pypinyin import Style, lazy_pinyin

# Windows consoles default to a legacy code page (cp1252); printing Chinese
# would raise UnicodeEncodeError, so force UTF-8 on the streams.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

HKT = timezone(timedelta(hours=8))


def _now_hkt() -> datetime:
    """Current time in Hong Kong time, as a fixed UTC+8 offset."""
    return datetime.now(HKT)


# ---------------------------------------------------------------- region rules
# (keyword, region, city). Longest / most specific keywords are checked first.
HK_KEYWORDS = [
    "香港国际机场（小车）", "香港国际机场", "香港机场", "香港亚洲国际博览馆", "亚洲国际博览馆",
    "亚洲国际博览会", "亚洲博览会", "香港新界", "香港海洋公园", "香港迪士尼乐园", "香港迪士尼",
    "将军澳东港城邨", "将军澳东港城", "将军澳健明邨", "将军澳建明邨", "将军澳景林邨",
    "将军澳新都城", "将军澳帝苑酒店", "将军澳", "油塘大本型", "油塘", "裕民坊凯汇",
    "裕民坊公共运输交滙处", "观塘APM", "观塘马蹄径", "观塘", "牛头角下邨", "牛头角",
    "铜锣湾时代广场", "铜锣湾鹅颈桥", "铜锣湾", "尖沙咀K11MUSEA", "尖沙咀中港城",
    "尖沙咀柯士甸车站", "尖沙咀圆方", "尖沙咀园方", "尖沙咀海港城", "尖沙咀",
    "旺角维景酒店", "旺角朗豪坊", "旺角洗衣街", "旺角油麻地", "旺角", "太子砵兰街",
    "太子上海街", "太子", "湾仔史钊域道", "湾仔港铁站", "湾仔（马宝道44号）",
    "湾仔（港铁站A1出口）", "湾仔", "上环信德中心", "上环（信德中心）", "上环",
    "中环康乐广场", "中港城", "中环", "尖東", "启德体育园", "近启德体育园", "启德",
    "黄大仙中心", "黄大仙", "钻石山", "九龙塘E出口", "九龙塘", "九龙湾港铁站", "九龙湾",
    "荃湾青山公路（千色店）", "荃湾青山道", "荃湾绿杨新村", "荃湾德海街", "如心广场（荃湾西站D口）",
    "荃湾如心广场", "葵湾如心广场", "葵芳新都会广场（NR332巴士站前）", "葵芳新都会广场",
    "葵湾", "葵芳", "荃湾", "屯门吉之岛", "屯门市广场", "屯门时代广场", "屯门",
    "元朗", "上水", "北角汇", "北角渣华道", "北角", "沙田（希尔顿中心）", "沙田",
    "大围", "迪士尼东涌（大巴）", "东涌东荟城（北门P3停车场）", "东涌东荟城", "東涌福朋/世茂喜来登酒店",
    "东涌", "东荟城", "东汇城", "AIRSIDE", "航天城11SKIES", "航天城", "国泰城后门候车处",
    "国泰城", "国泰货运站", "如心广场", "丽阁邨", "柏高.雅酒店", "柏高·雅酒店",
    "富豪香港酒店", "珀丽酒店", "康帝酒店", "丽宫酒店", "华厦大酒店", "香港",
    "小梅沙MGM美高梅酒店", "机场", "海洋公园", "迪士尼",
]

GBA_KEYWORDS = [
    # Guangzhou
    ("广州", "guangzhou", "广州"), ("番禺", "guangzhou", "广州"), ("花都", "guangzhou", "广州"),
    ("南沙", "guangzhou", "广州"), ("增城", "guangzhou", "广州"), ("从化", "guangzhou", "广州"),
    ("新塘", "guangzhou", "广州"), ("黄埔", "guangzhou", "广州"), ("暨南大学", "guangzhou", "广州"),
    ("客村", "guangzhou", "广州"), ("正佳广场（西门）", "guangzhou", "广州"),
    ("远洋大信新都汇西门广场", "zhongshan", "中山"), ("东区远洋大信新都汇西门广场", "zhongshan", "中山"),
    ("大信.新都汇", "zhongshan", "中山"), ("华陂南广交羊城驿站（地铁站A出口）", "guangzhou", "广州"),
    ("黄埔大道暨南大学门口", "guangzhou", "广州"), ("广州东方国际商业广场", "guangzhou", "广州"),
    ("广州黄埔珠江村", "guangzhou", "广州"), ("花园酒店", "guangzhou", "广州"),
    # Foshan
    ("佛山", "foshan", "佛山"), ("顺德", "foshan", "佛山"), ("南海", "foshan", "佛山"),
    ("三水", "foshan", "佛山"), ("高明", "foshan", "佛山"), ("西樵", "foshan", "佛山"),
    ("里水", "foshan", "佛山"), ("桂城", "foshan", "佛山"), ("大良", "foshan", "佛山"),
    ("容桂", "foshan", "佛山"), ("均安", "foshan", "佛山"), ("季华园", "foshan", "佛山"),
    ("祖廟", "foshan", "佛山"), ("紫云大道", "foshan", "佛山"), ("魁奇路", "foshan", "佛山"),
    ("九江南海中旅", "foshan", "佛山"), ("南海中旅（南海体育馆北2门）", "foshan", "佛山"),
    ("南海丝厂66文创园北门", "foshan", "佛山"), ("紫金城茶都", "foshan", "佛山"),
    ("紫金陈茶都", "foshan", "佛山"), ("完美金鹰广场（逸衡酒店）", "foshan", "佛山"),
    ("水汇城", "foshan", "佛山"), ("柏高·雅酒店（新会时代店）", "foshan", "佛山"),
    ("万达广场（桂城店）", "foshan", "佛山"),
    # Dongguan
    ("东莞", "dongguan", "东莞"), ("虎门", "dongguan", "东莞"), ("寮步", "dongguan", "东莞"),
    ("常平", "dongguan", "东莞"), ("塘厦", "dongguan", "东莞"), ("石排", "dongguan", "东莞"),
    ("中堂", "dongguan", "东莞"), ("清溪", "dongguan", "东莞"), ("凤岗", "dongguan", "东莞"),
    ("松山湖（大朗）", "dongguan", "东莞"), ("大朗", "dongguan", "东莞"), ("义容", "dongguan", "东莞"),
    # Zhuhai
    ("珠海", "zhuhai", "珠海"), ("拱北", "zhuhai", "珠海"),
    ("昌大昌广场（2号门口公交站）", "jiangmen", "台山"),
    # Zhongshan
    ("中山", "zhongshan", "中山"), ("小榄", "zhongshan", "中山"), ("石岐大信", "zhongshan", "中山"),
    ("棕榈彩虹", "zhongshan", "中山"), ("雅居乐世纪优活商业广场", "zhongshan", "中山"),
    ("盛景尚峰酒店永东东区站", "zhongshan", "中山"), ("华侨城（星晨站）", "zhongshan", "中山"),
    # Jiangmen
    ("江门", "jiangmen", "江门"), ("新会", "jiangmen", "江门"), ("冈州宾馆", "jiangmen", "江门"),
    ("台山", "jiangmen", "江门"), ("开平", "jiangmen", "江门"), ("恩平", "jiangmen", "江门"),
    ("鹤山", "jiangmen", "江门"), ("江海", "jiangmen", "江门"), ("蓬江", "jiangmen", "江门"),
    ("新熙花园", "jiangmen", "江门"), ("水口柏丽酒店", "jiangmen", "江门"),
    ("万达嘉华酒店", "jiangmen", "江门"), ("江海中环广场", "jiangmen", "江门"),
    ("潭江半岛酒店", "jiangmen", "江门"), ("怡怡酒店", "jiangmen", "江门"),
    ("银晶酒店", "jiangmen", "江门"), ("金鹰广场", "jiangmen", "江门"),
    # Zhaoqing
    ("肇庆", "zhaoqing", "肇庆"), ("四会", "zhaoqing", "肇庆"), ("小璐酒店", "zhaoqing", "肇庆"),
    ("星湖大酒店", "zhaoqing", "肇庆"), # Zhaoqing
    # Huizhou
    ("惠州", "huizhou", "惠州"), ("大亚湾", "huizhou", "惠州"), ("淡水", "huizhou", "惠州"),
    ("惠阳", "huizhou", "惠州"), ("惠东", "huizhou", "惠州"), ("仲恺", "huizhou", "惠州"),
    ("博罗", "huizhou", "惠州"), ("龙门", "huizhou", "惠州"), ("柏尔曼酒店", "huizhou", "惠州"),
    ("岭南雅苑", "huizhou", "惠州"), ("皇冠假日酒店", "huizhou", "惠州"),
    ("铂尔曼酒店", "huizhou", "惠州"), ("天悦柏嘉酒店", "huizhou", "惠州"), ("康帝酒店（惠州）", "huizhou", "惠州"),
    ("金銮酒店", "huizhou", "惠州"), ("城市候机楼（惠州）", "huizhou", "惠州"),
    ("黄埠（十里银滩）", "huizhou", "惠州"),
    # Yunfu
    ("云浮", "yunfu", "云浮"), ("罗定", "yunfu", "云浮"), ("新兴", "yunfu", "云浮"),
    # Macau
    ("澳门", "macau", "澳门"), ("澳門", "macau", "澳门"), ("新濠", "macau", "澳门"),
]

NEARBY_KEYWORDS = [
    ("阳江", "yangjiang", "阳江"), ("阳春", "yangchun", "阳春"), ("汕头", "shantou", "汕头"),
    ("湛江", "zhanjiang", "湛江"), ("汕尾", "shanwei", "汕尾"), ("红海湾", "shanwei", "汕尾"),
    ("梅州", "meizhou", "梅州"), ("华侨大厦", "meizhou", "梅州"), ("金德宝国际酒店", "meizhou", "梅州"),
    ("兴宁", "xingning", "兴宁"), ("帝豪大酒店", "xingning", "兴宁"), ("河源", "heyuan", "河源"),
    ("清远", "qingyuan", "清远"), ("国际大酒店（清远）", "qingyuan", "清远"), ("清新美林酒店", "qingyuan", "清远"),
    ("连州", "lianzhou", "连州"), ("化州", "huazhou", "化州"), ("紫金", "zijin", "紫金"),
    ("惠来", "huilai", "huilai"), ("海丰", "haifeng", "海丰"), ("和平", "heping", "heping"),
    ("九江", "jiujiang", "九江"), ("沙头维也纳酒店", "jiujiang", "九江"), ("雍憬明珠酒店", "jiujiang", "九江"),
    ("槎山", "qingyuan", "清远"), ("碧桂园（顺德）", "foshan", "佛山"),
]

SZ_KEYWORDS = [
    "深圳湾", "罗湖", "莲塘", "皇岗", "文锦渡", "福田", "前海", "宝安", "南山", "龙华",
    "龙岗", "光明", "平湖", "大鹏", "盐田", "沙井", "西乡", "福永", "松岗", "公明",
    "观澜", "坪地", "坑梓", "葵涌", "布吉", "坂田", "民治", "上梅林", "下梅林",
    "深圳", "蛇口", "机场", "山姆会员店", "壹方天地", "海雅缤纷", "登喜路", "甘坑古镇",
    "华发冰雪热血奇迹", "华发冰雪热雪奇迹", "COCO Park", "万科广场", "儿童公园",
    "大运中心", "万达广场（平湖）", "美爵酒店", "南山软件基地", "水边加油站",
    "前海华发冰雪热雪奇迹", "平湖万达广场", "光明美爵酒店", "龙岗COCO Park", "龙岗万科广场",
    # metro-station and district pickup points used by the cross-city coaches
    "大剧院", "岗厦北", "高新园", "深大", "车公庙", "后瑞", "松岗地铁", "沙井地铁",
    "福永地铁", "公明广场", "龙胜", "大运", "宝安中心", "壹方中心", "前海湾",
    "宝安地铁", "长安万科", "梧桐山南", "湾厦", "西丽", "白石洲", "桃园", "鲤鱼门",
    "翻身", "深圳北站", "民治地铁", "上梅林地铁", "红树湾", "深圳机场", "宝安机场",
    "机场", "地铁站", "客运站", "汽车站", "招呼站", "福田口岸", "深圳湾口岸",
]

# Explicit overrides for places whose city cannot be derived from the name
# alone.  Each entry was confirmed against the operator's own stop list or
# the address of the named hotel / mall.
OVERRIDES = {
    # --- Hong Kong -------------------------------------------------------
    "宝琳": ("hongkong", "香港"),
    "柯士甸巴士总站": ("hongkong", "香港"),
    "落马洲": ("hongkong", "香港"),
    "油尖\n（童军中心过境巴士总站）": ("hongkong", "香港"),
    # --- 中山 ------------------------------------------------------------
    "港口艾美酒店": ("zhongshan", "中山"),
    "上乘世纪公园": ("zhongshan", "中山"),
    "佳兆业.大都汇": ("zhongshan", "中山"),
    "佳兆业·大都汇": ("zhongshan", "中山"),
    "富逸城": ("zhongshan", "中山"),
    "富逸城TopPark": ("zhongshan", "中山"),
    "南区远洋天著": ("zhongshan", "中山"),
    "大信.新都汇": ("zhongshan", "中山"),
    "远洋大信新都汇西门广场": ("zhongshan", "中山"),
    "东区远洋大信新都汇西门广场": ("zhongshan", "中山"),
    "希尔顿逸林酒店": ("zhongshan", "中山"),
    "完美金鹰广场（逸衡酒店）": ("zhongshan", "中山"),
    "沙朗时代美宸": ("zhongshan", "中山"),
    # --- 广州 ------------------------------------------------------------
    "中国大酒店": ("guangzhou", "广州"),
    "华厦大酒店": ("guangzhou", "广州"),
    "华夏大酒店": ("guangzhou", "广州"),
    "花园酒店": ("guangzhou", "广州"),
    "广东迎宾馆": ("guangzhou", "广州"),
    "山水时尚酒店": ("guangzhou", "广州"),
    "山水时尚酒店（大沙东店）": ("guangzhou", "广州"),
    "华夏海珠广场（中国银行门口）": ("guangzhou", "广州"),
    "黄埔大道暨南大学门口": ("guangzhou", "广州"),
    "正佳广场（西门）": ("guangzhou", "广州"),
    "华陂南广交羊城驿站（地铁站A出口）": ("guangzhou", "广州"),
    "祈福酒店": ("guangzhou", "广州"),
    "长隆长颈鹿城堡酒店": ("guangzhou", "广州"),
    "美林天地（东座西门落客区）": ("guangzhou", "广州"),
    "广晟沁园": ("guangzhou", "广州"),
    # --- 佛山 ------------------------------------------------------------
    "丽致汇广场": ("foshan", "佛山"),
    "王府井逸菲酒店": ("foshan", "佛山"),
    "杏壇高捷酒店": ("foshan", "佛山"),
    "万达广场": ("foshan", "佛山"),
    "大瀝": ("foshan", "佛山"),
    # --- 东莞 ------------------------------------------------------------
    "康帝酒店": ("dongguan", "东莞"),
    "南城候机楼": ("dongguan", "东莞"),
    # --- 江门 ------------------------------------------------------------
    "保利中央公园": ("jiangmen", "江门"),
    "丽宫酒店": ("jiangmen", "江门"),
    "中天新城商场": ("jiangmen", "江门"),
    "中天新地商场": ("jiangmen", "江门"),
    "新华城商场": ("jiangmen", "江门"),
    "新华城商城": ("jiangmen", "江门"),
    "东汇城": ("jiangmen", "江门"),
    # --- 肇庆 ------------------------------------------------------------
    "中华茶楼尚景苑店": ("zhaoqing", "肇庆"),
    "水边加油站": ("zhaoqing", "肇庆"),
    # --- 惠州 ------------------------------------------------------------
    "柏塘": ("huizhou", "惠州"),
    "义容": ("huizhou", "惠州"),
    "佳兆业万豪酒店": ("huizhou", "惠州"),
    # --- 肇庆 ------------------------------------------------------------
    "中华茶楼尚景苑店": ("zhaoqing", "肇庆"),
    "水边加油站": ("zhaoqing", "肇庆"),
    "朗譽酒店（康乐北路）": ("zhaoqing", "肇庆"),
    "宝能国际体育演艺中心（场馆B门）": ("shenzhen", "深圳"),
    # --- 其他 ------------------------------------------------------------
    "福州": ("other", "福州"),
    "碣石": ("shanwei", "汕尾"),
}

# Hong Kong general holidays (gov.hk gazette) — used to flag public-holiday
# timetables and to mark the selected date.
HK_HOLIDAYS = {
    "2026": [
        ("2026-01-01", "元旦 The first day of January"),
        ("2026-02-17", "农历年初一 Lunar New Year's Day"),
        ("2026-02-18", "农历年初二 The second day of Lunar New Year"),
        ("2026-02-19", "农历年初三 The third day of Lunar New Year"),
        ("2026-04-03", "耶稣受难节 Good Friday"),
        ("2026-04-04", "耶稣受难节翌日 The day following Good Friday"),
        ("2026-04-06", "清明节翌日 The day following Ching Ming Festival"),
        ("2026-04-07", "复活节星期一翌日 The day following Easter Monday"),
        ("2026-05-01", "劳动节 Labour Day"),
        ("2026-05-25", "佛诞翌日 The day following the Birthday of the Buddha"),
        ("2026-06-19", "端午节 Tuen Ng Festival"),
        ("2026-07-01", "香港特别行政区成立纪念日 HKSAR Establishment Day"),
        ("2026-09-26", "中秋节翌日 The day following the Chinese Mid-Autumn Festival"),
        ("2026-10-01", "国庆节 National Day"),
        ("2026-10-19", "重阳节翌日 The day following Chung Yeung Festival"),
        ("2026-12-25", "圣诞节 Christmas Day"),
        ("2026-12-26", "圣诞节后第一个周日 The first weekday after Christmas Day"),
    ],
    "2027": [
        ("2027-01-01", "元旦 The first day of January"),
        ("2027-02-06", "农历年初一 Lunar New Year's Day"),
        ("2027-02-08", "农历年初三 The third day of Lunar New Year"),
        ("2027-02-09", "农历年初四 The fourth day of Lunar New Year"),
        ("2027-03-26", "耶稣受难节 Good Friday"),
        ("2027-03-27", "耶稣受难节翌日 The day following Good Friday"),
        ("2027-03-29", "复活节星期一 Easter Monday"),
        ("2027-04-05", "清明节 Ching Ming Festival"),
        ("2027-05-01", "劳动节 Labour Day"),
        ("2027-05-13", "佛诞 The Birthday of the Buddha"),
        ("2027-06-09", "端午节 Tuen Ng Festival"),
        ("2027-07-01", "香港特别行政区成立纪念日 HKSAR Establishment Day"),
        ("2027-09-16", "中秋节翌日 The day following the Chinese Mid-Autumn Festival"),
        ("2027-10-01", "国庆节 National Day"),
        ("2027-10-08", "重阳节 Chung Yeung Festival"),
        ("2027-12-25", "圣诞节 Christmas Day"),
        ("2027-12-27", "圣诞节后第一个周日 The first weekday after Christmas Day"),
    ],
}

# The nine Greater Bay Area cities plus Macau.  Hong Kong is out of scope:
# this site covers coaches leaving Shenzhen for the mainland GBA and Macau.
GBA_CITIES = [
    "广州", "佛山", "东莞", "珠海", "中山", "江门", "肇庆", "惠州", "云浮", "澳门",
]

HK_LIST = sorted(HK_KEYWORDS, key=len, reverse=True)
GBA_LIST = sorted(GBA_KEYWORDS, key=lambda x: len(x[0]), reverse=True)
NEARBY_LIST = sorted(NEARBY_KEYWORDS, key=lambda x: len(x[0]), reverse=True)
SZ_LIST = sorted(SZ_KEYWORDS, key=len, reverse=True)

REGION_LABEL = {
    "shenzhen": "深圳",
    "hongkong": "香港",
    "macau": "澳门",
    "guangzhou": "广州",
    "foshan": "佛山",
    "dongguan": "东莞",
    "zhuhai": "珠海",
    "zhongshan": "中山",
    "jiangmen": "江门",
    "zhaoqing": "肇庆",
    "huizhou": "惠州",
    "yunfu": "云浮",
    "yangjiang": "阳江",
    "yangchun": "阳春",
    "shantou": "汕头",
    "zhanjiang": "湛江",
    "shanwei": "汕尾",
    "meizhou": "梅州",
    "xingning": "兴宁",
    "heyuan": "河源",
    "qingyuan": "清远",
    "lianzhou": "连州",
    "huazhou": "化州",
    "zijin": "紫金",
    "huilai": "惠来",
    "haifeng": "海丰",
    "heping": "和平",
    "jiujiang": "九江",
    "other": "其他城市",
    "unknown": "其他",
}


def classify(name: str) -> tuple[str, str]:
    """Return (region_key, city_label) for a place name."""
    if not name:
        return "unknown", "其他"
    if name in OVERRIDES:
        return OVERRIDES[name]
    for kw in HK_LIST:
        if kw in name:
            return "hongkong", "香港"
    for kw, region, city in GBA_LIST:
        if kw in name:
            return region, city
    for kw, region, city in NEARBY_LIST:
        if kw in name:
            return region, city
    for kw in SZ_LIST:
        if kw in name:
            return "shenzhen", "深圳"
    return "unknown", "其他"


# Destinations that sit on a Macau border crossing.  Coaches stopping here
# continue into Macau, so they are tagged as serving Macau.
MACAU_GATEWAY = ("拱北", "珠海口岸", "横琴", "橫琴", "莲花口岸", "蓮花口岸", "港珠澳大桥")


def serves_macau(destination: str) -> bool:
    return any(k in (destination or "") for k in MACAU_GATEWAY)


# ---------------------------------------------------------------- pinyin
try:
    from opencc import OpenCC

    _CC = OpenCC("t2s")
    _CC_T = OpenCC("s2t")
except Exception:  # pragma: no cover - opencc is optional
    _CC = None
    _CC_T = None


def to_simplified(text: str) -> str:
    if not text:
        return ""
    if _CC is not None:
        return _CC.convert(text)
    return text


def to_traditional(text: str) -> str:
    """Best-effort traditional variant, used so both scripts are searchable."""
    if not text or _CC_T is None:
        return ""
    try:
        return _CC_T.convert(text)
    except Exception:
        return ""


CHINESE_RUN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+|[A-Za-z0-9]+")


def pinyin_of(name: str) -> dict:
    """Full pinyin + initials for a mixed Chinese/ASCII place name."""
    text = to_simplified(name)
    py_parts: list[str] = []
    init_parts: list[str] = []
    for chunk in CHINESE_RUN.findall(text):
        if chunk[0].isascii():
            py_parts.append(chunk.lower())
            init_parts.append(chunk[0].lower())
        else:
            py_parts.extend(lazy_pinyin(chunk, style=Style.NORMAL, errors="ignore"))
            init_parts.extend(lazy_pinyin(chunk, style=Style.FIRST_LETTER, errors="ignore"))
    return {"py": "".join(py_parts), "init": "".join(init_parts)}


# ---------------------------------------------------------------- schedule rules
DAY_PREFIX = [
    (re.compile(r"^周一至周五"), "mon-fri"),
    (re.compile(r"^周一至五"), "mon-fri"),
    (re.compile(r"^周一-五"), "mon-fri"),
    (re.compile(r"^周一至周五，"), "mon-fri"),
    (re.compile(r"^工作日"), "weekday"),
    (re.compile(r"^平日"), "weekday"),
    (re.compile(r"^周六至周日"), "weekend"),
    (re.compile(r"^周六日"), "weekend"),
    (re.compile(r"^周六、日"), "weekend"),
    (re.compile(r"^公众假期"), "holiday"),
]

GROUP_RE = re.compile(
    r"(?P<t>\d{1,2}:\d{2}(?:\s*[-—–~至]\s*\d{1,2}:\d{2})?)"
    r"(?:\s*[（(](?P<ann>[^）)]*)[）)])?"
)

RANGE_RE = re.compile(r"^(\d{1,2}:\d{2})\s*[-—–~至]\s*(\d{1,2}:\d{2})$")

# "间隔30分钟" / "间隔30、40、50分钟"  -> a repeating headway sequence
HW_SEQ_RE = re.compile(r"间隔\s*(\d+(?:\s*[、,，]\s*\d+)*)\s*分钟")
# "约20分钟一班" / "20-30分钟一班"     -> a line level fallback headway
HW_LINE_RE = re.compile(r"(?:约\s*)?(\d{1,3})(?:\s*[-—–~至]\s*(\d{1,3}))?\s*分钟[^，。；;]{0,4}班")
# "间隔时间较分散" -> headway unknown
IRREGULAR_RE = re.compile(r"较分散|不固定|视乎客流|不定期")


def _headways_from(seq_text: str) -> list[int]:
    return [int(x) for x in re.findall(r"\d+", seq_text)]


def parse_segments(raw: str, trips_text: str = "") -> list[dict]:
    """Turn a 班次表 cell into structured service segments.

    Some rows publish only a time window in 班次表 and list the actual
    departures in 出境总班次 (e.g. "三班（10:00、16:40、18:00）"), so the trip
    column is parsed as well.
    """
    segs: list[dict] = []
    if not raw:
        return segs
    for line in raw.split("\n"):
        line = line.strip()
        if not line:
            continue
        days = "all"
        for rx, d in DAY_PREFIX:
            m = rx.match(line)
            if m:
                days = d
                line = line[m.end():].strip()
                break
        # a trailing "（仅周六日发车）" / "（公众假期）" annotation applies to the whole line
        if days == "all":
            if re.search(r"仅周六日发车|仅周六、日发车", line):
                days = "weekend"
            elif re.search(r"公众假期", line):
                days = "holiday"

        line_hw = None
        line_hws: list[int] = []
        hm = HW_SEQ_RE.search(line)
        if hm:
            line_hws = _headways_from(hm.group(1))
            line_hw = line_hws[0]
        else:
            lm = HW_LINE_RE.search(line)
            if lm:
                if lm.group(2):
                    line_hws = [int(lm.group(1)), int(lm.group(2))]
                else:
                    line_hws = [int(lm.group(1))]
                line_hw = line_hws[0]

        found = False
        for g in GROUP_RE.finditer(line):
            found = True
            t = g.group("t").strip()
            ann = g.group("ann") or ""
            headway = None
            headways: list[int] = []
            irregular = bool(IRREGULAR_RE.search(ann))
            seq = HW_SEQ_RE.search(ann)
            if seq:
                headways = _headways_from(seq.group(1))
                headway = headways[0]
            elif HW_LINE_RE.search(ann):
                lm = HW_LINE_RE.search(ann)
                headways = (
                    [int(lm.group(1)), int(lm.group(2))]
                    if lm.group(2)
                    else [int(lm.group(1))]
                )
                headway = headways[0]
                irregular = irregular or bool(IRREGULAR_RE.search(ann))
            rm = RANGE_RE.match(t)
            if rm:
                segs.append(
                    {
                        "days": days,
                        "from": rm.group(1),
                        "to": rm.group(2),
                        "headway": headway if headway is not None else line_hw,
                        "headways": headways or line_hws,
                        "irregular": irregular,
                        "explicit": [],
                    }
                )
            else:
                segs.append(
                    {
                        "days": days,
                        "from": t,
                        "to": t,
                        "headway": None,
                        "headways": [],
                        "irregular": irregular,
                        "explicit": [t],
                    }
                )
        if not found and IRREGULAR_RE.search(line):
            segs.append(
                {
                    "days": days,
                    "from": None,
                    "to": None,
                    "headway": None,
                    "headways": [],
                    "irregular": True,
                    "explicit": [],
                }
            )

    # exact departures published in the 出境总班次 column
    if trips_text:
        trip_times = []
        for h, m in re.findall(r"(?<!\d)(\d{1,2})[:：.](\d{2})(?!\d)", trips_text):
            if 0 <= int(h) <= 23 and 0 <= int(m) <= 59:
                t = f"{int(h):02d}:{int(m):02d}"
                if t not in trip_times:
                    trip_times.append(t)
        has_rule = any(s["days"] != "all" for s in segs)
        if trip_times and not has_rule:
            segs.append(
                {
                    "days": "all",
                    "from": None,
                    "to": None,
                    "headway": None,
                    "headways": [],
                    "irregular": False,
                    "explicit": trip_times,
                }
            )
    return segs


def main() -> None:
    recs = json.loads((DATA / "routes.json").read_text(encoding="utf-8"))

    out_routes = []
    for r in recs:
        segs = parse_segments(r["service"]["raw"], r["trips_raw"])
        region, city = classify(r["destination"])
        origin_region, origin_city = classify(r["origin"])
        out_routes.append(
            {
                "id": f"{r['port']}-{r['no']}",
                "port": r["port"],
                "portName": r["port_name"],
                "kind": r["kind"],
                "kindLabel": r["kind_label"],
                "asOf": r["as_of"],
                "no": r["no"],
                "operator": r["operator"],
                "wechat": r["wechat"],
                "phone": r["phone"],
                "routeRaw": r["route_raw"],
                "origin": r["origin"],
                "originRegion": origin_region,
                "originCity": origin_city,
                "originArea": "",
                "originStops": [],
                "destination": r["destination"],
                "destinationDetail": r["destination_detail"],
                "destinationStops": [],
                "via": r["via"],
                "serviceRaw": r["service"]["raw"],
                "segments": segs,
                "fareRaw": r["fare"]["raw"],
                "fare": r["fare"]["amount"],
                "currency": r["fare"]["currency"] or "CNY",
                "fareAlts": r["fare"]["alts"],
                "fareNote": r["fare"]["note"],
                "trips": r["trips_raw"],
                "remark": r["remark"],
                "suspended": "停止营业" in r["remark"],
                "distanceKm": r["distance_km"],
                "durationH": r["duration_h"],
                "duration": "",
                "bay": r["bay"],
                "region": region,
                "city": city,
                "src": r["source_id"],
            }
        )

    # ---- merge the cross-city coach dataset (downtown Shenzhen pickups) ----
    gba_path = DATA / "gba_routes.json"
    if gba_path.exists():
        for g in json.loads(gba_path.read_text(encoding="utf-8")):
            out_routes.append(
                {
                    "id": g["id"],
                    "port": g["port"],
                    "portName": g["port_name"],
                    "kind": g["kind"],
                    "kindLabel": g["kind_label"],
                    "asOf": g["as_of"],
                    "no": g["no"],
                    "operator": g["operator"],
                    "wechat": g["wechat"],
                    "phone": g["phone"],
                    "routeRaw": g["route_raw"],
                    "origin": g["origin"],
                    "originRegion": g["origin_region"],
                    "originCity": g["origin_city"],
                    "originArea": g["origin_area"],
                    "originStops": g["origin_stops"],
                    "destination": g["destination"],
                    "destinationDetail": g["destination_detail"],
                    "destinationStops": g["destination_stops"],
                    "destinationRegion": g["destination_region"],
                    "destinationCity": g["destination_city"],
                    "via": "",
                    "serviceRaw": g["service_raw"],
                    "segments": g["segments"],
                    "fareRaw": g["fare_raw"],
                    "fare": g["fare"],
                    "currency": g["currency"],
                    "fareAlts": g["fare_alts"],
                    "fareNote": g["fare_note"],
                    "trips": g["trips"],
                    "remark": g["remark"],
                    "suspended": False,
                    "distanceKm": None,
                    "durationH": None,
                    "duration": g["duration"],
                    "bay": "",
                    "region": g["destination_region"],
                    "city": g["destination_city"],
                    "src": "gba-bus",
                }
            )

    # ---- scope: Shenzhen departures to the Greater Bay Area and Macau ----
    # The site covers coaches that leave Shenzhen.  Hong Kong is out of scope,
    # as are the inbound legs published by the same tables.
    out_routes = [
        r
        for r in out_routes
        if r["originRegion"] == "shenzhen" and r["region"] != "hongkong"
    ]
    for r in out_routes:
        r["macau"] = r["region"] == "macau" or serves_macau(r["destination"])

    # ---- place index (built after the merge so every name is covered) ----
    places: dict[str, dict] = {}
    for r in out_routes:
        names = [
            r.get("origin"),
            r.get("destination"),
            r.get("destinationDetail"),
            r.get("operator"),
            r.get("portName"),
            r.get("originArea"),
        ]
        names += r.get("originStops") or []
        names += r.get("destinationStops") or []
        for val in names:
            val = (val or "").strip()
            if not val or val in places:
                continue
            region, city = classify(val)
            py = pinyin_of(val)
            places[val] = {
                "name": val,
                "py": py["py"],
                "init": py["init"],
                "alt": to_traditional(val),
                "region": region,
                "city": city,
            }
    # keep the classifier's opinion for destinations that carry an explicit city
    for r in out_routes:
        p = places.get(r["destination"])
        if p and r.get("city") and r["city"] != "其他":
            p["region"] = r["region"]
            p["city"] = r["city"]

    # A character map so the browser can fold Traditional input down to the
    # Simplified form used in the data (澳門 -> 澳门, 廣州 -> 广州, ...).
    script_map: dict[str, str] = {}
    for name, p in places.items():
        alt = p.get("alt") or ""
        if len(alt) != len(name):
            continue
        for a, b in zip(alt, name):
            if a != b:
                script_map[a] = b
    for city in GBA_CITIES:
        trad = to_traditional(city)
        if len(trad) == len(city):
            for a, b in zip(trad, city):
                if a != b:
                    script_map[a] = b

    meta = {
        # fixed UTC+8 so the stamp means the same thing wherever the build
        # runs (the CI runner is on UTC, a local rebuild is not).
        "generated": _now_hkt().strftime("%Y-%m-%d %H:%M HKT"),
        "sources": [],
        "gbaCities": GBA_CITIES,
        "scriptMap": script_map,
        "holidays": {y: [{"date": d, "name": n} for d, n in v] for y, v in HK_HOLIDAYS.items()},
        "counts": {
            "routes": len(out_routes),
            "places": len(places),
            "crossBorder": sum(1 for r in out_routes if r["kind"] == "cross_border"),
            "coach": sum(1 for r in out_routes if r["kind"] == "coach"),
            "cityCoach": sum(1 for r in out_routes if r["kind"] == "city_coach"),
        },
        "regionLabels": REGION_LABEL,
    }
    src_meta = {
        "13080440": ("深圳湾口岸", "https://ka.sz.gov.cn/bmfw/kazb/content/post_13080440.html"),
        "13080419": ("罗湖汽车站", "https://ka.sz.gov.cn/bmfw/kazb/content/post_13080419.html"),
        "13080428": ("莲塘口岸", "https://ka.sz.gov.cn/bmfw/kazb/content/post_13080428.html"),
        "13080435": ("文锦渡口岸", "https://ka.sz.gov.cn/bmfw/kazb/content/post_13080435.html"),
        "12985065": ("皇岗口岸", "https://ka.sz.gov.cn/bmfw/kazb/content/post_12985065.html"),
    }
    for pid, (name, url) in src_meta.items():
        used = [r for r in out_routes if r["src"] == pid]
        if not used:
            continue  # every route of this table fell outside the scope
        as_of = used[0]["asOf"]
        meta["sources"].append(
            {
                "id": pid,
                "name": name,
                "url": url,
                "asOf": as_of,
                "routes": len(used),
            }
        )
    meta["sources"].append(
        {
            "id": "gba-bus",
            "name": "跨市快线（深中／深莞／深珠）",
            "url": "https://github.com/msbecky5354/GBA-BUS",
            "asOf": "社群持续更新",
            "routes": sum(1 for r in out_routes if r["src"] == "gba-bus"),
        }
    )

    payload = {"meta": meta, "places": places, "routes": out_routes}
    blob = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    # newline="\n" keeps the output byte-identical on every platform, so the
    # CI runner never produces a spurious CRLF-only diff.
    (DATA / "bus.json").write_text(blob, encoding="utf-8", newline="\n")
    # also emit a plain-script copy so the page works from file:// without fetch()
    (DATA / "bus.js").write_text(
        "window.__BUS_DATA__=" + blob + ";\n", encoding="utf-8", newline="\n"
    )

    print(f"routes={len(out_routes)} places={len(places)}")
    print("size:", (DATA / "bus.json").stat().st_size, "bytes")
    print("\nregion tally (destination):", Counter(r["region"] for r in out_routes).most_common())
    print("\nunclassified destinations:")
    for name in sorted({r["destination"] for r in out_routes if r["region"] == "unknown"}):
        print("   ", name)


if __name__ == "__main__":
    sys.exit(main())
