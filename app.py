import ctypes
import json
import math
import os
import random
import threading
import tkinter as tk
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from tkinter import font as tkfont
from tkinter import ttk


UI_FONT_FAMILY = "Segoe UI"
DISPLAY_FONT_FAMILY = "Segoe UI Variable Display"


def enable_high_dpi_rendering() -> None:
    if os.name != "nt":
        return
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass


@dataclass(frozen=True)
class Factor:
    name: str
    weight: float
    score: int
    note: str


@dataclass(frozen=True)
class Theme:
    name: str
    score: int
    cycle: str
    entry_score: int
    x: int
    y: int
    note: str
    analysis: str


@dataclass(frozen=True)
class StockCandidate:
    name: str
    theme: str
    score: int
    verdict: str
    price: int
    stop_loss_pct: float
    market: str
    session: str
    currency: str
    symbol: str


class KRXCompanyTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self._row: list[str] = []
        self._cell: list[str] = []
        self._in_row = False
        self._in_cell = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self._row = []
            self._in_row = True
        elif self._in_row and tag in ("td", "th"):
            self._cell = []
            self._in_cell = True

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._in_cell:
            value = " ".join("".join(self._cell).split())
            self._row.append(value)
            self._in_cell = False
        elif tag == "tr" and self._in_row:
            if self._row:
                self.rows.append(self._row)
            self._row = []
            self._in_row = False


FACTORS = [
    Factor("세계뉴스", 0.12, 72, "미국 성장주와 글로벌 위험선호를 촉매로 반영"),
    Factor("세계시장구조", 0.11, 66, "미국-한국 수출주, 달러, 금리의 연결성 확인"),
    Factor("경제학", 0.10, 58, "금리와 유동성 국면이 공격적 매수에는 아직 중립"),
    Factor("경영학", 0.08, 69, "공급망 협상력과 마진 방어력을 별도 점수화"),
    Factor("심리학", 0.10, 74, "군중추종과 확증편향 위험을 감점 항목으로 추적"),
    Factor("인문학", 0.05, 61, "사회적 서사와 소비자 인식 변화를 낮은 가중치로 반영"),
    Factor("기술지표", 0.16, 78, "가격, 거래대금, 추세 지속성을 단기 확인용으로 사용"),
    Factor("주식 논문", 0.08, 63, "검증 설계와 가설 생성에만 사용, 직접 매매 규칙화 금지"),
    Factor("재무/밸류", 0.12, 57, "성장 기대 대비 가격 부담을 감점"),
    Factor("수급/유동성", 0.08, 71, "기관/외국인 수급과 거래 가능성을 반영"),
]

FACTOR_DETAILS = {
    "세계뉴스": [
        ("해외 AI/반도체 뉴스", 76, "미국 성장주, 실적 발표, CAPEX 뉴스"),
        ("정책/금리/환율 뉴스", 63, "금리와 달러 변화가 위험선호에 미치는 영향"),
        ("호재/악재 키워드", 77, "수주, 투자, 실적, 규제, 부진 키워드"),
    ],
    "세계시장구조": [
        ("미국-한국 lead/lag", 69, "미국 기술주가 한국 수출주에 주는 선행 신호"),
        ("환율 민감도", 61, "USDKRW와 수출주/외국인 수급 관계"),
        ("글로벌 자금 흐름", 68, "나스닥, 반도체, 전력 인프라 쪽 자금 이동"),
    ],
    "경제학": [
        ("금리 국면", 55, "할인율과 성장주 밸류 부담"),
        ("유동성", 60, "위험자산 선호와 거래대금"),
        ("경기 사이클", 59, "수출, 설비투자, 재고 사이클"),
    ],
    "경영학": [
        ("공급망 협상력", 72, "대체 불가능성, 가격 전가력"),
        ("마진 방어력", 67, "원가 상승과 판가 전가"),
        ("경쟁우위 지속성", 68, "진입장벽과 고객 락인"),
    ],
    "심리학": [
        ("군중추종 위험", 66, "너무 붐비는 테마는 감점"),
        ("확증편향 방어", 77, "반대 근거가 있으면 점수 제한"),
        ("공포/탐욕 온도", 79, "뉴스 과열과 가격 추격 위험"),
    ],
    "인문학": [
        ("사회적 서사", 63, "AI, 에너지, 안보 같은 시대적 이야기"),
        ("소비자/대중 인식", 58, "대중 관심이 가격 서사로 확장되는지"),
        ("장기 구조 변화", 62, "기술과 사회 변화의 지속성"),
    ],
    "기술지표": [
        ("가격 추세", 80, "현재가와 기준가의 모멘텀"),
        ("과열/눌림", 74, "추격 매수 위험과 진입 위치"),
        ("거래 가능성", 79, "가격 변동과 체결 가능성"),
    ],
    "주식 논문": [
        ("검증 설계", 70, "워크포워드, 국면 분리, 민감도 검사"),
        ("팩터 가설", 62, "모멘텀, 밸류, 퀄리티 조합"),
        ("직접 규칙화 제한", 57, "논문 결과를 그대로 매매식으로 쓰지 않음"),
    ],
    "재무/밸류": [
        ("가격 부담", 52, "성장 기대 대비 밸류 부담"),
        ("이익 체력", 61, "영업이익과 마진 안정성"),
        ("재무 안정성", 58, "부채와 현금흐름"),
    ],
    "수급/유동성": [
        ("거래대금", 74, "실제 진입/청산 가능성"),
        ("외국인/기관 수급", 70, "현재는 API 연결 전 프록시 점수"),
        ("슬리피지 위험", 69, "거래비용과 체결 손실 가능성"),
    ],
}

THEMES = [
    Theme(
        "AI 반도체/HBM",
        91,
        "진행 사이클",
        63,
        120,
        100,
        "AI 인프라 투자의 핵심 축. 실적 확인력은 높지만 가격 부담도 같이 커짐",
        "좋은 테마지만 이미 시장의 중심에 있어 신규 진입은 눌림과 거래대금 재확인을 기다리는 편이 낫습니다.",
    ),
    Theme(
        "전력 인프라/전력기기",
        86,
        "초기-진행 전환",
        82,
        340,
        235,
        "데이터센터, 전력망, 변압기, 냉각 밸류체인으로 확산",
        "AI 반도체 다음으로 돈이 번질 가능성이 큽니다. 추격보다 조정 시 분할 접근 후보입니다.",
    ),
    Theme(
        "조선/해양플랜트",
        79,
        "관찰-진행",
        74,
        560,
        95,
        "수주잔고와 선가 흐름이 실적으로 연결되는 구간",
        "테마성보다 실적 사이클 성격이 강합니다. 시장 과열이 식을 때 방어형 성장 후보가 될 수 있습니다.",
    ),
    Theme(
        "방산/우주",
        76,
        "진행 후 과열 경계",
        56,
        575,
        330,
        "지정학, 수출 수주, 우주 산업 기대가 결합",
        "장기 구조는 좋지만 단기 가격 반영이 빠를 수 있어 신규 진입 점수는 낮췄습니다.",
    ),
    Theme(
        "로봇/피지컬 AI",
        73,
        "초기 관찰",
        78,
        330,
        395,
        "AI가 물리 세계로 확장된다는 서사가 강함",
        "다음 순환 후보입니다. 다만 실적보다 기대가 앞서기 쉬워 거래대금과 대장주 확인이 필요합니다.",
    ),
    Theme(
        "바이오 플랫폼",
        65,
        "관찰",
        61,
        120,
        365,
        "개별 임상과 기술수출 뉴스 중심으로 움직임",
        "강한 개별주는 나올 수 있지만 전체 테마 순환으로 보기에는 확인이 더 필요합니다.",
    ),
    Theme(
        "증권/자본시장",
        62,
        "초기 관찰",
        67,
        720,
        210,
        "거래대금 증가와 지수 상승 기대에 민감",
        "시장 전체가 강할 때 후행으로 붙는 후보입니다. 독립 테마보다는 장세 베팅 성격입니다.",
    ),
    Theme(
        "2차전지/소재",
        58,
        "바닥 관찰",
        64,
        700,
        420,
        "긴 조정 뒤 실적 회복과 정책 기대를 확인해야 하는 구간",
        "장기 구조는 남아 있지만 아직 주도 테마로 복귀했다고 보기는 이릅니다. 거래대금 회복이 먼저입니다.",
    ),
    Theme(
        "자동차/자율주행",
        60,
        "관찰",
        62,
        500,
        470,
        "전기차, 자율주행, 로봇택시 기대가 혼재",
        "개별 모멘텀은 가능하지만 테마 전체 확산은 아직 확인이 필요합니다.",
    ),
    Theme(
        "인터넷/플랫폼",
        55,
        "끝물 후 재평가",
        49,
        760,
        80,
        "광고, 커머스, AI 전환 기대가 있으나 성장률 재평가 필요",
        "가격이 싸 보이는 구간은 있지만 강한 순환 후보로 보려면 실적 개선 확인이 필요합니다.",
    ),
    Theme(
        "엔터/콘텐츠",
        57,
        "바닥 관찰",
        59,
        760,
        330,
        "팬덤, 투어, 플랫폼 수익화 흐름을 확인해야 하는 구간",
        "낙폭과대 반등은 가능하지만 주도 테마로 보려면 글로벌 매출 회복이 필요합니다.",
    ),
    Theme(
        "가상자산/블록체인",
        61,
        "고변동 관찰",
        55,
        250,
        470,
        "비트코인, 규제, ETF, 유동성에 민감",
        "순환 속도는 빠르지만 과최적화 위험이 커서 보조 테마로만 봅니다.",
    ),
    Theme(
        "시장 전수선별",
        68,
        "초기 관찰",
        75,
        480,
        550,
        "기존 테마 분류 밖의 종목을 가격, 거래량, 뉴스로 먼저 선별",
        "특정 서사에 억지로 맞추지 않고 종목 자체 신호가 강한 경우에만 정밀 분석 대상으로 올립니다.",
    ),
]

LINKS = [
    ("AI 반도체/HBM", "전력 인프라/전력기기"),
    ("AI 반도체/HBM", "로봇/피지컬 AI"),
    ("전력 인프라/전력기기", "조선/해양플랜트"),
    ("조선/해양플랜트", "방산/우주"),
    ("AI 반도체/HBM", "증권/자본시장"),
]

THEME_CYCLE_HISTORY = {
    "AI 반도체/HBM": ["2016-2018 메모리 슈퍼사이클", "2020-2021 비대면/서버", "2023-2026 AI/HBM"],
    "전력 인프라/전력기기": ["2016-2017 인프라 투자", "2021-2022 원자재/전력망", "2024-2026 데이터센터 전력"],
    "조선/해양플랜트": ["2016 구조조정 바닥", "2021 선가 회복", "2023-2026 수주잔고/실적 회복"],
    "방산/우주": ["2017 지정학", "2020 국방 예산", "2022-2026 수출/지정학"],
    "로봇/피지컬 AI": ["2017 자동화", "2021 메타버스/로봇", "2024-2026 피지컬 AI"],
    "바이오 플랫폼": ["2015-2018 신약/플랫폼", "2020 코로나/진단", "2023-2026 선별 임상/기술수출"],
    "2차전지/소재": ["2017 전기차 기대", "2020-2021 성장주", "2023 과열", "2025-2026 재평가"],
    "자동차/자율주행": ["2016 친환경차", "2020-2021 전기차", "2024-2026 자율주행/로봇택시"],
    "인터넷/플랫폼": ["2017 플랫폼 성장", "2020 비대면", "2022 금리 충격", "2025-2026 AI 전환 재평가"],
    "엔터/콘텐츠": ["2018 한류", "2020-2021 콘텐츠 플랫폼", "2023 투어 회복", "2025-2026 바닥 재평가"],
    "가상자산/블록체인": ["2017 코인", "2020-2021 유동성", "2024 ETF", "2025-2026 고변동 순환"],
    "증권/자본시장": ["2017 코스닥 활성", "2020 유동성 장세", "2023 거래대금 회복", "2025-2026 지수 베팅"],
    "시장 전수선별": ["테마 미분류 종목의 가격/거래량 기반 전수 스캔"],
}

SEASONAL_THEME_CYCLES = [
    {
        "name": "장마/태풍 피해 복구",
        "months": [6, 7, 8],
        "watch_from": 5,
        "why": "장마, 태풍, 침수, 폐기물 처리, 배수/수처리, 복구 예산 기대가 반복적으로 붙는 구간입니다.",
        "not_yet": "5월 말부터 선취매가 붙고, 실제 장마 뉴스가 나오면 추격 위험이 커집니다.",
        "symbols": ["067900.KQ", "060150.KQ", "029960.KQ"],
        "examples": "폐기물, 매립, 수처리, 배수관, 복구 장비",
    },
    {
        "name": "폭염/전력 피크",
        "months": [6, 7, 8],
        "watch_from": 5,
        "why": "냉방 수요, 전력 사용량, 변압기/전력망, 냉각 장비 기대가 여름마다 반복됩니다.",
        "not_yet": "폭염 예보 전 전력 인프라와 냉방 관련주를 먼저 봅니다.",
        "symbols": ["267260.KS", "010120.KS", "002700.KS"],
        "examples": "전력기기, 변압기, 냉방, 데이터센터 냉각",
    },
    {
        "name": "농업/비료/병충해",
        "months": [4, 5, 6, 7],
        "watch_from": 3,
        "why": "파종, 병충해, 장마 후 작황 우려, 곡물 가격 뉴스가 반복됩니다.",
        "not_yet": "봄부터 곡물/비료 뉴스가 나오면 다음 장마 테마와 같이 봅니다.",
        "symbols": ["025860.KS", "001550.KS", "002100.KS"],
        "examples": "비료, 농약, 종자, 곡물",
    },
    {
        "name": "미세먼지/황사",
        "months": [3, 4, 5],
        "watch_from": 2,
        "why": "봄철 황사와 대기질 뉴스가 공기청정, 필터, 마스크 테마를 반복적으로 자극합니다.",
        "not_yet": "2월 말부터 중국발 황사 예보와 대기질 뉴스를 봅니다.",
        "symbols": ["044340.KQ", "045520.KQ"],
        "examples": "공기청정기, 필터, 마스크",
    },
    {
        "name": "여름 휴가/여행",
        "months": [5, 6, 7],
        "watch_from": 4,
        "why": "성수기 예약, 항공/여행 수요, 면세/레저 기대가 반복됩니다.",
        "not_yet": "예약률과 유가, 환율을 함께 봐야 합니다.",
        "symbols": ["003490.KS", "039130.KS"],
        "examples": "항공, 여행사, 면세, 카지노",
    },
    {
        "name": "추석/명절 소비",
        "months": [8, 9],
        "watch_from": 7,
        "why": "선물세트, 택배, 음식료, 유통 수요가 명절 전 반복됩니다.",
        "not_yet": "명절 한 달 전부터 선물세트와 택배 물량 뉴스를 확인합니다.",
        "symbols": ["000120.KS", "049770.KS"],
        "examples": "택배, 음식료, 유통, 포장재",
    },
    {
        "name": "겨울 한파/난방",
        "months": [11, 12, 1],
        "watch_from": 10,
        "why": "한파, 난방비, 도시가스, 보일러, 에너지 가격 이슈가 겨울마다 반복됩니다.",
        "not_yet": "10월 말부터 기상청 한파 전망과 천연가스 가격을 같이 봅니다.",
        "symbols": ["036460.KS", "071320.KS", "009450.KS"],
        "examples": "도시가스, 지역난방, 보일러",
    },
    {
        "name": "연말 배당/금융",
        "months": [10, 11, 12],
        "watch_from": 9,
        "why": "배당 기준일과 주주환원 기대가 금융, 증권, 지주사에 반복적으로 붙습니다.",
        "not_yet": "가을부터 배당수익률, 자사주, 주주환원 발표를 봅니다.",
        "symbols": ["105560.KS", "016360.KS", "024110.KS"],
        "examples": "은행, 보험, 증권, 지주사",
    },
    {
        "name": "새학기/교육",
        "months": [1, 2, 8],
        "watch_from": 12,
        "why": "입시, 새학기, 교육 정책 뉴스가 방학 전후로 반복됩니다.",
        "not_yet": "12월과 7월에 정책/입시 변화 뉴스를 확인합니다.",
        "symbols": ["215200.KQ", "289010.KQ"],
        "examples": "교육, 입시, 온라인 학습",
    },
    {
        "name": "실적 시즌",
        "months": [1, 4, 7, 10],
        "watch_from": 12,
        "why": "분기 실적 발표 전후로 어닝 서프라이즈/쇼크 테마가 반복됩니다.",
        "not_yet": "실적 발표 2~3주 전 컨센서스 변화와 가이던스를 봅니다.",
        "symbols": ["005930.KS", "000660.KS", "NVDA", "MSFT"],
        "examples": "어닝 서프라이즈, 가이던스 상향, 실적 턴어라운드",
    },
    {
        "name": "AI 데이터센터 전력",
        "months": [2, 5, 8, 11],
        "watch_from": 1,
        "why": "빅테크 CAPEX, AI 서버 증설, 전력망 투자 발표가 분기별로 재점화됩니다.",
        "not_yet": "실적 발표 시즌마다 CAPEX 문구를 먼저 확인합니다.",
        "symbols": ["NVDA", "VRT", "GEV", "267260.KS"],
        "examples": "AI 서버, 전력망, 냉각, 변압기",
        "recent_start": "2023-01-01",
        "period_label": "2023년 AI 인프라 재점화 이후",
    },
]

DEFAULT_SEASONAL_STATS = {
    "장마/태풍 피해 복구": {"avg_return": 2.4, "hit_rate": 58.0, "samples": 90, "sources": "내장 기본값: 장마/태풍 월별 반복 패턴"},
    "폭염/전력 피크": {"avg_return": 3.1, "hit_rate": 61.0, "samples": 90, "sources": "내장 기본값: 여름 전력 피크 반복 패턴"},
    "농업/비료/병충해": {"avg_return": 1.8, "hit_rate": 55.0, "samples": 110, "sources": "내장 기본값: 봄~장마 작황/비료 반복 패턴"},
    "미세먼지/황사": {"avg_return": 1.2, "hit_rate": 52.0, "samples": 80, "sources": "내장 기본값: 봄철 황사 반복 패턴"},
    "여름 휴가/여행": {"avg_return": 1.6, "hit_rate": 54.0, "samples": 80, "sources": "내장 기본값: 성수기 예약/여행 반복 패턴"},
    "추석/명절 소비": {"avg_return": 1.1, "hit_rate": 53.0, "samples": 60, "sources": "내장 기본값: 명절 소비 반복 패턴"},
    "겨울 한파/난방": {"avg_return": 2.2, "hit_rate": 57.0, "samples": 85, "sources": "내장 기본값: 한파/난방 반복 패턴"},
    "연말 배당/금융": {"avg_return": 2.6, "hit_rate": 62.0, "samples": 95, "sources": "내장 기본값: 연말 배당 반복 패턴"},
    "새학기/교육": {"avg_return": 0.9, "hit_rate": 51.0, "samples": 70, "sources": "내장 기본값: 새학기/교육 정책 반복 패턴"},
    "실적 시즌": {"avg_return": 1.7, "hit_rate": 56.0, "samples": 120, "sources": "내장 기본값: 분기 실적 시즌 반복 패턴"},
    "AI 데이터센터 전력": {"avg_return": 5.8, "hit_rate": 66.0, "samples": 36, "sources": "내장 기본값: 2023년 이후 AI 데이터센터 전력 흐름"},
}

RISK_CHECKS = [
    ("아웃오브샘플", True, "학습 구간 밖에서도 방향성이 유지되는지 확인"),
    ("워크포워드", False, "시계열 순서를 지킨 반복 검증 필요"),
    ("파라미터 민감도", True, "기간과 임계값이 바뀌어도 결론이 유지되어야 함"),
    ("거래비용", False, "수수료, 세금, 슬리피지 반영 전 성과는 신뢰 제한"),
    ("국면 분리", False, "금리/환율/위험선호 국면별 성과 분리 필요"),
    ("설명 가능성", True, "사람이 이해 가능한 투자 가설이 있어야 함"),
]

STOCKS = [
    StockCandidate("SK하이닉스", "AI 반도체/HBM", 86, "강세, 신규 추격 주의", 418000, 0.065, "KRX", "정규장", "KRW", "000660.KS"),
    StockCandidate("삼성전자", "AI 반도체/HBM", 79, "대형주 수급 확인", 185000, 0.055, "KRX", "정규장", "KRW", "005930.KS"),
    StockCandidate("HD현대일렉트릭", "전력 인프라/전력기기", 84, "다음 순환 핵심", 612000, 0.07, "KRX", "정규장", "KRW", "267260.KS"),
    StockCandidate("LS ELECTRIC", "전력 인프라/전력기기", 81, "조정 시 후보", 286000, 0.07, "KRX", "정규장", "KRW", "010120.KS"),
    StockCandidate("HD한국조선해양", "조선/해양플랜트", 77, "실적 사이클 관찰", 238000, 0.06, "KRX", "정규장", "KRW", "009540.KS"),
    StockCandidate("한화에어로스페이스", "방산/우주", 71, "좋지만 과열 경계", 405000, 0.075, "KRX", "정규장", "KRW", "012450.KS"),
    StockCandidate("NVDA", "AI 반도체/HBM", 88, "미국 AI 대장주", 205000, 0.075, "US", "데이/프리/정규/애프터", "USD-KRW", "NVDA"),
    StockCandidate("AMD", "AI 반도체/HBM", 77, "AI 반도체 후발 순환", 235000, 0.08, "US", "데이/프리/정규/애프터", "USD-KRW", "AMD"),
    StockCandidate("MSFT", "AI 반도체/HBM", 74, "AI 클라우드 CAPEX 확인", 690000, 0.055, "US", "데이/프리/정규/애프터", "USD-KRW", "MSFT"),
    StockCandidate("GE Vernova", "전력 인프라/전력기기", 79, "미국 전력 인프라", 520000, 0.075, "US", "데이/프리/정규/애프터", "USD-KRW", "GEV"),
    StockCandidate("VRT", "전력 인프라/전력기기", 82, "데이터센터 전력/냉각", 235000, 0.085, "US", "데이/프리/정규/애프터", "USD-KRW", "VRT"),
    StockCandidate("TSLA", "로봇/피지컬 AI", 70, "피지컬 AI 기대주", 270000, 0.09, "US", "데이/프리/정규/애프터", "USD-KRW", "TSLA"),
]

US_SYMBOL_DIRECTORY_URLS = (
    "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt",
    "https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt",
)
KRX_COMPANY_URLS = (
    ("KOSPI", "KS", "https://kind.krx.co.kr/corpgeneral/corpList.do?method=download&searchType=13&marketType=stockMkt"),
    ("KOSDAQ", "KQ", "https://kind.krx.co.kr/corpgeneral/corpList.do?method=download&searchType=13&marketType=kosdaqMkt"),
)
MARKET_SCAN_BATCH_SIZE = 48
MARKET_SCAN_KEEP = 36

FALLBACK_MARKET_UNIVERSE = [
    ("AAPL", "Apple", "US"),
    ("AMZN", "Amazon", "US"),
    ("GOOGL", "Alphabet", "US"),
    ("META", "Meta Platforms", "US"),
    ("AVGO", "Broadcom", "US"),
    ("MU", "Micron", "US"),
    ("ARM", "Arm Holdings", "US"),
    ("SMCI", "Super Micro Computer", "US"),
    ("PLTR", "Palantir", "US"),
    ("CRWD", "CrowdStrike", "US"),
    ("ORCL", "Oracle", "US"),
    ("TSM", "TSMC", "US"),
    ("ASML", "ASML", "US"),
    ("ETN", "Eaton", "US"),
    ("CEG", "Constellation Energy", "US"),
    ("CCJ", "Cameco", "US"),
    ("RKLB", "Rocket Lab", "US"),
    ("LMT", "Lockheed Martin", "US"),
    ("COIN", "Coinbase", "US"),
    ("MSTR", "Strategy", "US"),
    ("035420.KS", "NAVER", "KRX"),
    ("035720.KS", "카카오", "KRX"),
    ("373220.KS", "LG에너지솔루션", "KRX"),
    ("006400.KS", "삼성SDI", "KRX"),
    ("051910.KS", "LG화학", "KRX"),
    ("005380.KS", "현대차", "KRX"),
    ("000270.KS", "기아", "KRX"),
    ("068270.KS", "셀트리온", "KRX"),
    ("207940.KS", "삼성바이오로직스", "KRX"),
    ("247540.KQ", "에코프로비엠", "KRX"),
    ("086520.KQ", "에코프로", "KRX"),
    ("042660.KS", "한화오션", "KRX"),
    ("329180.KS", "HD현대중공업", "KRX"),
    ("047810.KS", "한국항공우주", "KRX"),
    ("272210.KS", "한화시스템", "KRX"),
    ("034020.KS", "두산에너빌리티", "KRX"),
    ("066970.KQ", "엘앤에프", "KRX"),
    ("352820.KS", "하이브", "KRX"),
    ("041510.KQ", "에스엠", "KRX"),
    ("259960.KS", "크래프톤", "KRX"),
]

THEME_KEYWORDS = {
    "AI 반도체/HBM": ("semiconductor", "chip", "memory", "micron", "broadcom", "nvidia", "반도체", "하이닉스", "전자"),
    "전력 인프라/전력기기": ("electric", "energy", "power", "utility", "nuclear", "grid", "전력", "전기", "에너지", "원전", "냉각"),
    "조선/해양플랜트": ("ship", "marine", "offshore", "조선", "해양", "중공업"),
    "방산/우주": ("defense", "aerospace", "space", "rocket", "방산", "항공", "우주"),
    "로봇/피지컬 AI": ("robot", "automation", "palantir", "로봇", "자동화"),
    "바이오 플랫폼": ("bio", "pharma", "therapeutic", "medical", "바이오", "제약", "셀트리온"),
    "증권/자본시장": ("bank", "financial", "capital", "securities", "증권", "금융", "은행"),
    "2차전지/소재": ("battery", "lithium", "material", "배터리", "에코프로", "화학", "소재"),
    "자동차/자율주행": ("motor", "vehicle", "automotive", "tesla", "자동차", "현대차", "기아"),
    "인터넷/플랫폼": ("software", "cloud", "internet", "platform", "amazon", "alphabet", "meta", "naver", "카카오", "플랫폼"),
    "엔터/콘텐츠": ("entertainment", "media", "game", "content", "엔터", "게임", "하이브"),
    "가상자산/블록체인": ("bitcoin", "crypto", "coinbase", "blockchain", "가상자산", "블록체인"),
}

INITIAL_CAPITAL = 1_000_000

NEWS_QUERIES = [
    "한국 증시 반도체 HBM AI 인프라 호재 실적 발표 수주",
    "Korea stocks AI semiconductor HBM earnings capex order",
    "power infrastructure transformer data center Korea stocks earnings order",
    "shipbuilding defense Korea stocks order export earnings",
    "robot physical AI Korea stocks Nvidia investment",
    "US stock market Nvidia AMD Microsoft AI earnings guidance premarket after hours",
    "US data center power infrastructure Vertiv GE Vernova earnings order",
    "Nasdaq AI semiconductor earnings announcement market moving news",
]

POSITIVE_NEWS_WORDS = (
    "호재",
    "상승",
    "급등",
    "수주",
    "계약",
    "투자",
    "실적",
    "어닝",
    "상향",
    "증설",
    "수출",
    "공급",
    "랠리",
    "surge",
    "rally",
    "beats",
    "earnings",
    "order",
    "contract",
    "capex",
    "investment",
    "upgrade",
)

NEGATIVE_NEWS_WORDS = (
    "악재",
    "하락",
    "급락",
    "부진",
    "적자",
    "소송",
    "제재",
    "규제",
    "downgrade",
    "miss",
    "lawsuit",
    "sanction",
    "delay",
    "loss",
)


class StockIntelligenceApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("IwontYR 투자 분석기")
        self._configure_display()
        self.configure(bg="#f7f9fc")

        self.colors = {
            "bg": "#f7f7f8",
            "sidebar": "#ffffff",
            "panel": "#ffffff",
            "panel2": "#f7f7f8",
            "line": "#e5e5e5",
            "text": "#171717",
            "muted": "#6b6b6b",
            "green": "#12b76a",
            "yellow": "#f79009",
            "red": "#f04438",
            "blue": "#3182f6",
            "cyan": "#2e90fa",
            "soft": "#f0f6ff",
        }
        self.cash = INITIAL_CAPITAL
        self.positions: dict[str, dict[str, float]] = {}
        self.price_state = {stock.name: float(stock.price) for stock in STOCKS}
        self.last_quote_state = {stock.name: "대기" for stock in STOCKS}
        self.fx_rate = 1350.0
        self.quote_status = "시세 대기 중"
        self.quote_fetching = False
        self.trade_log: list[str] = []
        self.paper_trading_running = False
        self.tick_count = 0
        self.news_items: list[dict[str, str | int]] = []
        self.news_status = "뉴스 대기 중"
        self.news_fetching = False
        self.news_refresh_countdown = 0
        self.use_mock_price_movement = False
        self.entry_status = "대기 중"
        self.seasonal_stats: dict[str, dict[str, float | int | str]] = {
            name: values.copy() for name, values in DEFAULT_SEASONAL_STATS.items()
        }
        self.seasonal_fetching = False
        self.market_universe: list[dict[str, str]] = []
        self.scanned_stocks: list[StockCandidate] = []
        self.scan_best_by_symbol: dict[str, StockCandidate] = {}
        self.scan_metrics: dict[str, dict[str, float | str]] = {}
        self.stock_registry: dict[str, StockCandidate] = {stock.name: stock for stock in STOCKS}
        self.market_scan_running = False
        self.market_scan_offset = 0
        self.market_scan_round = 0
        self.market_scan_checked = 0
        self.market_scan_status = "시장 종목 목록 준비 중"

        self._setup_style()
        self._build_layout()
        self._render_static()
        self.after(1500, self._continuous_news_loop)
        self.after(800, self._continuous_quote_loop)
        self.after(2200, self.refresh_market_scan_async)
        self.after(65000, self._continuous_market_scan_loop)

    def _configure_display(self) -> None:
        available_fonts = set(tkfont.families(self))
        self.ui_font_family = UI_FONT_FAMILY if UI_FONT_FAMILY in available_fonts else "Malgun Gothic"
        self.display_font_family = DISPLAY_FONT_FAMILY if DISPLAY_FONT_FAMILY in available_fonts else self.ui_font_family
        dpi = max(96.0, float(self.winfo_fpixels("1i")))
        self.tk.call("tk", "scaling", max(1.333, min(2.0, dpi / 72.0)))
        for font_name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkCaptionFont", "TkSmallCaptionFont"):
            try:
                named_font = tkfont.nametofont(font_name)
                named_font.configure(family=self.ui_font_family, size=10)
            except tk.TclError:
                continue
        screen_width = self.winfo_screenwidth()
        screen_height = self.winfo_screenheight()
        width = min(1440, max(1080, int(screen_width * 0.88)))
        height = min(920, max(700, int(screen_height * 0.86)))
        x = max(0, (screen_width - width) // 2)
        y = max(0, (screen_height - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.minsize(min(1080, screen_width), min(700, screen_height))

    def _setup_style(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background=self.colors["bg"])
        style.configure("Panel.TFrame", background=self.colors["panel"], relief="flat")
        style.configure("TLabel", background=self.colors["bg"], foreground=self.colors["text"])
        style.configure("Muted.TLabel", foreground=self.colors["muted"])
        style.configure("Title.TLabel", font=(self.display_font_family, 20, "bold"))
        style.configure("PanelTitle.TLabel", background=self.colors["panel"], font=(self.display_font_family, 14, "bold"))
        style.configure("Accent.TButton", font=(self.ui_font_family, 11, "bold"), padding=(16, 11), background=self.colors["blue"], foreground="#ffffff", borderwidth=0)
        style.map("Accent.TButton", background=[("active", "#1b64da"), ("disabled", "#b8c4d5")], foreground=[("disabled", "#ffffff")])
        style.configure("TButton", font=(self.ui_font_family, 10, "bold"), padding=(12, 8), background="#f2f6fc", foreground=self.colors["text"], borderwidth=0)
        style.map("TButton", background=[("active", "#dcecff"), ("disabled", "#eef2f7")], foreground=[("disabled", "#98a2b3")])
        style.configure("Treeview", background=self.colors["panel"], fieldbackground=self.colors["panel"], foreground=self.colors["text"], rowheight=36, font=(self.ui_font_family, 10), borderwidth=0)
        style.configure("Treeview.Heading", background=self.colors["panel2"], foreground=self.colors["text"], font=(self.ui_font_family, 10, "bold"), padding=(7, 9))
        style.configure("TNotebook", background=self.colors["bg"], borderwidth=0)
        style.configure("TNotebook.Tab", background="#ffffff", foreground=self.colors["muted"], padding=(18, 11), font=(self.ui_font_family, 10, "bold"), borderwidth=0)
        style.map("TNotebook.Tab", background=[("selected", "#eaf3ff"), ("active", "#f3f8ff")], foreground=[("selected", self.colors["blue"])])
        style.configure("Analysis.Horizontal.TProgressbar", troughcolor="#eef2f7", background=self.colors["blue"], bordercolor="#eef2f7", lightcolor=self.colors["blue"], darkcolor=self.colors["blue"])

    def _build_layout(self) -> None:
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        self.sidebar = tk.Frame(self, bg=self.colors["sidebar"], width=280)
        self.sidebar.grid(row=0, column=0, sticky="ns")
        self.sidebar.grid_propagate(False)

        self.main = tk.Frame(self, bg=self.colors["bg"])
        self.main.grid(row=0, column=1, sticky="nsew")
        self.main.columnconfigure(0, weight=1)
        self.main.rowconfigure(2, weight=1)

        tk.Label(self.sidebar, text="IwontYR", bg=self.colors["sidebar"], fg=self.colors["text"], font=(self.display_font_family, 20, "bold")).pack(anchor="w", padx=24, pady=(28, 0))
        tk.Label(self.sidebar, text="투자 분석 · 모의투자", bg=self.colors["sidebar"], fg=self.colors["muted"], font=(self.ui_font_family, 10)).pack(anchor="w", padx=24, pady=(3, 28))

        self.mode_label = tk.Label(self.sidebar, text="현재 모드: 모의투자", bg=self.colors["sidebar"], fg=self.colors["yellow"], font=(self.ui_font_family, 11, "bold"))
        self.mode_label.pack(anchor="w", padx=24, pady=(0, 20))

        self.analyze_button = ttk.Button(self.sidebar, text="종합 분석 실행", style="Accent.TButton", command=self.start_analysis)
        self.analyze_button.pack(fill="x", padx=24, pady=(0, 12))

        self.analysis_status_var = tk.StringVar(value="분석 상태: 대기")
        analysis_box = tk.Frame(self.sidebar, bg=self.colors["sidebar"], width=232, height=44)
        analysis_box.pack(anchor="w", padx=24, pady=(0, 14))
        analysis_box.pack_propagate(False)
        tk.Label(
            analysis_box,
            textvariable=self.analysis_status_var,
            bg=self.colors["sidebar"],
            fg=self.colors["cyan"],
            font=(self.ui_font_family, 10, "bold"),
            anchor="w",
            width=22,
        ).pack(anchor="w", fill="x", pady=(0, 6))
        self.analysis_progress = ttk.Progressbar(analysis_box, mode="determinate", maximum=4, value=0, length=232, style="Analysis.Horizontal.TProgressbar")
        self.analysis_progress.pack(anchor="w", fill="x")

        self.trade_button = ttk.Button(self.sidebar, text="모의거래 시작", command=self.toggle_paper_trading)
        self.trade_button.pack(fill="x", padx=24, pady=(0, 12))

        self.reset_button = ttk.Button(self.sidebar, text="계좌 초기화", command=self.reset_paper_trading)
        self.reset_button.pack(fill="x", padx=24)

        tk.Label(
            self.sidebar,
            text="초기자금 100만원\n실거래 주문 없음\n뉴스·시세 자동 반영",
            justify="left",
            bg=self.colors["sidebar"],
            fg=self.colors["muted"],
            font=(self.ui_font_family, 10),
        ).pack(anchor="w", padx=24, pady=28)

        header = tk.Frame(self.main, bg=self.colors["bg"])
        header.grid(row=0, column=0, sticky="ew", padx=24, pady=(22, 8))
        header.columnconfigure(0, weight=1)

        ttk.Label(header, text="시장 흐름과 종목 신호를 한 화면에서 봅니다", style="Title.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(header, text="실제 조회 시세, 뉴스, 테마 단계, 점수 조건을 모아 모의투자 결정을 돕습니다.", style="Muted.TLabel").grid(row=1, column=0, sticky="w", pady=(4, 0))

        self.summary_var = tk.StringVar(value="종합 분석 실행을 누르면 현재 시장 상태와 후보 종목을 다시 계산합니다.")
        tk.Label(self.main, textvariable=self.summary_var, anchor="w", bg=self.colors["soft"], fg=self.colors["text"], padx=18, pady=14, font=(self.ui_font_family, 11, "bold")).grid(row=1, column=0, sticky="ew", padx=24, pady=(0, 12))

        self.notebook = ttk.Notebook(self.main)
        self.notebook.grid(row=2, column=0, sticky="nsew", padx=24, pady=(0, 24))

        self.overview_tab = tk.Frame(self.notebook, bg=self.colors["bg"])
        self.theme_tab = tk.Frame(self.notebook, bg=self.colors["bg"])
        self.cycle_tab = tk.Frame(self.notebook, bg=self.colors["bg"])
        self.recommend_tab = tk.Frame(self.notebook, bg=self.colors["bg"])
        self.paper_tab = tk.Frame(self.notebook, bg=self.colors["bg"])
        self.factor_tab = tk.Frame(self.notebook, bg=self.colors["bg"])
        self.risk_tab = tk.Frame(self.notebook, bg=self.colors["bg"])
        self.help_tab = tk.Frame(self.notebook, bg=self.colors["bg"])

        self.notebook.add(self.overview_tab, text="홈")
        self.notebook.add(self.theme_tab, text="테마 단계")
        self.notebook.add(self.cycle_tab, text="10년 흐름")
        self.notebook.add(self.recommend_tab, text="추천")
        self.notebook.add(self.paper_tab, text="모의투자")
        self.notebook.add(self.factor_tab, text="점수 설명")
        self.notebook.add(self.risk_tab, text="검증")
        self.notebook.add(self.help_tab, text="용어")
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

    def _render_static(self) -> None:
        self._render_overview()
        self._render_theme_flow()
        self._render_cycle_history()
        self._render_recommendations()
        self._render_paper_trading()
        self._render_factors()
        self._render_risk()
        self._render_help()

    def _panel(self, parent: tk.Widget, row: int, column: int, title: str) -> tk.Frame:
        frame = tk.Frame(parent, bg=self.colors["panel"], highlightbackground=self.colors["line"], highlightthickness=1)
        frame.grid(row=row, column=column, sticky="nsew", padx=8, pady=8)
        tk.Label(frame, text=title, bg=self.colors["panel"], fg=self.colors["text"], font=(self.display_font_family, 13, "bold")).pack(anchor="w", padx=16, pady=(14, 9))
        return frame

    def _on_tab_changed(self, _event: tk.Event) -> None:
        tab_text = self.notebook.tab(self.notebook.select(), "text")
        hints = {
            "홈": "관심 종목과 테마 점수를 한 화면에서 다시 계산해 보여줍니다.",
            "테마 단계": "테마가 초기, 관찰, 진행, 조심 구간 중 어디에 있는지 봅니다.",
            "10년 흐름": "월별 반복 테마의 평균 수익률과 빈도를 확인합니다.",
            "추천": "아직 덜 오른 다음 후보 테마를 우선순위로 봅니다.",
            "모의투자": "실제 주문 없이 시세와 뉴스 기준으로 모의거래를 기록합니다.",
            "점수 설명": "각 요인이 최종 점수에 어떻게 들어가는지 확인합니다.",
            "검증": "과최적화와 착시를 막기 위한 체크리스트입니다.",
            "용어": "처음 쓰는 사람도 이해할 수 있게 핵심 용어를 풉니다.",
        }
        if not getattr(self, "analysis_running", False):
            self.after(60, lambda: self.summary_var.set(hints.get(tab_text, self.summary_var.get())))

    def _render_overview(self) -> None:
        self.overview_tab.columnconfigure(0, weight=1)
        self.overview_tab.columnconfigure(1, weight=1)
        self.overview_tab.rowconfigure(1, weight=1)

        metrics = tk.Frame(self.overview_tab, bg=self.colors["bg"])
        metrics.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        for i in range(4):
            metrics.columnconfigure(i, weight=1)

        self.metric_labels = {}
        metric_items = [
            ("market_mood", "시장 분위기", "지금 매수 환경이 좋은지"),
            ("theme_spread", "테마 확산도", "돈이 여러 테마로 번지는지"),
            ("validation_risk", "검증 위험", "신호를 믿기 전 확인할 위험"),
            ("goal_feasibility", "목표 현실성", "공격적 목표의 현재 가능성"),
        ]
        for i, (key, title, caption) in enumerate(metric_items):
            frame = tk.Frame(metrics, bg=self.colors["panel"], highlightbackground=self.colors["line"], highlightthickness=1)
            frame.grid(row=0, column=i, sticky="ew", padx=8, pady=8)
            tk.Label(frame, text=title, bg=self.colors["panel"], fg=self.colors["muted"], font=(self.ui_font_family, 10, "bold")).pack(anchor="w", padx=14, pady=(12, 0))
            label = tk.Label(frame, text="--", bg=self.colors["panel"], fg=self.colors["text"], font=(self.display_font_family, 20, "bold"))
            label.pack(anchor="w", padx=14, pady=(4, 2))
            tk.Label(frame, text=caption, bg=self.colors["panel"], fg=self.colors["muted"], font=(self.ui_font_family, 9)).pack(anchor="w", padx=14, pady=(0, 12))
            self.metric_labels[key] = label

        stock_panel = self._panel(self.overview_tab, 1, 0, "국내·미국 시장 스캐너 상위 후보")
        scan_header = tk.Frame(stock_panel, bg=self.colors["panel"])
        scan_header.pack(fill="x", padx=14, pady=(0, 8))
        self.market_scan_status_var = tk.StringVar(value=self.market_scan_status)
        tk.Label(scan_header, textvariable=self.market_scan_status_var, bg=self.colors["panel"], fg=self.colors["muted"], font=(self.ui_font_family, 9)).pack(side="left")
        self.market_scan_button = ttk.Button(scan_header, text="다음 종목 묶음 스캔", command=self.refresh_market_scan_async)
        self.market_scan_button.pack(side="right")
        self.stock_tree = ttk.Treeview(stock_panel, columns=("name", "market", "theme", "score", "verdict"), show="headings", height=10)
        self.stock_tree.heading("name", text="종목")
        self.stock_tree.heading("market", text="시장")
        self.stock_tree.heading("theme", text="테마")
        self.stock_tree.heading("score", text="점수")
        self.stock_tree.heading("verdict", text="상태")
        self.stock_tree.column("name", width=190)
        self.stock_tree.column("market", width=55, anchor="center")
        self.stock_tree.column("theme", width=150)
        self.stock_tree.column("score", width=60, anchor="center")
        self.stock_tree.column("verdict", width=130)
        self.stock_tree.pack(fill="both", expand=True, padx=14, pady=(0, 14))

        theme_panel = self._panel(self.overview_tab, 1, 1, "테마 랭킹")
        self.theme_list = tk.Text(theme_panel, height=12, bg=self.colors["panel"], fg=self.colors["text"], relief="flat", font=(self.ui_font_family, 10), wrap="word", spacing1=2, spacing3=4)
        self.theme_list.pack(fill="both", expand=True, padx=14, pady=(0, 14))

        self._refresh_stock_tree()
        for rank, theme in enumerate(self._ranked_themes(), start=1):
            self.theme_list.insert("end", f"{rank}. {theme.name} | {self._plain_cycle_name(theme.cycle)} | 세기 {theme.score} | 진입매력 {theme.entry_score}\n{theme.note}\n\n")
        self.theme_list.configure(state="disabled")

    def _refresh_stock_tree(self) -> None:
        for item in self.stock_tree.get_children():
            self.stock_tree.delete(item)
        candidates = sorted(self._all_active_stocks(), key=self._stock_score, reverse=True)
        for stock in candidates[:24]:
            theme = self._theme_by_name(stock.theme)
            stock_score = self._stock_score(stock)
            verdict = self._stock_verdict(stock, theme, stock_score)
            self.stock_tree.insert("", "end", values=(stock.name, stock.market, stock.theme, stock_score, verdict))

    def _render_theme_flow(self) -> None:
        self.theme_tab.rowconfigure(0, weight=1)
        self.theme_tab.columnconfigure(0, weight=3)
        self.theme_tab.columnconfigure(1, weight=1)
        self.canvas = tk.Canvas(self.theme_tab, bg="#f8fbff", highlightbackground=self.colors["line"], highlightthickness=1)
        self.canvas.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        self.canvas.bind("<Configure>", lambda _event: self.draw_theme_flow())

        ranking_panel = self._panel(self.theme_tab, 0, 1, "테마 랭킹")
        self.theme_tree = ttk.Treeview(ranking_panel, columns=("rank", "name", "cycle", "score", "entry"), show="headings", height=16)
        self.theme_tree.heading("rank", text="순위")
        self.theme_tree.heading("name", text="테마")
        self.theme_tree.heading("cycle", text="현재 단계")
        self.theme_tree.heading("score", text="세기")
        self.theme_tree.heading("entry", text="진입매력")
        self.theme_tree.column("rank", width=52, anchor="center")
        self.theme_tree.column("name", width=170)
        self.theme_tree.column("cycle", width=130)
        self.theme_tree.column("score", width=58, anchor="center")
        self.theme_tree.column("entry", width=58, anchor="center")
        self.theme_tree.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        for rank, theme in enumerate(self._ranked_themes(), start=1):
            self.theme_tree.insert("", "end", values=(rank, theme.name, self._plain_cycle_name(theme.cycle), theme.score, theme.entry_score))

    def draw_theme_flow(self) -> None:
        self.canvas.delete("all")
        width = max(self.canvas.winfo_width(), 360)
        height = max(self.canvas.winfo_height(), 320)

        for x in range(0, width, 48):
            self.canvas.create_line(x, 0, x, height, fill="#eef3f8")
        for y in range(0, height, 48):
            self.canvas.create_line(0, y, width, y, fill="#eef3f8")

        lanes = [
            ("초기 관심", [theme for theme in THEMES if "초기" in theme.cycle or "바닥" in theme.cycle]),
            ("지켜보는 중", [theme for theme in THEMES if "관찰" in theme.cycle and "초기" not in theme.cycle and "바닥" not in theme.cycle]),
            ("강하게 진행 중", [theme for theme in THEMES if "진행" in theme.cycle and "과열" not in theme.cycle]),
            ("조심 구간", [theme for theme in THEMES if "과열" in theme.cycle or "끝물" in theme.cycle]),
        ]
        lane_gap = 10
        lane_width = max(1, (width - lane_gap * (len(lanes) + 1)) // len(lanes))
        card_height = 58

        for index, (title, themes) in enumerate(lanes):
            x0 = lane_gap + index * (lane_width + lane_gap)
            self.canvas.create_rectangle(x0, 14, x0 + lane_width, height - 14, fill="#ffffff", outline=self.colors["line"])
            self.canvas.create_text(x0 + 12, 34, text=title, fill=self.colors["blue"], anchor="w", font=(self.ui_font_family, 11, "bold"))
            self.canvas.create_text(x0 + 10, 56, text=f"{len(themes)}개 테마", fill=self.colors["muted"], anchor="w", font=(self.ui_font_family, 9))
            for row, theme in enumerate(sorted(themes, key=lambda item: item.score, reverse=True)[:7]):
                y = 82 + row * (card_height + 8)
                if y + card_height > height - 20:
                    break
                color = self.colors["green"] if theme.entry_score >= 75 else self.colors["yellow"] if theme.entry_score >= 60 else self.colors["red"]
                self.canvas.create_rectangle(x0 + 8, y, x0 + lane_width - 8, y + card_height, fill="#fbfdff", outline=color, width=2)
                self.canvas.create_text(x0 + 16, y + 18, text=theme.name, fill=self.colors["text"], anchor="w", font=(self.ui_font_family, 9, "bold"), width=lane_width - 32)
                self.canvas.create_text(x0 + 16, y + 40, text=f"세기 {theme.score} | 진입매력 {theme.entry_score}", fill=self.colors["muted"], anchor="w", font=(self.ui_font_family, 8), width=lane_width - 32)

    def _render_recommendations(self) -> None:
        self.recommend_tab.columnconfigure(0, weight=1)
        self.recommend_tab.rowconfigure(0, weight=1)
        frame = self._panel(self.recommend_tab, 0, 0, "다음에 들어갈 만한 테마 추천")
        self.recommend_text = tk.Text(frame, bg=self.colors["panel"], fg=self.colors["text"], relief="flat", font=(self.ui_font_family, 10), wrap="word", spacing1=3, spacing3=5)
        self.recommend_text.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.recommend_text.configure(state="disabled")

    def _render_cycle_history(self) -> None:
        self.cycle_tab.columnconfigure(0, weight=1)
        self.cycle_tab.rowconfigure(0, weight=1)
        frame = self._panel(self.cycle_tab, 0, 0, "월별 반복 테마 캘린더")
        header = tk.Frame(frame, bg=self.colors["panel"])
        header.pack(fill="x", padx=14, pady=(0, 8))
        self.cycle_status_var = tk.StringVar(value="내장 분석값 표시 중 · 실제 기간 수익률로 갱신 가능")
        tk.Label(header, textvariable=self.cycle_status_var, bg=self.colors["panel"], fg=self.colors["muted"], font=(self.ui_font_family, 10)).pack(side="left")
        ttk.Button(header, text="실제 기간 수익률 갱신", command=self.refresh_seasonal_stats_async).pack(side="right", padx=(8, 0))
        ttk.Button(header, text="분석 저장", command=self.save_cycle_history_analysis).pack(side="right")

        self.seasonal_card_frame = tk.Frame(frame, bg=self.colors["panel"])
        self.seasonal_card_frame.pack(fill="x", padx=14, pady=(0, 12))

        table_wrap = tk.Frame(frame, bg=self.colors["panel"])
        table_wrap.pack(fill="both", expand=True, padx=14, pady=(0, 10))
        self.seasonal_tree = ttk.Treeview(
            table_wrap,
            columns=("status", "theme", "period", "months", "score", "hit", "reason"),
            show="headings",
            height=10,
        )
        for column, label, width in [
            ("status", "상태", 100),
            ("theme", "반복 테마", 160),
            ("period", "기준 기간", 135),
            ("months", "주로 도는 달", 110),
            ("score", "평균수익", 86),
            ("hit", "평균빈도", 80),
            ("reason", "반복 이유", 360),
        ]:
            self.seasonal_tree.heading(column, text=label)
            self.seasonal_tree.column(column, width=width, anchor="center" if column in ("status", "months", "score", "hit") else "w")
        seasonal_scroll = ttk.Scrollbar(table_wrap, orient="vertical", command=self.seasonal_tree.yview)
        self.seasonal_tree.configure(yscrollcommand=seasonal_scroll.set)
        self.seasonal_tree.pack(side="left", fill="both", expand=True)
        seasonal_scroll.pack(side="right", fill="y")
        self.seasonal_tree.bind("<<TreeviewSelect>>", self._on_seasonal_theme_selected)

        detail_wrap = tk.Frame(frame, bg=self.colors["panel"])
        detail_wrap.pack(fill="x", padx=14, pady=(0, 14))
        self.cycle_text = tk.Text(detail_wrap, height=9, bg=self.colors["panel"], fg=self.colors["text"], relief="flat", font=(self.ui_font_family, 10), wrap="word", spacing1=2, spacing3=4)
        cycle_scroll = ttk.Scrollbar(detail_wrap, orient="vertical", command=self.cycle_text.yview)
        self.cycle_text.configure(yscrollcommand=cycle_scroll.set)
        self.cycle_text.pack(side="left", fill="x", expand=True)
        cycle_scroll.pack(side="right", fill="y")
        self._refresh_cycle_history_text()

    def _cycle_history_lines(self) -> list[str]:
        lines = ["월별 반복 테마 분석", f"분석 시각: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", ""]
        for item in self._sorted_seasonal_cycles():
            stat = self.seasonal_stats.get(item["name"], {})
            avg = stat.get("avg_return", "분석 전")
            hit = stat.get("hit_rate", "분석 전")
            avg_text = f"{avg:.2f}%" if isinstance(avg, (int, float)) else str(avg)
            hit_text = f"{hit:.0f}%" if isinstance(hit, (int, float)) else str(hit)
            lines.append(f"- {item['name']} | {self._seasonal_status(item)} | {item.get('period_label', '최근 10년 중 해당 월')} | {self._month_text(item['months'])} | 평균수익 {avg_text} | 평균빈도 {hit_text}")
            lines.append(f"  이유: {item['why']}")
            lines.append(f"  아직 안 온 구간 판단: {item['not_yet']}")
        lines.extend(["", "참고: 실제 기간 수익률 갱신을 누르면 일반 계절 테마는 최근 10년 중 해당 월, 최근 성장 테마는 시작 시점 이후 전체 월 데이터를 계산합니다."])
        return lines

    def _refresh_cycle_history_text(self) -> None:
        if not hasattr(self, "cycle_text"):
            return
        self._refresh_seasonal_cards()
        self._refresh_seasonal_tree()
        self.cycle_text.configure(state="normal")
        self.cycle_text.delete("1.0", "end")
        first = self._sorted_seasonal_cycles()[0]
        self.cycle_text.insert("end", "\n".join(self._seasonal_detail_lines(first)))
        self.cycle_text.configure(state="disabled")

    def save_cycle_history_analysis(self) -> None:
        os.makedirs("reports", exist_ok=True)
        path = os.path.join("reports", "monthly_theme_cycle_analysis.txt")
        with open(path, "a", encoding="utf-8") as file:
            file.write(f"\n\n=== {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ===\n")
            file.write("\n".join(self._cycle_history_lines()))
        self.cycle_status_var.set(f"저장 완료: {path}")

    def _month_text(self, months: list[int]) -> str:
        names = ["", "1월", "2월", "3월", "4월", "5월", "6월", "7월", "8월", "9월", "10월", "11월", "12월"]
        return ", ".join(names[month] for month in months)

    def _month_distance(self, target_month: int) -> int:
        current = datetime.now().month
        return (target_month - current) % 12

    def _seasonal_status(self, item: dict) -> str:
        current = datetime.now().month
        months = item["months"]
        if current in months:
            return "지금 체크"
        distances = [self._month_distance(month) for month in months]
        nearest = min(distances)
        if 0 < nearest <= 3:
            return "아직 안 옴"
        if nearest <= 5:
            return "준비 구간"
        return "대기"

    def _seasonal_priority(self, item: dict) -> tuple[int, int]:
        status_rank = {"지금 체크": 0, "아직 안 옴": 1, "준비 구간": 2, "대기": 3}
        nearest = min(self._month_distance(month) for month in item["months"])
        return status_rank.get(self._seasonal_status(item), 9), nearest

    def _sorted_seasonal_cycles(self) -> list[dict]:
        return sorted(SEASONAL_THEME_CYCLES, key=self._seasonal_priority)

    def _refresh_seasonal_cards(self) -> None:
        if not hasattr(self, "seasonal_card_frame"):
            return
        for child in self.seasonal_card_frame.winfo_children():
            child.destroy()
        candidates = self._sorted_seasonal_cycles()[:4]
        for index, item in enumerate(candidates):
            stat = self.seasonal_stats.get(item["name"], {})
            avg = stat.get("avg_return")
            hit = stat.get("hit_rate")
            avg_text = f"{avg:.2f}%" if isinstance(avg, (int, float)) else str(avg or "분석 전")
            hit_text = f"{hit:.0f}%" if isinstance(hit, (int, float)) else str(hit or "분석 전")
            card = tk.Frame(self.seasonal_card_frame, bg=self.colors["soft"], highlightbackground=self.colors["line"], highlightthickness=1)
            card.grid(row=0, column=index, sticky="ew", padx=6, pady=4)
            self.seasonal_card_frame.columnconfigure(index, weight=1)
            tk.Label(card, text=self._seasonal_status(item), bg=self.colors["soft"], fg=self.colors["blue"], font=(self.ui_font_family, 9, "bold")).pack(anchor="w", padx=12, pady=(10, 0))
            tk.Label(card, text=item["name"], bg=self.colors["soft"], fg=self.colors["text"], font=(self.display_font_family, 11, "bold"), wraplength=190, justify="left").pack(anchor="w", padx=12, pady=(2, 4))
            tk.Label(card, text=self._month_text(item["months"]), bg=self.colors["soft"], fg=self.colors["muted"], font=(self.ui_font_family, 9)).pack(anchor="w", padx=12, pady=(0, 3))
            tk.Label(card, text=f"평균 {avg_text} · 빈도 {hit_text}", bg=self.colors["soft"], fg=self.colors["text"], font=(self.ui_font_family, 10, "bold")).pack(anchor="w", padx=12, pady=(0, 10))

    def _refresh_seasonal_tree(self) -> None:
        if not hasattr(self, "seasonal_tree"):
            return
        for row in self.seasonal_tree.get_children():
            self.seasonal_tree.delete(row)
        for item in self._sorted_seasonal_cycles():
            stat = self.seasonal_stats.get(item["name"], {})
            avg = stat.get("avg_return")
            hit = stat.get("hit_rate")
            avg_text = f"{avg:.2f}%" if isinstance(avg, (int, float)) else str(avg or "분석 전")
            hit_text = f"{hit:.0f}%" if isinstance(hit, (int, float)) else str(hit or "분석 전")
            self.seasonal_tree.insert(
                "",
                "end",
                iid=item["name"],
                values=(
                    self._seasonal_status(item),
                    item["name"],
                    item.get("period_label", "최근 10년 해당 월"),
                    self._month_text(item["months"]),
                    avg_text,
                    hit_text,
                    item["examples"],
                ),
            )

    def _on_seasonal_theme_selected(self, _event: tk.Event) -> None:
        selected = self.seasonal_tree.selection()
        if not selected:
            return
        item = next((cycle for cycle in SEASONAL_THEME_CYCLES if cycle["name"] == selected[0]), None)
        if item:
            self._show_seasonal_detail(item)

    def _show_seasonal_detail(self, item: dict) -> None:
        self.cycle_text.configure(state="normal")
        self.cycle_text.delete("1.0", "end")
        self.cycle_text.insert("end", "\n".join(self._seasonal_detail_lines(item)))
        self.cycle_text.configure(state="disabled")

    def _seasonal_detail_lines(self, item: dict) -> list[str]:
        stat = self.seasonal_stats.get(item["name"], {})
        avg = stat.get("avg_return")
        hit = stat.get("hit_rate")
        samples = stat.get("samples", 0)
        sources = stat.get("sources", "분석 전")
        period_label = item.get("period_label", "최근 10년 중 해당 월")
        avg_text = f"{avg:.2f}%" if isinstance(avg, (int, float)) else "아직 실제 10년 월봉 분석 전"
        hit_text = f"{hit:.0f}%" if isinstance(hit, (int, float)) else "아직 분석 전"
        if avg == "데이터 없음":
            avg_text = "데이터 없음"
        if hit == "데이터 없음":
            hit_text = "데이터 없음"
        return [
            f"{item['name']}",
            f"상태: {self._seasonal_status(item)}",
            f"주로 도는 달: {self._month_text(item['months'])}",
            f"관련 예시: {item['examples']}",
            "",
            f"왜 반복되나: {item['why']}",
            f"아직 안 온 구간 판단: {item['not_yet']}",
            "",
            f"분석 기준 기간: {period_label}",
            f"대표 종목 평균수익: {avg_text}",
            f"평균빈도: {hit_text}",
            f"표본 수: {samples}",
            f"데이터 출처 상태: {sources}",
            "",
            "사용법: 상태가 '아직 안 옴' 또는 '준비 구간'이고, 뉴스/시세/거래대금이 붙기 시작하면 먼저 관찰합니다. 이미 뉴스가 크게 퍼진 뒤에는 추격 위험을 높게 봅니다.",
        ]

    def _render_paper_trading(self) -> None:
        self.paper_tab.columnconfigure(0, weight=1)
        self.paper_tab.rowconfigure(0, weight=1)
        outer_canvas = tk.Canvas(self.paper_tab, bg=self.colors["bg"], highlightthickness=0)
        outer_scroll = ttk.Scrollbar(self.paper_tab, orient="vertical", command=outer_canvas.yview)
        outer_canvas.configure(yscrollcommand=outer_scroll.set)
        outer_canvas.grid(row=0, column=0, sticky="nsew")
        outer_scroll.grid(row=0, column=1, sticky="ns")
        paper_body = tk.Frame(outer_canvas, bg=self.colors["bg"])
        paper_window = outer_canvas.create_window((0, 0), window=paper_body, anchor="nw")
        paper_body.bind("<Configure>", lambda _event: outer_canvas.configure(scrollregion=outer_canvas.bbox("all")))
        outer_canvas.bind("<Configure>", lambda event: outer_canvas.itemconfigure(paper_window, width=event.width))
        paper_body.columnconfigure(0, weight=1)
        paper_body.columnconfigure(1, weight=1)
        paper_body.rowconfigure(1, weight=1)

        summary = tk.Frame(paper_body, bg=self.colors["bg"])
        summary.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        for i in range(5):
            summary.columnconfigure(i, weight=1)

        self.paper_labels = {}
        for i, (key, label_text) in enumerate(
            [
                ("initial", "초기자금"),
                ("cash", "현금"),
                ("position_value", "평가금액"),
                ("total_value", "총자산"),
                ("return_pct", "손익률"),
            ]
        ):
            frame = tk.Frame(summary, bg=self.colors["panel"], highlightbackground=self.colors["line"], highlightthickness=1)
            frame.grid(row=0, column=i, sticky="ew", padx=8, pady=8)
            tk.Label(frame, text=label_text, bg=self.colors["panel"], fg=self.colors["muted"], font=(self.ui_font_family, 10)).pack(anchor="w", padx=12, pady=(10, 0))
            label = tk.Label(frame, text="--", bg=self.colors["panel"], fg=self.colors["text"], font=(self.display_font_family, 15, "bold"))
            label.pack(anchor="w", padx=12, pady=(3, 10))
            self.paper_labels[key] = label

        self.entry_status_var = tk.StringVar(value=self.entry_status)
        tk.Label(
            paper_body,
            textvariable=self.entry_status_var,
            bg=self.colors["bg"],
            fg=self.colors["yellow"],
            font=(self.ui_font_family, 11, "bold"),
        ).grid(row=3, column=0, columnspan=2, sticky="ew", padx=10, pady=(0, 6))

        news_panel = self._panel(paper_body, 1, 0, "실시간 뉴스 / 호재 / 실적 발표")
        news_panel.grid(columnspan=2, sticky="nsew", padx=8, pady=8)
        news_header = tk.Frame(news_panel, bg=self.colors["panel"])
        news_header.pack(fill="x", padx=14, pady=(0, 8))
        self.news_status_var = tk.StringVar(value=self.news_status)
        tk.Label(news_header, textvariable=self.news_status_var, bg=self.colors["panel"], fg=self.colors["muted"], font=(self.ui_font_family, 10)).pack(side="left")
        self.quote_status_var = tk.StringVar(value=self.quote_status)
        tk.Label(news_header, textvariable=self.quote_status_var, bg=self.colors["panel"], fg=self.colors["cyan"], font=(self.ui_font_family, 10)).pack(side="left", padx=(18, 0))
        ttk.Button(news_header, text="시세 새로고침", command=self.refresh_quotes_async).pack(side="right")
        ttk.Button(news_header, text="뉴스 새로고침", command=self.refresh_news_async).pack(side="right")
        self.news_text = tk.Text(news_panel, height=16, bg=self.colors["panel"], fg=self.colors["text"], relief="flat", font=(self.ui_font_family, 10), wrap="word", spacing1=2, spacing3=5)
        self.news_text.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.news_text.configure(state="disabled")

        holding_panel = self._panel(paper_body, 2, 0, "보유중인 종목 / 직접 매수 매도")
        holding_panel.grid(columnspan=2, sticky="ew", padx=8, pady=8)

        control = tk.Frame(holding_panel, bg=self.colors["panel"])
        control.pack(fill="x", padx=14, pady=(0, 10))
        self.selected_stock_var = tk.StringVar(value=STOCKS[0].name)
        self.qty_var = tk.IntVar(value=1)
        tk.Label(control, text="종목", bg=self.colors["panel"], fg=self.colors["muted"], font=(self.ui_font_family, 10, "bold")).pack(side="left", padx=(0, 6))
        self.stock_selector = ttk.Combobox(control, textvariable=self.selected_stock_var, values=[stock.name for stock in STOCKS], width=30, state="readonly")
        self.stock_selector.pack(side="left", padx=(0, 8))
        tk.Label(control, text="수량", bg=self.colors["panel"], fg=self.colors["muted"], font=(self.ui_font_family, 10, "bold")).pack(side="left", padx=(0, 6))
        ttk.Spinbox(control, from_=1, to=1000, textvariable=self.qty_var, width=8).pack(side="left", padx=(0, 8))
        ttk.Button(control, text="매수", command=self.manual_buy_selected).pack(side="left", padx=(0, 8))
        ttk.Button(control, text="매도", command=self.manual_sell_selected).pack(side="left", padx=(0, 8))
        self.manual_status_var = tk.StringVar(value="Yahoo Finance 조회 시세를 우선 반영합니다. 실패 시 마지막 시세를 유지합니다.")
        tk.Label(control, textvariable=self.manual_status_var, bg=self.colors["panel"], fg=self.colors["muted"], font=(self.ui_font_family, 10)).pack(side="left")

        self.holding_tree = ttk.Treeview(
            holding_panel,
            columns=("name", "market", "session", "price", "qty", "avg", "pnl_rate", "pnl", "signal"),
            show="headings",
            height=7,
        )
        for column, label, width in [
            ("name", "종목", 130),
            ("market", "시장", 65),
            ("session", "세션", 120),
            ("price", "현재가", 90),
            ("qty", "수량", 55),
            ("avg", "평균가", 90),
            ("pnl_rate", "손실률", 75),
            ("pnl", "손익", 90),
            ("signal", "신호", 160),
        ]:
            self.holding_tree.heading(column, text=label)
            self.holding_tree.column(column, width=width, anchor="center" if column not in ("name", "signal") else "w")
        self.holding_tree.tag_configure("profit", foreground="#ef4444")
        self.holding_tree.tag_configure("loss", foreground="#60a5fa")
        self.holding_tree.tag_configure("flat", foreground=self.colors["text"])
        self.holding_tree.pack(fill="x", padx=14, pady=(0, 14))

        record_panel = self._panel(paper_body, 4, 0, "매매거래기록 / 매수 신호 조건")
        record_panel.grid(columnspan=2, sticky="ew", padx=8, pady=8)
        record_wrap = tk.Frame(record_panel, bg=self.colors["panel"])
        record_wrap.pack(fill="x", padx=14, pady=(0, 14))
        self.trade_record_text = tk.Text(record_wrap, height=10, bg=self.colors["panel"], fg=self.colors["text"], relief="flat", font=(self.ui_font_family, 10), wrap="word", spacing1=2, spacing3=4)
        record_scroll = ttk.Scrollbar(record_wrap, orient="vertical", command=self.trade_record_text.yview)
        self.trade_record_text.configure(yscrollcommand=record_scroll.set)
        self.trade_record_text.pack(side="left", fill="x", expand=True)
        record_scroll.pack(side="right", fill="y")
        self.trade_record_text.configure(state="disabled")
        self._refresh_paper_trading_ui()

    def _render_factors(self) -> None:
        self.factor_by_name = {factor.name: factor for factor in FACTORS}
        self.factor_tab.columnconfigure(0, weight=1)
        self.factor_tab.columnconfigure(1, weight=1)
        self.factor_tab.rowconfigure(0, weight=1)
        frame = self._panel(self.factor_tab, 0, 0, "요인별 점수와 역할")
        self.factor_tree = ttk.Treeview(frame, columns=("name", "weight", "score", "note"), show="headings", height=16)
        self.factor_tree.heading("name", text="요인")
        self.factor_tree.heading("weight", text="가중치")
        self.factor_tree.heading("score", text="점수")
        self.factor_tree.heading("note", text="해석")
        self.factor_tree.column("name", width=130)
        self.factor_tree.column("weight", width=80, anchor="center")
        self.factor_tree.column("score", width=80, anchor="center")
        self.factor_tree.column("note", width=620)
        self.factor_tree.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        for factor in FACTORS:
            self.factor_tree.insert("", "end", iid=factor.name, values=(factor.name, f"{factor.weight:.2f}", factor.score, factor.note))
        self.factor_tree.bind("<<TreeviewSelect>>", self._on_factor_selected)

        detail_frame = self._panel(self.factor_tab, 0, 1, "선택 요인 상세 반영")
        self.factor_detail_text = tk.Text(detail_frame, bg=self.colors["panel"], fg=self.colors["text"], relief="flat", font=(self.ui_font_family, 10), wrap="word", spacing1=2, spacing3=4)
        self.factor_detail_text.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.factor_detail_text.configure(state="disabled")
        self._show_factor_detail(FACTORS[0].name)

    def _render_risk(self) -> None:
        self.risk_tab.columnconfigure(0, weight=1)
        frame = self._panel(self.risk_tab, 0, 0, "신뢰도 체크")
        self.risk_text = tk.Text(frame, bg=self.colors["panel"], fg=self.colors["text"], relief="flat", font=(self.ui_font_family, 10), wrap="word", spacing1=3, spacing3=5)
        self.risk_text.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.risk_text.configure(state="disabled")

    def _render_help(self) -> None:
        self.help_tab.columnconfigure(0, weight=1)
        self.help_tab.rowconfigure(0, weight=1)
        frame = self._panel(self.help_tab, 0, 0, "처음 쓰는 사람을 위한 용어 설명")
        text = tk.Text(frame, bg=self.colors["panel"], fg=self.colors["text"], relief="flat", font=(self.ui_font_family, 10), wrap="word", spacing1=3, spacing3=5)
        text.pack(fill="both", expand=True, padx=18, pady=(0, 18))
        lines = [
            "테마: 비슷한 이유로 같이 움직이는 주식 묶음입니다. 예: AI 반도체, 전력 인프라.",
            "",
            "세기: 지금 시장에서 그 테마가 얼마나 강하게 움직이는지 보는 점수입니다.",
            "",
            "진입매력: 지금 새로 들어가도 괜찮은지 보는 점수입니다. 세기가 높아도 이미 너무 오른 테마는 진입매력이 낮을 수 있습니다.",
            "",
            "현재 단계: 테마가 어디쯤 와 있는지입니다. 초기 관심, 지켜보는 중, 강하게 진행 중, 조심 구간으로 나눕니다.",
            "",
            "관심 종목 점수: 테마, 뉴스, 시세 흐름, 기본 요인을 합쳐서 종목을 비교하기 쉽게 만든 점수입니다.",
            "",
            "모의투자: 실제 돈이 아니라 가상의 100만원으로 매수/매도 연습을 하는 기능입니다.",
            "",
            "검증 위험: 점수가 높아 보여도 과거 데이터에만 맞춘 착시일 수 있는지 보는 위험도입니다.",
            "",
            "손절: 손실이 커지기 전에 정해둔 기준에서 파는 것입니다.",
            "",
            "중요: 이 프로그램은 투자 판단을 돕는 도구입니다. 수익을 보장하지 않으며, 실거래 전에는 반드시 별도 확인이 필요합니다.",
        ]
        text.insert("end", "\n".join(lines))
        text.configure(state="disabled")

    def _on_factor_selected(self, _event: tk.Event) -> None:
        selected = self.factor_tree.selection()
        if selected:
            self._show_factor_detail(selected[0])

    def _show_factor_detail(self, factor_name: str) -> None:
        if not hasattr(self, "factor_detail_text"):
            return
        factor = self.factor_by_name.get(factor_name)
        if not factor:
            return
        details = FACTOR_DETAILS.get(factor.name, [])
        weighted_contribution = factor.score * factor.weight
        total_factor_weight = sum(item.weight for item in FACTORS)
        normalized_weight = factor.weight / total_factor_weight * 100

        lines = [
            f"요인: {factor.name}",
            f"기본 점수: {factor.score}/100",
            f"가중치: {factor.weight:.2f} ({normalized_weight:.1f}% of factor basket)",
            f"최종 시그널 기여도: {factor.score} x {factor.weight:.2f} = {weighted_contribution:.2f}점",
            "",
            "하위 항목",
        ]
        for name, score, reason in details:
            sub_contribution = score * factor.weight / max(1, len(details))
            lines.append(f"- {name}: {score}/100 | 기여 {sub_contribution:.2f}점")
            lines.append(f"  반영 방식: {reason}")
        lines.extend(
            [
                "",
                "전체 점수 반영식",
                "- 시장 온도 = 모든 요인 점수 x 요인 가중치의 합",
                "- 최종 점수 = 시장 온도 62% + 테마 확산 28% - 과최적화 위험 22%",
                "- 종목 자동매수는 별도 조건을 추가로 확인합니다: 실제 시세, 종목점수, 테마 진입점수, 과열 여부, 뉴스 악재, 보유 여부.",
                "",
                "주의",
                "- 현재 일부 하위 점수는 API 연결 전 프록시입니다.",
                "- RSI, MACD, PER, PBR, 기관/외국인 수급 API가 붙으면 이 상세 항목이 실제 계산값으로 교체됩니다.",
            ]
        )

        self.factor_detail_text.configure(state="normal")
        self.factor_detail_text.delete("1.0", "end")
        self.factor_detail_text.insert("end", "\n".join(lines))
        self.factor_detail_text.configure(state="disabled")

    def _ranked_themes(self) -> list[Theme]:
        return sorted(THEMES, key=lambda theme: (theme.score, theme.entry_score), reverse=True)

    def _plain_cycle_name(self, cycle: str) -> str:
        if "과열" in cycle or "끝물" in cycle:
            return "조심 구간"
        if "진행" in cycle:
            return "강하게 진행 중"
        if "초기" in cycle or "바닥" in cycle:
            return "초기 관심"
        if "관찰" in cycle:
            return "지켜보는 중"
        return cycle

    def _all_active_stocks(self) -> list[StockCandidate]:
        combined: dict[str, StockCandidate] = {stock.name: stock for stock in STOCKS}
        combined.update({stock.name: stock for stock in self.scanned_stocks})
        for name in self.positions:
            stock = self.stock_registry.get(name)
            if stock:
                combined[name] = stock
        return list(combined.values())

    def _quote_watchlist(self) -> list[StockCandidate]:
        watchlist: dict[str, StockCandidate] = {stock.name: stock for stock in STOCKS}
        for stock in self.scanned_stocks[:16]:
            watchlist[stock.name] = stock
        for name in self.positions:
            stock = self.stock_registry.get(name)
            if stock:
                watchlist[name] = stock
        return list(watchlist.values())

    def _classify_stock_theme(self, symbol: str, company_name: str) -> str:
        text = f"{symbol} {company_name}".lower()
        best_theme = "시장 전수선별"
        best_matches = 0
        for theme_name, keywords in THEME_KEYWORDS.items():
            matches = sum(1 for keyword in keywords if keyword in text)
            if matches > best_matches:
                best_matches = matches
                best_theme = theme_name
        return best_theme

    def refresh_market_scan_async(self) -> None:
        if self.market_scan_running:
            return
        self.market_scan_running = True
        self.market_scan_status = "국내·미국 종목 목록과 가격 흐름을 확인 중..."
        if hasattr(self, "market_scan_status_var"):
            self.market_scan_status_var.set(self.market_scan_status)
            self.market_scan_button.configure(text="스캔 중...", state="disabled")
        thread = threading.Thread(target=self._market_scan_worker, daemon=True)
        thread.start()

    def _continuous_market_scan_loop(self) -> None:
        self.refresh_market_scan_async()
        self.after(65000, self._continuous_market_scan_loop)

    def _market_scan_worker(self) -> None:
        try:
            universe = self.market_universe or self._load_market_universe()
            if not universe:
                raise RuntimeError("종목 목록을 불러오지 못했습니다")
            total = len(universe)
            start = self.market_scan_offset % total
            indices = [(start + offset) % total for offset in range(min(MARKET_SCAN_BATCH_SIZE, total))]
            batch = [universe[index] for index in indices]
            next_offset = (start + len(batch)) % total
            wrapped = next_offset <= start and len(batch) < total
            scan_round = self.market_scan_round + (1 if wrapped else 0)
            results: list[tuple[StockCandidate, dict[str, float | str]]] = []
            with ThreadPoolExecutor(max_workers=8) as executor:
                futures = [executor.submit(self._scan_market_symbol, item) for item in batch]
                for future in as_completed(futures):
                    try:
                        result = future.result()
                    except Exception:
                        result = None
                    if result:
                        results.append(result)
            self.after(0, lambda: self._apply_market_scan(universe, results, next_offset, scan_round, start, len(batch), None))
        except Exception as exc:
            self.after(0, lambda: self._apply_market_scan([], [], self.market_scan_offset, self.market_scan_round, 0, 0, str(exc)))

    def _load_market_universe(self) -> list[dict[str, str]]:
        fallback = [{"symbol": symbol, "name": name, "market": market} for symbol, name, market in FALLBACK_MARKET_UNIVERSE]
        official: list[dict[str, str]] = []
        for url in US_SYMBOL_DIRECTORY_URLS:
            try:
                official.extend(self._load_us_symbol_directory(url))
            except Exception:
                continue
        for _market_name, suffix, url in KRX_COMPANY_URLS:
            try:
                official.extend(self._load_krx_company_directory(url, suffix))
            except Exception:
                continue
        random.Random(datetime.now().strftime("%Y%m%d")).shuffle(official)
        deduped: dict[str, dict[str, str]] = {}
        for item in [*fallback, *official]:
            deduped.setdefault(item["symbol"], item)
        return list(deduped.values())

    def _load_us_symbol_directory(self, url: str) -> list[dict[str, str]]:
        request = urllib.request.Request(url, headers={"User-Agent": "IwontYR-Stock-Intelligence/0.2"})
        with urllib.request.urlopen(request, timeout=12) as response:
            text = response.read().decode("utf-8", errors="replace")
        lines = [line for line in text.splitlines() if line and not line.startswith("File Creation Time")]
        if len(lines) < 2:
            return []
        headers = lines[0].split("|")
        results = []
        blocked_words = ("warrant", "right", "unit", "preferred", "depositary", "etf", "fund")
        for line in lines[1:]:
            row = dict(zip(headers, line.split("|")))
            symbol = (row.get("Symbol") or row.get("ACT Symbol") or row.get("NASDAQ Symbol") or "").strip()
            name = (row.get("Security Name") or "").strip()
            if not symbol or not name or row.get("Test Issue") == "Y" or row.get("ETF") == "Y":
                continue
            if row.get("Financial Status") not in (None, "", "N"):
                continue
            if any(word in name.lower() for word in blocked_words):
                continue
            if len(symbol) > 8 or not all(character.isalnum() or character in ".-" for character in symbol):
                continue
            results.append({"symbol": symbol.replace(".", "-"), "name": name.split(" - ")[0][:48], "market": "US"})
        return results

    def _load_krx_company_directory(self, url: str, suffix: str) -> list[dict[str, str]]:
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 IwontYR/0.2"})
        with urllib.request.urlopen(request, timeout=15) as response:
            raw = response.read()
        text = ""
        for encoding in ("euc-kr", "cp949", "utf-8"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        parser = KRXCompanyTableParser()
        parser.feed(text)
        results = []
        for row in parser.rows:
            code = next((cell for cell in row if len(cell) == 6 and cell.isdigit()), "")
            if not code:
                continue
            name = next((cell for cell in row if cell and cell != code and not cell.isdigit()), "")
            if not name or name in ("회사명", "종목코드"):
                continue
            results.append({"symbol": f"{code}.{suffix}", "name": name[:40], "market": "KRX"})
        return results

    def _scan_market_symbol(self, item: dict[str, str]) -> tuple[StockCandidate, dict[str, float | str]] | None:
        snapshot = self._fetch_yahoo_scan_snapshot(item["symbol"])
        if not snapshot:
            return None
        current = float(snapshot["price"])
        average_volume = float(snapshot["average_volume"])
        if item["market"] == "US":
            if current < 2 or current * average_volume < 5_000_000:
                return None
            krw_price = current * self.fx_rate
            session = "데이/프리/정규/애프터"
            currency = "USD-KRW"
        else:
            if current < 1000 or current * average_volume < 1_000_000_000:
                return None
            krw_price = current
            session = "정규장"
            currency = "KRW"
        theme_name = self._classify_stock_theme(item["symbol"], item["name"])
        rsi = float(snapshot["rsi"])
        return20 = float(snapshot["return20"])
        return60 = float(snapshot["return60"])
        volume_ratio = float(snapshot["volume_ratio"])
        drawdown = float(snapshot["drawdown"])
        momentum = max(-15, min(18, return20 * 0.7)) + max(-8, min(12, return60 * 0.22))
        rsi_score = 9 if 50 <= rsi <= 68 else 4 if 43 <= rsi < 75 else -8
        volume_score = max(-5, min(10, (volume_ratio - 1) * 10))
        position_score = 5 if -14 <= drawdown <= -2 else -4 if drawdown > -1 or drawdown < -25 else 0
        base_score = int(max(35, min(96, round(54 + momentum + rsi_score + volume_score + position_score))))
        display_name = f"{item['symbol']} · {item['name'][:24]}" if item["market"] == "US" else f"{item['name']} ({item['symbol'][:6]})"
        note = f"RSI {rsi:.0f} · 20일 {return20:+.1f}% · 거래량 {volume_ratio:.1f}배"
        candidate = StockCandidate(
            display_name,
            theme_name,
            base_score,
            note,
            int(round(krw_price)),
            0.07 if item["market"] == "KRX" else 0.08,
            item["market"],
            session,
            currency,
            item["symbol"],
        )
        return candidate, {
            "rsi": rsi,
            "return20": return20,
            "return60": return60,
            "volume_ratio": volume_ratio,
            "drawdown": drawdown,
            "note": note,
        }

    def _fetch_yahoo_scan_snapshot(self, symbol: str) -> dict[str, float] | None:
        encoded = urllib.parse.quote(symbol, safe="")
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded}?range=6mo&interval=1d"
        request = urllib.request.Request(url, headers={"User-Agent": "IwontYR-Stock-Intelligence/0.2"})
        with urllib.request.urlopen(request, timeout=10) as response:
            data = json.loads(response.read().decode("utf-8"))
        result = data.get("chart", {}).get("result") or []
        if not result:
            return None
        quote = result[0].get("indicators", {}).get("quote", [{}])[0]
        rows = [
            (float(close), float(volume or 0))
            for close, volume in zip(quote.get("close", []), quote.get("volume", []))
            if close is not None
        ]
        if len(rows) < 35:
            return None
        closes = [row[0] for row in rows]
        volumes = [row[1] for row in rows]
        current = closes[-1]
        return20 = (current / closes[-21] - 1) * 100
        return60 = (current / closes[-61] - 1) * 100 if len(closes) >= 61 else (current / closes[0] - 1) * 100
        changes = [closes[index] - closes[index - 1] for index in range(len(closes) - 14, len(closes))]
        gains = sum(max(change, 0) for change in changes) / 14
        losses = sum(max(-change, 0) for change in changes) / 14
        rsi = 100 if losses == 0 else 100 - 100 / (1 + gains / losses)
        recent_volume = sum(volumes[-5:]) / 5
        baseline_values = volumes[-25:-5]
        baseline_volume = sum(baseline_values) / max(1, len(baseline_values))
        volume_ratio = recent_volume / baseline_volume if baseline_volume > 0 else 0
        high60 = max(closes[-60:])
        return {
            "price": current,
            "average_volume": baseline_volume,
            "return20": return20,
            "return60": return60,
            "rsi": rsi,
            "volume_ratio": volume_ratio,
            "drawdown": (current / high60 - 1) * 100,
        }

    def _apply_market_scan(
        self,
        universe: list[dict[str, str]],
        results: list[tuple[StockCandidate, dict[str, float | str]]],
        next_offset: int,
        scan_round: int,
        start: int,
        batch_size: int,
        error: str | None,
    ) -> None:
        self.market_scan_running = False
        if hasattr(self, "market_scan_button"):
            self.market_scan_button.configure(text="다음 종목 묶음 스캔", state="normal")
        if error:
            self.market_scan_status = f"시장 스캔 실패: {error[:65]}"
            if hasattr(self, "market_scan_status_var"):
                self.market_scan_status_var.set(self.market_scan_status)
            return
        self.market_universe = universe
        self.market_scan_offset = next_offset
        self.market_scan_round = scan_round
        self.market_scan_checked = min(len(universe), self.market_scan_checked + batch_size)
        if scan_round > 0:
            self.market_scan_checked = len(universe)
        for stock, metrics in results:
            self.scan_best_by_symbol[stock.symbol] = stock
            self.scan_metrics[stock.name] = metrics
            self.stock_registry[stock.name] = stock
            self.price_state[stock.name] = float(stock.price)
            self.last_quote_state[stock.name] = datetime.now().strftime("%H:%M:%S")
        self.scanned_stocks = sorted(self.scan_best_by_symbol.values(), key=lambda stock: stock.score, reverse=True)[:MARKET_SCAN_KEEP]
        us_count = sum(1 for item in universe if item["market"] == "US")
        kr_count = len(universe) - us_count
        progress = self.market_scan_checked / max(1, len(universe)) * 100
        round_text = f" · 전수 {scan_round}회 완료" if scan_round else ""
        self.market_scan_status = (
            f"전체 {len(universe):,}개(미국 {us_count:,}·국내 {kr_count:,}) | "
            f"누적 {self.market_scan_checked:,}개 {progress:.1f}%{round_text} | 상위 후보 {len(self.scanned_stocks)}개"
        )
        if hasattr(self, "market_scan_status_var"):
            self.market_scan_status_var.set(self.market_scan_status)
        if hasattr(self, "analysis_status_var") and not getattr(self, "analysis_running", False):
            self.analysis_status_var.set(f"시장 스캔 반영 {datetime.now().strftime('%H:%M:%S')}")
            self.analysis_progress.configure(value=4)
            self.after(1800, lambda: self.analysis_progress.configure(value=0))
        self._update_stock_selector()
        self._refresh_stock_tree()
        self._refresh_trade_record_ui()
        self.run_analysis()

    def _update_stock_selector(self) -> None:
        if not hasattr(self, "stock_selector"):
            return
        values = [stock.name for stock in sorted(self._all_active_stocks(), key=self._stock_score, reverse=True)]
        self.stock_selector.configure(values=values)
        if self.selected_stock_var.get() not in values and values:
            self.selected_stock_var.set(values[0])

    def _recommended_themes(self) -> list[Theme]:
        crowded_words = ("과열", "끝물", "혼잡")
        return sorted(
            [
                theme
                for theme in THEMES
                if theme.entry_score >= 67 and not any(word in theme.cycle for word in crowded_words)
            ],
            key=lambda theme: (theme.entry_score, theme.score),
            reverse=True,
        )

    def _theme_by_name(self, name: str) -> Theme:
        return next((theme for theme in THEMES if theme.name == name), next(theme for theme in THEMES if theme.name == "시장 전수선별"))

    def _stock_score(self, stock: StockCandidate) -> int:
        theme = self._theme_by_name(stock.theme)
        price = self.price_state.get(stock.name, float(stock.price))
        drift = (price / stock.price - 1) * 100
        momentum_bonus = max(-6, min(6, round(drift * 0.8)))
        cycle_bonus = 4 if "초기" in theme.cycle else 2 if "진행" in theme.cycle else -3
        overheat_penalty = 8 if "과열" in theme.cycle or "끝물" in theme.cycle else 0
        news_bonus = self._news_catalyst_score(stock)
        return max(0, min(100, round(stock.score * 0.56 + theme.entry_score * 0.29 + cycle_bonus + momentum_bonus + news_bonus - overheat_penalty)))

    def _stock_verdict(self, stock: StockCandidate, theme: Theme, score: int) -> str:
        if score >= 78 and theme.entry_score >= 72 and "과열" not in theme.cycle:
            return "모의매수 후보"
        if stock.name in self.positions and score < 64:
            return "약화, 축소 후보"
        if "과열" in theme.cycle:
            return "추격 금지"
        if score >= 68:
            return "관찰 유지"
        return "보류"

    def _has_live_quote(self, stock: StockCandidate) -> bool:
        state = self.last_quote_state.get(stock.name, "대기")
        return state not in ("대기", "시세 실패")

    def _buy_signal_passed(self, stock: StockCandidate) -> tuple[bool, str]:
        theme = self._theme_by_name(stock.theme)
        score = self._stock_score(stock)
        has_quote = self._has_live_quote(stock)
        news_score = self._news_catalyst_score(stock)
        scan = self.scan_metrics.get(stock.name)
        rsi_ok = not scan or 42 <= float(scan.get("rsi", 50)) <= 74
        liquidity_ok = not scan or float(scan.get("volume_ratio", 1)) >= 0.55
        conditions = [
            ("실제 시세 수신", has_quote),
            ("종목 종합점수 82 이상", score >= 82),
            ("테마 진입점수 75 이상", theme.entry_score >= 75),
            ("RSI 과열 아님", rsi_ok),
            ("거래량 유동성 통과", liquidity_ok),
            ("과열/끝물 아님", "과열" not in theme.cycle and "끝물" not in theme.cycle),
            ("뉴스 점수 과도한 악재 아님", news_score >= -2),
            ("보유 중 아님", stock.name not in self.positions),
        ]
        passed = all(ok for _name, ok in conditions)
        detail = " | ".join(f"{name}:{'통과' if ok else '대기'}" for name, ok in conditions)
        scan_text = f", {scan.get('note')}" if scan else ""
        return passed, f"{stock.name} 점수 {score}, 뉴스 {news_score:+d}{scan_text} | {detail}"

    def _news_catalyst_score(self, stock: StockCandidate) -> int:
        if not self.news_items:
            return 0
        stock_words = [stock.name.lower(), stock.theme.lower()]
        theme_words = [word.lower() for word in stock.theme.replace("/", " ").replace("-", " ").split()]
        score = 0
        for item in self.news_items[:40]:
            text = f"{item.get('title', '')} {item.get('summary', '')}".lower()
            related = any(word and word in text for word in stock_words + theme_words)
            if not related:
                continue
            score += int(item.get("impact", 0))
        return max(-6, min(8, score))

    def refresh_news_async(self) -> None:
        if self.news_fetching:
            return
        self.news_fetching = True
        self.news_status = "뉴스 수집 중..."
        self._refresh_news_ui()
        thread = threading.Thread(target=self._fetch_news_worker, daemon=True)
        thread.start()

    def _continuous_news_loop(self) -> None:
        self.refresh_news_async()
        self.after(60000, self._continuous_news_loop)

    def refresh_quotes_async(self) -> None:
        if self.quote_fetching:
            return
        self.quote_fetching = True
        self.quote_status = "시세 수집 중..."
        self._refresh_quote_status_ui()
        thread = threading.Thread(target=self._fetch_quotes_worker, daemon=True)
        thread.start()

    def _continuous_quote_loop(self) -> None:
        self.refresh_quotes_async()
        self.after(30000, self._continuous_quote_loop)

    def _fetch_quotes_worker(self) -> None:
        try:
            fx = self._fetch_yahoo_price("USDKRW=X") or self.fx_rate
            quote_prices: dict[str, float] = {}
            quote_states: dict[str, str] = {}
            watchlist = self._quote_watchlist()
            for stock in watchlist:
                price = self._fetch_yahoo_price(stock.symbol)
                if price is None:
                    quote_states[stock.name] = "시세 실패"
                    continue
                krw_price = price * fx if stock.market == "US" else price
                quote_prices[stock.name] = krw_price
                quote_states[stock.name] = datetime.now().strftime("%H:%M:%S")
            self.after(0, lambda: self._apply_quote_prices(quote_prices, quote_states, fx, len(watchlist), None))
        except Exception as exc:
            self.after(0, lambda: self._apply_quote_prices({}, {}, self.fx_rate, 0, str(exc)))

    def _fetch_yahoo_price(self, symbol: str) -> float | None:
        encoded = urllib.parse.quote(symbol, safe="")
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded}?range=1d&interval=1m&includePrePost=true"
        request = urllib.request.Request(url, headers={"User-Agent": "IwontYR-Stock-Intelligence/0.1"})
        with urllib.request.urlopen(request, timeout=8) as response:
            payload = response.read().decode("utf-8")
        data = __import__("json").loads(payload)
        result = data.get("chart", {}).get("result") or []
        if not result:
            return None
        meta = result[0].get("meta", {})
        price = meta.get("regularMarketPrice")
        if price is None:
            quote = result[0].get("indicators", {}).get("quote", [{}])[0]
            closes = [value for value in quote.get("close", []) if value is not None]
            price = closes[-1] if closes else None
        return float(price) if price is not None else None

    def _apply_quote_prices(self, prices: dict[str, float], states: dict[str, str], fx: float, requested: int, error: str | None) -> None:
        self.quote_fetching = False
        if error:
            self.quote_status = f"시세 실패: {error[:60]}"
        else:
            self.fx_rate = fx
            for name, price in prices.items():
                self.price_state[name] = price
            self.last_quote_state.update(states)
            self.quote_status = f"시세 반영 {len(prices)}/{requested} | USDKRW {self.fx_rate:,.2f}"
        self.run_analysis()
        self._refresh_quote_status_ui()

    def _refresh_quote_status_ui(self) -> None:
        if hasattr(self, "quote_status_var"):
            self.quote_status_var.set(self.quote_status)

    def refresh_seasonal_stats_async(self) -> None:
        if self.seasonal_fetching:
            return
        self.seasonal_fetching = True
        self.cycle_status_var.set("실제 월봉 데이터를 분석 중...")
        thread = threading.Thread(target=self._fetch_seasonal_stats_worker, daemon=True)
        thread.start()

    def _fetch_seasonal_stats_worker(self) -> None:
        try:
            stats: dict[str, dict[str, float | int | str]] = {}
            failed_symbols = 0
            for item in SEASONAL_THEME_CYCLES:
                monthly_returns: list[float] = []
                source_notes: list[str] = []
                recent_start = item.get("recent_start")
                for symbol in item["symbols"][:4]:
                    try:
                        returns = self._fetch_yahoo_monthly_returns(symbol, item["months"], recent_start)
                    except Exception:
                        returns = []
                    if returns:
                        monthly_returns.extend(returns)
                        source_notes.append(f"{symbol}:{len(returns)}개월")
                    else:
                        failed_symbols += 1
                        source_notes.append(f"{symbol}:데이터 없음")
                if monthly_returns:
                    avg_return = sum(monthly_returns) / len(monthly_returns) * 100
                    hit_rate = sum(1 for value in monthly_returns if value > 0) / len(monthly_returns) * 100
                    stats[item["name"]] = {
                        "avg_return": avg_return,
                        "hit_rate": hit_rate,
                        "samples": len(monthly_returns),
                        "sources": f"{item.get('period_label', '최근 10년 해당 월')} · {', '.join(source_notes)}",
                    }
                else:
                    stats[item["name"]] = {
                        "avg_return": "데이터 없음",
                        "hit_rate": "데이터 없음",
                        "samples": 0,
                        "sources": f"{item.get('period_label', '최근 10년 해당 월')} · {', '.join(source_notes)}",
                    }
            self.after(0, lambda: self._apply_seasonal_stats(stats, None, failed_symbols))
        except Exception as exc:
            self.after(0, lambda: self._apply_seasonal_stats({}, str(exc), 0))

    def _fetch_yahoo_monthly_returns(self, symbol: str, active_months: list[int], recent_start: str | None = None) -> list[float]:
        encoded = urllib.parse.quote(symbol, safe="")
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded}?range=10y&interval=1mo"
        request = urllib.request.Request(url, headers={"User-Agent": "IwontYR-Stock-Intelligence/0.1"})
        with urllib.request.urlopen(request, timeout=10) as response:
            payload = response.read().decode("utf-8")
        data = __import__("json").loads(payload)
        if data.get("chart", {}).get("error"):
            return []
        result = data.get("chart", {}).get("result") or []
        if not result:
            return []
        timestamps = result[0].get("timestamp") or []
        quote = result[0].get("indicators", {}).get("quote", [{}])[0]
        closes = quote.get("close", [])
        rows: list[tuple[datetime, float]] = []
        for stamp, close in zip(timestamps, closes):
            if close is None:
                continue
            rows.append((datetime.fromtimestamp(stamp), float(close)))
        start_date = datetime.fromisoformat(recent_start) if recent_start else None
        returns: list[float] = []
        for index in range(1, len(rows)):
            date, close = rows[index]
            _prev_date, prev_close = rows[index - 1]
            if prev_close <= 0:
                continue
            if start_date:
                if date < start_date:
                    continue
            elif date.month not in active_months:
                continue
            returns.append(close / prev_close - 1)
        return returns

    def _apply_seasonal_stats(self, stats: dict[str, dict[str, float | int | str]], error: str | None, failed_symbols: int = 0) -> None:
        self.seasonal_fetching = False
        if error:
            self.cycle_status_var.set(f"기간 수익률 갱신 실패: {error[:70]}")
            if stats:
                self.seasonal_stats = stats
                self._refresh_cycle_history_text()
            return
        self.seasonal_stats = stats
        self.cycle_status_var.set(f"기간 수익률 갱신 완료: {len(stats)}개 테마, 데이터 없음 {failed_symbols}건")
        self._refresh_cycle_history_text()
        self.save_cycle_history_analysis()

    def _fetch_news_worker(self) -> None:
        try:
            items = self._fetch_news_items()
            self.after(0, lambda: self._apply_news_items(items, None))
        except Exception as exc:
            self.after(0, lambda: self._apply_news_items([], str(exc)))

    def _fetch_news_items(self) -> list[dict[str, str | int]]:
        collected: list[dict[str, str | int]] = []
        seen_titles: set[str] = set()
        headers = {"User-Agent": "IwontYR-Stock-Intelligence/0.1"}
        for query in NEWS_QUERIES:
            encoded = urllib.parse.quote(query)
            url = f"https://news.google.com/rss/search?q={encoded}%20when:1d&hl=ko&gl=KR&ceid=KR:ko"
            request = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(request, timeout=8) as response:
                data = response.read()
            root = ET.fromstring(data)
            for item in root.findall(".//item")[:8]:
                title = self._clean_text(item.findtext("title", ""))
                if not title or title in seen_titles:
                    continue
                seen_titles.add(title)
                link = item.findtext("link", "")
                source_node = item.find("source")
                source = source_node.text if source_node is not None and source_node.text else "Google News"
                published = self._format_pubdate(item.findtext("pubDate", ""))
                impact = self._news_impact(title)
                collected.append(
                    {
                        "title": title,
                        "source": source,
                        "published": published,
                        "link": link,
                        "impact": impact,
                        "summary": query,
                    }
                )
        return sorted(collected, key=lambda item: int(item.get("impact", 0)), reverse=True)[:30]

    def _apply_news_items(self, items: list[dict[str, str | int]], error: str | None) -> None:
        self.news_fetching = False
        if error:
            self.news_status = f"뉴스 수집 실패: {error[:80]}"
            self._log_trade("뉴스 수집 실패: 네트워크/API 연결 상태 확인 필요")
        else:
            self.news_items = items
            positive_count = sum(1 for item in items if int(item.get("impact", 0)) > 0)
            negative_count = sum(1 for item in items if int(item.get("impact", 0)) < 0)
            self.news_status = f"최근 24시간 뉴스 {len(items)}건 | 호재 {positive_count} | 악재 {negative_count}"
            self._log_trade(f"뉴스 반영: {len(items)}건 수집, 호재 {positive_count}건")
        self.run_analysis()
        self._refresh_news_ui()

    def _clean_text(self, text: str) -> str:
        return " ".join(text.replace("&quot;", '"').replace("&amp;", "&").split())

    def _format_pubdate(self, value: str) -> str:
        try:
            parsed = parsedate_to_datetime(value)
            return parsed.strftime("%m-%d %H:%M")
        except Exception:
            return datetime.now().strftime("%m-%d %H:%M")

    def _news_impact(self, title: str) -> int:
        lowered = title.lower()
        score = 0
        for word in POSITIVE_NEWS_WORDS:
            if word.lower() in lowered:
                score += 2
        for word in NEGATIVE_NEWS_WORDS:
            if word.lower() in lowered:
                score -= 3
        return max(-6, min(8, score))

    def _refresh_news_ui(self) -> None:
        if not hasattr(self, "news_text"):
            return
        self.news_status_var.set(self.news_status)
        lines = []
        if not self.news_items:
            lines.append("아직 수집된 뉴스가 없습니다. 모의거래 시작 또는 뉴스 새로고침을 누르면 최근 24시간 뉴스가 반영됩니다.")
            lines.append("실거래 API 연결 전에는 Google News RSS 기반으로 호재/악재 키워드만 약하게 반영합니다.")
        else:
            for item in self.news_items[:15]:
                impact = int(item.get("impact", 0))
                label = "호재" if impact > 0 else "악재" if impact < 0 else "중립"
                lines.append(f"[{label} {impact:+d}] {item.get('published', '')} | {item.get('source', '')}")
                lines.append(f"{item.get('title', '')}")
                lines.append(f"{item.get('link', '')}")
                lines.append("")
        self.news_text.configure(state="normal")
        self.news_text.delete("1.0", "end")
        self.news_text.insert("end", "\n".join(lines))
        self.news_text.configure(state="disabled")

    def toggle_paper_trading(self) -> None:
        self.paper_trading_running = not self.paper_trading_running
        self.trade_button.configure(text="모의거래 중지" if self.paper_trading_running else "모의거래 시작")
        if self.paper_trading_running:
            self.notebook.select(self.paper_tab)
            self.entry_status = "진입 분석중... 실제 시세와 매수 조건을 확인하는 중입니다."
            self._refresh_entry_status()
            self._log_trade("모의거래 시작: 실제 조회 시세 기반으로 진입 조건 분석")
            self.refresh_quotes_async()
            self.refresh_news_async()
            self.refresh_market_scan_async()
            self._paper_tick()
        else:
            self.entry_status = "모의거래 중지"
            self._refresh_entry_status()
            self._log_trade("모의거래 중지")
            self._refresh_paper_trading_ui()

    def reset_paper_trading(self) -> None:
        self.paper_trading_running = False
        self.trade_button.configure(text="모의거래 시작")
        self.cash = INITIAL_CAPITAL
        self.positions.clear()
        self.price_state = {stock.name: float(stock.price) for stock in self._all_active_stocks()}
        self.trade_log = ["초기화 완료: 초기자금 1,000,000원"]
        self.tick_count = 0
        self.news_refresh_countdown = 0
        self.entry_status = "대기 중"
        self._refresh_entry_status()
        self.run_analysis()
        self._refresh_paper_trading_ui()

    def _paper_tick(self) -> None:
        if not self.paper_trading_running:
            return
        self.tick_count += 1
        self.news_refresh_countdown -= 1
        if self.news_refresh_countdown <= 0:
            self.news_refresh_countdown = 12
            self.refresh_news_async()
        self._simulate_market_prices()
        self._execute_paper_strategy()
        self.run_analysis()
        self._refresh_paper_trading_ui()
        self.after(5000, self._paper_tick)

    def _simulate_market_prices(self) -> None:
        if not self.use_mock_price_movement:
            return
        for stock in self._all_active_stocks():
            theme = self._theme_by_name(stock.theme)
            cycle_bias = 0.00025 if "초기" in theme.cycle else 0.00015 if "진행" in theme.cycle else -0.0001
            if "과열" in theme.cycle:
                cycle_bias -= 0.00025
            score_bias = (self._stock_score(stock) - 70) / 100000
            random_noise = random.uniform(-0.0015, 0.0015)
            self.price_state[stock.name] = max(1000, self.price_state[stock.name] * (1 + cycle_bias + score_bias + random_noise))

    def _execute_paper_strategy(self) -> None:
        portfolio_value = self._portfolio_value()
        max_position_value = portfolio_value * 0.28
        ranked_stocks = sorted(self._all_active_stocks(), key=self._stock_score, reverse=True)
        best_waiting_reason = "조건 평가 전"

        for stock in ranked_stocks:
            price = self.price_state[stock.name]
            score = self._stock_score(stock)
            theme = self._theme_by_name(stock.theme)
            position = self.positions.get(stock.name)

            if position:
                if not self._has_live_quote(stock):
                    continue
                avg_price = position["avg_price"]
                drawdown = price / avg_price - 1
                if drawdown <= -stock.stop_loss_pct:
                    self._sell_all(stock, "손절 기준 도달")
                    continue
                if score < 63 or "과열" in theme.cycle:
                    self._sell_all(stock, "신호 약화/과열 경계")
                    continue
                if drawdown >= 0.12 and position["qty"] > 0:
                    self._sell_half(stock, "일부 이익실현")
                continue

            passed, reason = self._buy_signal_passed(stock)
            if best_waiting_reason == "조건 평가 전":
                best_waiting_reason = reason
            if passed and self.cash > price:
                budget = min(self.cash * 0.45, max_position_value)
                qty = math.floor(budget / price)
                if qty >= 1:
                    self._buy(stock, qty, f"매수 신호 통과 | {reason}")
                    self.entry_status = f"진입 완료: {stock.name}"
                    self._refresh_entry_status()
                    return
        self.entry_status = f"진입 분석중... {best_waiting_reason}"
        self._refresh_entry_status()

    def _stock_by_name(self, name: str) -> StockCandidate | None:
        return self.stock_registry.get(name) or next((stock for stock in self._all_active_stocks() if stock.name == name), None)

    def manual_buy_selected(self) -> None:
        stock = self._stock_by_name(self.selected_stock_var.get())
        if not stock:
            return
        if not self._has_live_quote(stock):
            self.manual_status_var.set(f"{stock.name} 실제 시세 수신 전이라 매수 보류")
            return
        qty = max(1, int(self.qty_var.get()))
        before_cash = self.cash
        self._buy(stock, qty, "사용자 직접 매수")
        if self.cash < before_cash:
            self.manual_status_var.set(f"{stock.name} {qty}주 매수 체결")
        else:
            self.manual_status_var.set("현금 부족 또는 수량 오류로 매수 실패")
        self._refresh_paper_trading_ui()

    def manual_sell_selected(self) -> None:
        stock = self._stock_by_name(self.selected_stock_var.get())
        if not stock:
            return
        qty = max(1, int(self.qty_var.get()))
        sold = self._sell_qty(stock, qty, "사용자 직접 매도")
        self.manual_status_var.set(f"{stock.name} {sold}주 매도 체결" if sold else "보유 수량이 없어 매도 실패")
        self._refresh_paper_trading_ui()

    def _buy(self, stock: StockCandidate, qty: int, reason: str) -> None:
        price = self.price_state[stock.name]
        cost = price * qty
        if cost > self.cash:
            return
        self.cash -= cost
        position = self.positions.get(stock.name)
        if position:
            old_qty = position["qty"]
            new_qty = old_qty + qty
            position["avg_price"] = (position["avg_price"] * old_qty + cost) / new_qty
            position["qty"] = new_qty
        else:
            self.positions[stock.name] = {"qty": qty, "avg_price": price, "market": stock.market}
        self._log_trade(f"매수 | {stock.name} {qty}주 @ {price:,.0f}원 | {reason}")

    def _sell_all(self, stock: StockCandidate, reason: str) -> None:
        position = self.positions.get(stock.name)
        if not position:
            return
        price = self.price_state[stock.name]
        qty = int(position["qty"])
        pnl = (price - position["avg_price"]) * qty
        self.cash += price * qty
        del self.positions[stock.name]
        self._log_trade(f"매도 | {stock.name} {qty}주 @ {price:,.0f}원 | 손익 {pnl:,.0f}원 | {reason}")
        self._save_sell_analysis(stock, qty, position["avg_price"], price, pnl, reason)

    def _sell_half(self, stock: StockCandidate, reason: str) -> None:
        position = self.positions.get(stock.name)
        if not position:
            return
        qty = max(1, int(position["qty"] // 2))
        price = self.price_state[stock.name]
        pnl = (price - position["avg_price"]) * qty
        self.cash += price * qty
        position["qty"] -= qty
        if position["qty"] <= 0:
            del self.positions[stock.name]
        self._log_trade(f"부분매도 | {stock.name} {qty}주 @ {price:,.0f}원 | 손익 {pnl:,.0f}원 | {reason}")
        self._save_sell_analysis(stock, qty, position["avg_price"], price, pnl, reason)

    def _sell_qty(self, stock: StockCandidate, requested_qty: int, reason: str) -> int:
        position = self.positions.get(stock.name)
        if not position:
            return 0
        qty = min(requested_qty, int(position["qty"]))
        price = self.price_state[stock.name]
        avg_price = position["avg_price"]
        pnl = (price - avg_price) * qty
        self.cash += price * qty
        position["qty"] -= qty
        if position["qty"] <= 0:
            del self.positions[stock.name]
        self._log_trade(f"매도 | {stock.name} {qty}주 @ {price:,.0f}원 | 손익 {pnl:,.0f}원 | {reason}")
        self._save_sell_analysis(stock, qty, avg_price, price, pnl, reason)
        return qty

    def _save_sell_analysis(self, stock: StockCandidate, qty: int, buy_price: float, sell_price: float, pnl: float, reason: str) -> None:
        os.makedirs("reports", exist_ok=True)
        now = datetime.now()
        loss_rate = (sell_price / buy_price - 1) * 100
        loss_amount = min(0, pnl)
        analysis = self._sell_reason_analysis(stock, loss_rate, reason)
        path = os.path.join("reports", f"paper_trade_loss_{now.strftime('%Y%m%d')}.txt")
        line = (
            f"날짜={now.strftime('%Y-%m-%d %H:%M:%S')}\t"
            f"시장={stock.market}\t세션={stock.session}\t종목={stock.name}\t수량={qty}\t"
            f"매수가격={buy_price:,.2f}\t매도가격={sell_price:,.2f}\t"
            f"손실률={loss_rate:.2f}%\t손실금액={loss_amount:,.0f}\t"
            f"손실이유={reason}\t분석={analysis}\n"
        )
        with open(path, "a", encoding="utf-8") as file:
            file.write(line)

    def _sell_reason_analysis(self, stock: StockCandidate, loss_rate: float, reason: str) -> str:
        theme = self._theme_by_name(stock.theme)
        if loss_rate < 0:
            return f"{theme.cycle} 구간에서 진입했지만 가격/뉴스/점수 흐름이 약화되어 방어 매도. 다음에는 분할진입과 손절 기준 확인 필요."
        return f"손실은 아니지만 {reason} 때문에 포지션을 줄임. 과열 추격을 피하고 다음 사이클 후보를 재평가."

    def _portfolio_value(self) -> float:
        return self.cash + sum(self.price_state[name] * position["qty"] for name, position in self.positions.items())

    def _position_value(self) -> float:
        return sum(self.price_state[name] * position["qty"] for name, position in self.positions.items())

    def _loss_analysis(self) -> list[str]:
        lines = ["손실분석"]
        if not self.positions:
            lines.append("- 현재 보유 포지션이 없어 미실현 손실은 없습니다.")
        for stock in self._all_active_stocks():
            position = self.positions.get(stock.name)
            if not position:
                continue
            price = self.price_state[stock.name]
            avg_price = position["avg_price"]
            drawdown_pct = (price / avg_price - 1) * 100
            stop_pct = -stock.stop_loss_pct * 100
            status = "정상" if drawdown_pct > stop_pct else "손절 필요"
            lines.append(f"- {stock.name}: 평균 {avg_price:,.0f}원, 현재 {price:,.0f}원, 수익률 {drawdown_pct:.2f}%, 기준 {stop_pct:.1f}% | {status}")
        total_return = (self._portfolio_value() / INITIAL_CAPITAL - 1) * 100
        if total_return < 0:
            lines.append(f"- 총자산 기준 손실률 {total_return:.2f}%. 신규 매수보다 손실 원인 확인을 우선합니다.")
        else:
            lines.append(f"- 총자산 기준 수익률 {total_return:.2f}%. 과열 테마 추격은 계속 제한합니다.")
        return lines

    def _log_trade(self, message: str) -> None:
        self.trade_log.insert(0, f"T{self.tick_count:03d} | {message}")
        self.trade_log = self.trade_log[:80]
        self._refresh_trade_record_ui()

    def _refresh_entry_status(self) -> None:
        if hasattr(self, "entry_status_var"):
            self.entry_status_var.set(self.entry_status)

    def _refresh_trade_record_ui(self) -> None:
        if not hasattr(self, "trade_record_text"):
            return
        signal_lines = ["매수 신호 조건"]
        for stock in sorted(self._all_active_stocks(), key=self._stock_score, reverse=True)[:8]:
            _passed, reason = self._buy_signal_passed(stock)
            signal_lines.append(f"- {reason}")
        lines = ["매매거래기록", *self.trade_log[:18], "", *signal_lines]
        self.trade_record_text.configure(state="normal")
        self.trade_record_text.delete("1.0", "end")
        self.trade_record_text.insert("end", "\n".join(lines))
        self.trade_record_text.configure(state="disabled")

    def _refresh_paper_trading_ui(self) -> None:
        if not hasattr(self, "paper_labels"):
            return
        position_value = self._position_value()
        total_value = self.cash + position_value
        return_pct = (total_value / INITIAL_CAPITAL - 1) * 100
        self.paper_labels["initial"].configure(text=f"{INITIAL_CAPITAL:,.0f}원")
        self.paper_labels["cash"].configure(text=f"{self.cash:,.0f}원")
        self.paper_labels["position_value"].configure(text=f"{position_value:,.0f}원")
        self.paper_labels["total_value"].configure(text=f"{total_value:,.0f}원")
        self.paper_labels["return_pct"].configure(text=f"{return_pct:.2f}%")

        if not hasattr(self, "holding_tree"):
            return
        for item in self.holding_tree.get_children():
            self.holding_tree.delete(item)
        for stock in self._all_active_stocks():
            position = self.positions.get(stock.name)
            if not position:
                continue
            qty = int(position["qty"])
            avg_price = position["avg_price"]
            current_price = self.price_state[stock.name]
            pnl = (current_price - avg_price) * qty
            pnl_rate = (current_price / avg_price - 1) * 100
            theme = self._theme_by_name(stock.theme)
            signal = self._stock_verdict(stock, theme, self._stock_score(stock))
            tag = "profit" if pnl > 0 else "loss" if pnl < 0 else "flat"
            self.holding_tree.insert(
                "",
                "end",
                values=(
                    stock.name,
                    stock.market,
                    f"{stock.session} | {self.last_quote_state.get(stock.name, '-')}",
                    f"{current_price:,.0f}",
                    qty,
                    f"{avg_price:,.0f}",
                    f"{pnl_rate:.2f}%",
                    f"{pnl:,.0f}",
                    signal,
                ),
                tags=(tag,),
            )
        self._refresh_trade_record_ui()

    def _update_recommendations(self, final_score: int, overfit_risk: int) -> None:
        recommendations = self._recommended_themes()
        lines = [
            "추천 기준",
            "- 하루 급등률이 아니라 테마 강도, 사이클 위치, 진입 점수, 과최적화 위험을 같이 봅니다.",
            "- 진행 사이클은 좋지만 추격 위험이 있고, 초기-관찰 사이클은 확인이 부족할 수 있습니다.",
            "- 다음 진입 후보는 강도보다 진입 점수를 더 크게 봅니다.",
            "",
            "다음 진입 후보 순위",
        ]

        for rank, theme in enumerate(recommendations[:4], start=1):
            if theme.entry_score >= 80:
                opinion = "좋아 보입니다. 다만 대장주 거래대금과 눌림 확인 후 분할 접근이 더 적합합니다."
            elif theme.entry_score >= 72:
                opinion = "괜찮은 후보입니다. 추세 확인 전에는 관심권으로 두는 쪽이 낫습니다."
            else:
                opinion = "후보는 맞지만 아직 확신 단계는 아닙니다."
            lines.extend(
                [
                    f"{rank}. {theme.name}",
                    f"   사이클: {theme.cycle} | 테마 강도: {theme.score} | 진입 점수: {theme.entry_score}",
                    f"   근거: {theme.note}",
                    f"   분석: {theme.analysis}",
                    f"   판단: {opinion}",
                    "",
                ]
            )

        lines.extend(
            [
                "현재 결론",
                f"- 전체 시스템 점수는 {final_score}이고 과최적화 위험은 {overfit_risk}%입니다.",
                "- 지금 구조에서는 전력 인프라/전력기기가 가장 좋은 다음 순환 후보입니다.",
                "- 로봇/피지컬 AI는 다음 후보지만 기대가 앞서기 쉬워 대장주와 실적 연결을 확인해야 합니다.",
                "- AI 반도체/HBM은 여전히 가장 강하지만 신규 진입 관점에서는 추격 위험이 큽니다.",
            ]
        )

        self.recommend_text.configure(state="normal")
        self.recommend_text.delete("1.0", "end")
        self.recommend_text.insert("end", "\n".join(lines))
        self.recommend_text.configure(state="disabled")

    def start_analysis(self) -> None:
        if getattr(self, "analysis_running", False):
            return
        self.analysis_running = True
        self.summary_var.set("분석 실행중... 시세, 뉴스, 테마, 종목 점수를 다시 계산하고 있습니다.")
        self.analysis_status_var.set("분석중 1/4 시세")
        self.analysis_progress.configure(value=1)
        self.analyze_button.configure(text="분석중", state="disabled")
        self.refresh_quotes_async()
        self.refresh_news_async()
        self.refresh_market_scan_async()
        self.after(450, lambda: self._set_analysis_step("분석중 2/4 뉴스", 2))
        self.after(900, lambda: self._set_analysis_step("분석중 3/4 테마", 3))
        self.after(1350, lambda: self._set_analysis_step("분석중 4/4 신호", 4))
        self.after(1750, self._finish_analysis)

    def _finish_analysis(self) -> None:
        self.analysis_running = False
        self.run_analysis()
        self.analysis_progress.configure(value=3 if self.market_scan_running else 4)
        if self.market_scan_running:
            self.analysis_status_var.set("기본 완료 · 시장 스캔중")
        else:
            self.analysis_status_var.set(f"완료 {datetime.now().strftime('%H:%M:%S')}")
        self.analyze_button.configure(text="종합 분석 실행", state="normal")
        if not self.market_scan_running:
            self.after(1800, lambda: self.analysis_progress.configure(value=0))

    def _set_analysis_step(self, text: str, step: int) -> None:
        if getattr(self, "analysis_running", False):
            self.analysis_status_var.set(text)
            self.analysis_progress.configure(value=step)

    def run_analysis(self) -> None:
        jittered_factors = [
            Factor(f.name, f.weight, max(0, min(100, f.score + random.randint(-3, 3))), f.note)
            for f in FACTORS
        ]
        signal_score = sum(f.weight * f.score for f in jittered_factors)
        theme_score = sum(theme.score for theme in THEMES) / len(THEMES)
        failed_checks = [name for name, passed, _note in RISK_CHECKS if not passed]
        overfit_risk = round(len(failed_checks) / len(RISK_CHECKS) * 100)
        final_score = round(signal_score * 0.62 + theme_score * 0.28 - overfit_risk * 0.22)
        target_feasibility = self._target_feasibility(final_score, overfit_risk)

        if final_score >= 75 and overfit_risk <= 25:
            verdict = "공격적 관찰 가능"
        elif final_score >= 62:
            verdict = "관찰 유지"
        else:
            verdict = "매매 보류"

        self.metric_labels["market_mood"].configure(text=str(round(signal_score)))
        self.metric_labels["theme_spread"].configure(text=str(round(theme_score)))
        self.metric_labels["validation_risk"].configure(text=f"{overfit_risk}%")
        self.metric_labels["goal_feasibility"].configure(text=f"{target_feasibility}%")

        if not getattr(self, "analysis_running", False):
            self.summary_var.set(
                f"종합 점수 {final_score} | 현재 판단: {verdict} | 모의투자는 초기자금 100만원 기준입니다."
            )
        self._refresh_stock_tree()
        self._refresh_cycle_history_text()
        self._update_recommendations(final_score, overfit_risk)
        self._update_risk_text(final_score, verdict, failed_checks, target_feasibility)
        self._refresh_paper_trading_ui()

    def _target_feasibility(self, score: int, overfit_risk: int) -> int:
        raw = score * 0.65 - overfit_risk * 0.45
        return max(0, min(100, round(raw)))

    def _update_risk_text(self, final_score: int, verdict: str, failed_checks: list[str], target_feasibility: int) -> None:
        lines = [
            f"최종 점수: {final_score}",
            f"현재 판정: {verdict}",
            f"연 200% 목표 현실성: {target_feasibility}%",
            "",
            "중요 원칙",
            "- 높은 수익률 목표는 가능성 검토 대상이지 보장값이 아닙니다.",
            "- 논문, 인문학, 심리학, 뉴스는 가설을 넓히는 도구이고 매수 버튼 자체가 아닙니다.",
            "- 실거래 전에는 반드시 종목별 손실 한도, 포지션 크기, 킬스위치를 넣어야 합니다.",
            "",
            "검증 체크",
        ]
        for name, passed, note in RISK_CHECKS:
            status = "통과" if passed else "보강 필요"
            lines.append(f"- {name}: {status} | {note}")
        lines.extend(["", f"보강 필요 항목: {', '.join(failed_checks)}"])

        self.risk_text.configure(state="normal")
        self.risk_text.delete("1.0", "end")
        self.risk_text.insert("end", "\n".join(lines))
        self.risk_text.configure(state="disabled")


if __name__ == "__main__":
    enable_high_dpi_rendering()
    app = StockIntelligenceApp()
    app.run_analysis()
    app.mainloop()
