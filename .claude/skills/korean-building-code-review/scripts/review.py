#!/usr/bin/env python3
"""한국 건축법규 기획검토 계산기 (표준 라이브러리만 사용).

  review.py init project.json          입력 양식 생성
  review.py check project.json --out D 검토 -> report.md, result.json, design_constraints.json
종료코드: 0 부적합 없음 / 1 부적합 있음 / 2 입력 오류
"""
import argparse, json, math, sys
from datetime import date
from fractions import Fraction as Fr
from pathlib import Path

RULES = json.loads((Path(__file__).parent / "rules.json").read_text(encoding="utf-8"))
OK, NG, CK, NA = "적합", "부적합", "확인필요", "해당없음"
HOUSING = ("다가구주택", "공동주택", "오피스텔")
NO_PARKING = ("동물 및 식물 관련 시설",)
SPECIAL = ("단독주택",) + HOUSING + NO_PARKING
NATURE = ("보전관리지역", "생산관리지역", "계획관리지역", "농림지역", "자연환경보전지역")

TEMPLATE = {
    "project": "예시 (모든 값은 실제 자료로 교체)",
    "permit_date": None,
    "site": {
        "zone": "제2종일반주거지역",
        "boundary": [[0, 0], [15, 0], [15, 20], [0, 20]],
        "north_deg": 0,
        "edges": [{"road_width": 6}, {}, {}, {}],
        "district_unit_plan": None,
        "edge_setback": 0.5
    },
    "ordinance": {"source": None, "bcr": None, "far": None, "landscape_pct": None, "open_space_pct": None,
                  "sunlight": None, "parking_m2_per_car": None},
    "building": {
        "floors": [
            {"level": 1, "use": "제1종 근린생활시설", "area": 120, "parking_area": 0, "height": 4.0},
            {"level": 2, "use": "업무시설", "area": 120, "height": 3.5},
            {"level": 3, "use": "업무시설", "area": 100, "height": 3.5}
        ],
        "footprint": 120, "parking_cars": 2, "landscape_area": 30, "stairs": 1,
        "north_parts": [{"height": 7.5, "distance": 1.5}, {"height": 11.0, "distance": 5.0}]
    },
    "envelope": {"floor_heights": [4.0, 3.5, 3.5, 3.5], "min_floor_area": 50}
}


class InputError(Exception):
    pass


def num(v, name, lo=0, strict=False):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < lo or (strict and v == lo):
        raise InputError(f"{name}: {lo}{'보다 큰' if strict else ' 이상의'} 숫자여야 합니다 (입력값 {v!r})")
    return v


# ---------- 기하 ----------
def area(p):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1])) / 2


def clip(poly, pt, n, d):
    """바깥법선 n, 점 pt를 지나는 변에서 안쪽으로 d 이상 떨어진 부분만 남긴다."""
    out = []
    f = lambda q: (pt[0] - q[0]) * n[0] + (pt[1] - q[1]) * n[1] - d
    for a, b in zip(poly, poly[1:] + poly[:1]):
        fa, fb = f(a), f(b)
        if fa >= -1e-9:
            out.append(a)
        if (fa > 1e-9 and fb < -1e-9) or (fa < -1e-9 and fb > 1e-9):
            t = fa / (fa - fb)
            out.append([a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])])
    return out


def normals(p):
    r = []
    for a, b in zip(p, p[1:] + p[:1]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy)
        if L < 1e-6:
            raise InputError("site.boundary: 길이가 0인 변이 있습니다")
        r.append((dy / L, -dx / L))
    return r


def is_convex(p):
    n = len(p)
    s = [(p[(i+1) % n][0]-p[i][0])*(p[(i+2) % n][1]-p[(i+1) % n][1])
         - (p[(i+1) % n][1]-p[i][1])*(p[(i+2) % n][0]-p[(i+1) % n][0]) for i in range(n)]
    turn = 0
    for i in range(n):
        a = math.atan2(p[(i+1) % n][1]-p[i][1], p[(i+1) % n][0]-p[i][0])
        b = math.atan2(p[(i+2) % n][1]-p[(i+1) % n][1], p[(i+2) % n][0]-p[(i+1) % n][0])
        turn += (b - a + math.pi) % (2 * math.pi) - math.pi
    return all(x >= -1e-9 for x in s) and abs(turn - 2 * math.pi) < 1e-6


# ---------- 개별 기준 ----------
def sunlight_distance(h, o=None):
    base, o = RULES["sunlight"], o or {}
    bad = set(o) - {"to_10m", "to_17m", "over_17m_ratio"}
    if bad:
        raise InputError(f"ordinance.sunlight: 알 수 없는 항목 {sorted(bad)}")
    # 조례는 법률 최소값 이상으로만 정할 수 있으므로 더 작은 값은 법률 값으로 올린다
    r = {k: max(v, num(o.get(k, v), f"ordinance.sunlight.{k}")) for k, v in base.items() if k != "effective"}
    if h <= 10:
        return r["to_10m"]
    return r["to_17m"] if h <= 17 else h * r["over_17m_ratio"]


def required_road_width(e):
    L = e.get("dead_end_length")
    if L is None:
        return 4
    return 2 if L < 10 else 3 if L < 35 else (4 if e.get("rural_town") else 6)


def housing_cars(units, region, urban_type=False):
    if region not in RULES["housing_parking"]:
        raise InputError("building.housing_region: 가/나/다/라 중 하나여야 합니다")
    r = RULES["housing_parking"][region]
    by_area = by_unit = Fr(0)
    for u in units:
        a = Fr(str(num(u.get("exclusive"), "units.exclusive", strict=True)))
        c = num(u.get("count"), "units.count", strict=True)
        by_area += a * c / (r["to_85"] if a <= 85 else r["over_85"])
        if urban_type:
            k = Fr(1) if a > 60 else Fr(6, 10) if a >= 30 else Fr(1, 2)
        else:
            k = Fr(1) if a > 60 else Fr(7, 10)
        by_unit += k * c
    return math.ceil(by_unit if urban_type else max(by_area, by_unit))


def general_cars(uses, override=None):
    """별표 1 비고 4·6호. uses = {용도: 시설면적}. (반올림 후 대수, 상세) 반환"""
    override, raw = override or {}, {}
    for u, a in uses.items():
        a = Fr(str(a))
        if a == 0 or u in HOUSING or u in NO_PARKING:
            continue
        if u == "단독주택" and u not in override:
            raw[u] = (a / 100 if len(uses) > 1 else Fr(0)) if a <= 50 else Fr(1) if a <= 150 else 1 + (a - 150) / 100
        else:
            raw[u] = a / Fr(str(override.get(u) or RULES["parking_m2_per_car"][u]))
    if len(raw) > 1:
        raw = {u: Fr(math.floor(v * 10), 10) for u, v in raw.items()}
    t = sum(raw.values(), Fr(0))
    n = 0 if t < 1 else math.floor(t) + (t - math.floor(t) >= Fr(1, 2))
    return n, {u: round(float(v), 2) for u, v in raw.items()}


def change_of_use(a, b):
    g = {u: int(k.split()[0]) for k, us in RULES["facility_groups"].items() for u in us}
    for u in (a, b):
        if u not in g:
            raise InputError(f"change_of_use: 알 수 없는 용도 {u!r}. 가능: {', '.join(g)}")
    if g[b] < g[a]:
        return "허가", g[a], g[b]
    return ("신고" if g[b] > g[a] else "건축물대장 기재내용 변경신청(예외 있음)"), g[a], g[b]


# ---------- 검토 ----------
class Review:
    def __init__(self, d):
        self.d, self.rows = d, []
        self.site = d.get("site") or {}
        self.o = d.get("ordinance") or {}
        self.b = d.get("building")
        self.zone = self.site.get("zone")
        if self.zone not in RULES["zones"]:
            raise InputError(f"site.zone: 용도지역 정식 명칭이 필요합니다. 가능: {', '.join(RULES['zones'])}")
        for k in ("bcr", "far", "landscape_pct", "open_space_pct"):
            if self.o.get(k) is not None:
                num(self.o[k], f"ordinance.{k}")
        self.res = "주거지역" in self.zone and self.zone != "준주거지역"
        self.old_sun = False
        if d.get("permit_date"):
            try:
                self.old_sun = date.fromisoformat(d["permit_date"]) < date.fromisoformat(RULES["sunlight"]["effective"])
            except ValueError:
                raise InputError("permit_date: YYYY-MM-DD 형식이어야 합니다")
        self._site()
        if self.b:
            self._building()

    def add(self, item, status, need, plan, basis, note=""):
        self.rows.append(dict(item=item, status=status, required=need, planned=plan, basis=basis, note=note))

    def _site(self):
        s = self.site
        self.poly = None
        self.edges = s.get("edges") or []
        if s.get("boundary"):
            p = [[num(c, "site.boundary", -1e9) for c in q] for q in s["boundary"]]
            if len(p) < 3 or any(len(q) != 2 for q in p) or abs(area(p)) < 1:
                raise InputError("site.boundary: 면적이 있는 [x, y] 꼭짓점 3개 이상이 필요합니다")
            if self.edges and len(self.edges) != len(p):
                raise InputError("site.edges: 경계선 변의 수와 같아야 합니다 (k번 변 = k번점→k+1번점)")
            self.edges = self.edges or [{} for _ in p]
            if area(p) < 0:   # 시계방향이면 뒤집고 변 순서도 맞춘다
                p = p[::-1]
                self.edges = self.edges[-2::-1] + self.edges[-1:]
                self.flipped = True
            else:
                self.flipped = False
            self.poly, self.gross = p, area(p)
        else:
            self.gross = num(s.get("area"), "site.area (boundary가 없으면 필수)", strict=True)
        self.retreat = []
        for e in self.edges:
            w = e.get("road_width")
            r = 0
            if w is not None:
                num(w, "edges.road_width", strict=True)
                req = required_road_width(e)
                if w < req:
                    r = req - w if e.get("opposite_fixed") else (req - w) / 2
            self.retreat.append(r)
        self.area = self.gross
        if self.poly and any(self.retreat):
            if is_convex(self.poly):
                q = self.poly
                for pt, n, r in zip(self.poly, normals(self.poly), self.retreat):
                    q = clip(q, pt, n, r) if q else q
                self.area = area(q) if len(q) > 2 else 0
            else:
                self.add("대지면적", CK, "건축선 후퇴 면적 제외", f"{self.gross:.2f}㎡(미공제)", "건축법 제46조, 영 제119조",
                         "오목한 대지라 후퇴 면적을 자동 계산하지 못했습니다")
        self.area -= num(s.get("excluded_area", 0), "site.excluded_area")
        if self.area <= 0:
            raise InputError("건축선 후퇴·제외면적을 빼면 대지면적이 남지 않습니다")
        z = RULES["zones"][self.zone]
        self.bcr = min(z["bcr"], self.o["bcr"]) if self.o.get("bcr") is not None else z["bcr"]
        self.far = min(z["far"][1], self.o["far"]) if self.o.get("far") is not None else z["far"][1]
        for k, cap in (("bcr", z["bcr"]), ("far", z["far"][1])):
            if (self.o.get(k) or 0) > cap:
                self.add("조례 입력값", CK, f"시행령 상한 {cap}%", f"{self.o[k]}%", "국토계획법 영 제84·85조",
                         "시행령 상한보다 큽니다. 완화 특례의 근거를 확인하세요. 계산에는 상한을 썼습니다")
        roads = [e for e in self.edges if e.get("road_width") is not None]
        if any(self.retreat):
            self.add("건축선 후퇴", CK, ", ".join(f"{r:g}m" for r in self.retreat if r),
                     f"대지면적 {self.gross:.2f} → {self.area:.2f}㎡", "건축법 제46조①, 영 제3조의3·제119조",
                     "도로 현황측량과 도로대장으로 확정하세요")
        if sum(e["road_width"] < 8 for e in roads) >= 2:
            self.add("도로모퉁이 가각전제", CK, "8m 미만 도로 교차 시 모퉁이 후퇴", "미계산", "건축법 영 제31조①",
                     "references/laws.md의 표로 확인하고 excluded_area에 반영하세요")
        if self.site.get("district_unit_plan") is not False:
            self.add("지구단위계획", CK, "결정도·시행지침 우선 확인", str(self.site.get("district_unit_plan") or "미확인"),
                     "국토계획법 제52조", "구역이 아님을 확인했으면 false로 입력하세요")

    def _building(self):
        b, d = self.b, self.d
        fl = b.get("floors") or []
        if not fl:
            raise InputError("building.floors: 층 정보가 필요합니다")
        known = set(RULES["parking_m2_per_car"]) | set(SPECIAL)
        self.uses, lv, heights = {}, {}, {}
        gfa = fararea = 0
        for f in fl:
            L, u = f.get("level"), f.get("use")
            if type(L) is not int or L == 0:
                raise InputError("floors.level: 지상은 1,2.. 지하는 -1,-2.. 정수입니다")
            if u not in known:
                raise InputError(f"floors.use: 알 수 없는 용도 {u!r}. 가능: {', '.join(sorted(known))}")
            a = num(f.get("area"), "floors.area")
            pk = num(f.get("parking_area", 0), "floors.parking_area")
            if pk > a:
                raise InputError("floors.parking_area가 층 면적보다 큽니다")
            gfa += a
            fararea += a - pk if L > 0 else 0
            self.uses[u] = self.uses.get(u, 0) + a - pk
            lv.setdefault(L, []).append({**f, "net": f.get("living_area", a - pk)})
            if L > 0 and f.get("height") is not None:
                heights[L] = max(heights.get(L, 0), num(f["height"], "floors.height", strict=True))
        top = max([L for L in lv if L > 0], default=0)
        H = b.get("height") or (sum(heights.values()) if top and len(heights) == top else None)
        self.gfa, self.fararea, self.top, self.H = gfa, fararea, top, H

        ground = max([sum(x["area"] for x in v) for L, v in lv.items() if L > 0], default=0)
        fp = b.get("footprint")
        fp_note = "" if fp is not None else "건축면적 미입력: 가장 넓은 지상층 면적으로 대신 계산"
        fp = num(fp, "building.footprint") if fp is not None else ground
        for name, v, lim, key, law in (("건폐율", fp / self.area * 100, self.bcr, "bcr", "국토계획법 영 제84조"),
                                       ("용적률", fararea / self.area * 100, self.far, "far", "국토계획법 영 제85조, 건축법 영 제119조①4")):
            known_o = self.o.get(key) is not None
            st = NG if v > lim + 1e-9 else OK if known_o else CK
            note = fp_note if key == "bcr" else ""
            if not known_o:
                note = (note + " " if note else "") + "도시·군계획조례 값 미입력. 시행령 상한과만 비교했습니다"
            if st == OK and note:
                st = CK
            self.add(name, st, f"{lim:g}% 이하 ({'조례' if known_o else '시행령 상한'})", f"{v:.2f}%", law, note)

        # 도로
        roads = [e for e in self.edges if e.get("road_width") is not None]
        if self.poly:
            n = len(self.poly)
            lens = [math.dist(self.poly[i], self.poly[(i + 1) % n]) for i in range(n)]
        else:
            lens = [None] * len(self.edges)
        con = [(e["road_width"], e.get("contact", L)) for e, L in zip(self.edges, lens) if e.get("road_width") is not None]
        big = gfa >= (3000 if set(self.uses) == {"공장"} else 2000)
        need = "6m 이상 도로에 4m 이상 접함" if big else "도로에 2m 이상 접함"
        if not roads or any(c is None for _, c in con):
            self.add("접도", CK, need, "도로 정보 부족", "건축법 제44조, 영 제28조", "edges에 road_width, contact를 입력하세요")
        else:
            good = any(c >= (4 if big else 2) and (w >= 6 or not big) for w, c in con)
            self.add("접도", OK if good else NG, need, ", ".join(f"폭 {w:g}m·접함 {c:g}m" for w, c in con),
                     "건축법 제44조, 영 제28조", "" if good else "제44조① 단서 예외 여부를 확인하세요")

        # 정북일조
        parts = b.get("north_parts")
        if not self.res:
            self.add("정북 일조", NA, "전용·일반주거지역만 적용", self.zone, "건축법 제61조①")
        elif self.site.get("sunlight_exempt"):
            self.add("정북 일조", CK, "예외 사유 확인", str(self.site["sunlight_exempt"]), "건축법 제61조①③, 영 제86조②")
        elif self.old_sun:
            self.add("정북 일조", CK, "종전 규정 적용", d["permit_date"], "건축법 부칙(법률 제21880호)",
                     "2026.11.12 전 허가신청 건은 종전 기준으로 별도 검토하세요")
        elif not parts:
            self.add("정북 일조", CK, "10m 이하 1.5m / 17m 이하 5m / 초과 높이의 1/2", "이격거리 미입력", "건축법 제61조①")
        else:
            bad, txt = False, []
            for p in parts:
                h, x = num(p.get("height"), "north_parts.height", strict=True), num(p.get("distance"), "north_parts.distance")
                r = sunlight_distance(h, self.o.get("sunlight"))
                bad |= x + 1e-9 < r
                txt.append(f"높이 {h:g}m: {x:g}m (필요 {r:g}m)")
            cover = H is None or max(p["height"] for p in parts) + 1e-9 >= H
            st = NG if bad else OK if self.o.get("sunlight") and cover else CK
            note = "" if self.o.get("sunlight") else "건축조례 이격거리 미입력. 법률 최소값과 비교했습니다."
            if not cover:
                note += f" 최고 높이 {H:g}m 부분의 이격거리가 입력되지 않았습니다"
            self.add("정북 일조", st, "10m 이하 1.5m / 17m 이하 5m / 초과 높이의 1/2", "; ".join(txt), "건축법 제61조①", note.strip())

        # 공동주택 채광
        if "공동주택" in self.uses:
            if self.zone in ("일반상업지역", "중심상업지역"):
                self.add("채광 높이제한", NA, "일반·중심상업지역 제외", self.zone, "건축법 제61조②")
            else:
                k = 4 if self.zone in ("근린상업지역", "준주거지역") else 2
                w = b.get("daylight_walls")
                if not w:
                    self.add("채광 높이제한", CK, f"높이 ≤ 채광창 벽면~경계선 거리 × {k}", "미입력", "건축법 영 제86조③1",
                             "다세대주택·기숙사 예외와 동간거리(같은 항 2호)도 확인하세요")
                else:
                    bad = [x for x in w if num(x.get("height"), "daylight_walls.height") > k * num(x.get("distance"), "daylight_walls.distance") + 1e-9]
                    self.add("채광 높이제한", NG if bad else OK, f"높이 ≤ 거리 × {k}",
                             "; ".join(f"높이 {x['height']:g}m·거리 {x['distance']:g}m" for x in w), "건축법 영 제86조③1",
                             "동간거리는 별도 확인. 다세대주택은 조례 예외 가능")

        self._parking()

        # 조경
        ex = None
        if "녹지지역" in self.zone:
            ex = "녹지지역"
        elif self.zone in NATURE and self.site.get("district_unit_plan") is False:
            ex = "관리·농림·자연환경보전지역"
        elif set(self.uses) == {"공장"} and (self.area < 5000 or gfa < 1500):
            ex = "소규모 공장"
        if self.area < 200 or ex:
            self.add("조경", NA, "대지 200㎡ 이상", ex or f"{self.area:.2f}㎡", "건축법 제42조, 영 제27조①")
        else:
            pct = self.o.get("landscape_pct")
            stat = pct is None and self.area < 300
            pct2 = 10 if stat else pct
            la = b.get("landscape_area")
            if pct2 is None or la is None:
                self.add("조경", CK, f"{pct2:g}% = {self.area*pct2/100:.2f}㎡" if pct2 is not None else "건축조례 비율",
                         "미입력" if la is None else f"{la:g}㎡", "건축법 제42조", "조례 비율과 계획 조경면적이 필요합니다")
            else:
                nd = self.area * pct2 / 100
                st = NG if num(la, "building.landscape_area") + 1e-9 < nd else CK if stat else OK
                self.add("조경", st, f"{pct2:g}% = {nd:.2f}㎡", f"{la:g}㎡", "건축법 제42조, 영 제27조②4" if stat else "건축조례",
                         "시행령 10% 기준. 더 완화된 조례가 있는지 확인하세요" if stat else "")

        # 공개공지
        ou = {u: a for u, a in self.uses.items() if u in ("문화 및 집회시설", "종교시설", "판매시설", "운수시설", "업무시설", "오피스텔", "숙박시설")}
        if sum(ou.values()) >= 5000:
            pct = self.o.get("open_space_pct")
            self.add("공개공지", CK, f"대지의 {pct:g}% = {self.area*pct/100:.2f}㎡" if pct is not None else "대지의 10% 이하에서 조례로 정함",
                     f"해당 용도 {sum(ou.values()):.0f}㎡", "건축법 영 제27조의2", "대상 용도별 합산 방식을 허가권자와 확인하세요")
        else:
            self.add("공개공지", NA, "해당 용도 5,000㎡ 이상", f"{sum(ou.values()):.0f}㎡", "건축법 영 제27조의2", "조례로 정한 용도는 별도 확인")

        # 승강기
        if top >= 6 and gfa >= 2000:
            c = b.get("elevators")
            self.add("승용승강기", CK if c is None else OK if c >= 1 else NG, "설치 대상", "미입력" if c is None else f"{c}대",
                     "건축법 제64조①", "필요 대수는 설비기준규칙으로 별도 산정." + (" 6층 건축물은 영 제89조 예외(거실 300㎡마다 직통계단) 확인" if top == 6 else ""))
        else:
            self.add("승용승강기", NA, "6층 이상이면서 2,000㎡ 이상", f"{top}층·{gfa:.0f}㎡", "건축법 제64조①", "장애인등편의법상 승강기는 별도 검토")
        if H is None:
            self.add("비상용승강기", CK, "높이 31m 초과 시 설치", "높이 미입력", "건축법 제64조②")
        else:
            self.add("비상용승강기", CK if H > 31 else NA, "높이 31m 초과 시 설치", f"{H:g}m", "건축법 제64조②, 영 제90조",
                     "대수와 예외를 확인하세요" if H > 31 else "")

        self._stairs(lv)
        if b.get("walk_distance") is not None:
            lim = 30
            if b.get("fireproof"):
                lim = 40 if top >= 16 and "공동주택" in self.uses else 50
            x = num(b["walk_distance"], "building.walk_distance")
            self.add("보행거리", OK if x <= lim else NG, f"{lim}m 이하", f"{x:g}m", "건축법 영 제34조①",
                     "16층 이상 공동주택은 16층 이상인 층에 40m 적용" if lim == 40 else "")
        else:
            self.add("보행거리", CK, "30m 이하 (내화·불연 구조 50m)", "미입력", "건축법 영 제34조①")
        self.add("방화구획", CK if gfa > 1000 else NA, "연면적 1,000㎡ 초과(내화·불연 구조)", f"{gfa:.0f}㎡", "건축법 영 제46조",
                 "층별·면적별 구획은 피난방화규칙으로 상세 검토" if gfa > 1000 else "")
        if d.get("change_of_use"):
            c = d["change_of_use"]
            k, g1, g2 = change_of_use(c.get("from"), c.get("to"))
            self.add("용도변경", CK, k, f"{c['from']}({g1}군) → {c['to']}({g2}군)", "건축법 제19조, 영 제14조",
                     "변경 용도의 건축기준에 맞아야 합니다. 주차 추가분, 구조, 소방, 정화조, 불법건축물 여부를 확인하세요")

    def _parking(self):
        b, o = self.b, self.o.get("parking_m2_per_car")
        unknown = [u for u in (o or {}) if u not in RULES["parking_m2_per_car"] and u != "단독주택"]
        if unknown:
            raise InputError(f"ordinance.parking_m2_per_car: 알 수 없는 용도 {unknown}")
        for u, v in (o or {}).items():
            num(v, f"ordinance.parking_m2_per_car.{u}", strict=True)
        n, det = general_cars(self.uses, o)
        h = [u for u in self.uses if u in HOUSING and self.uses[u] > 0]
        note = "" if o else "주차장 조례 미입력. 조례로 1/2 범위에서 강화·완화될 수 있습니다."
        miss = False
        if h:
            if b.get("units"):
                k = housing_cars(b["units"], b.get("housing_region"), b.get("urban_type_housing", False))
                n += k
                det["+".join(h)] = k
                note += " 주택 부분은 규정 제27조 기준이며 조례 강화 여부 확인."
            else:
                miss = True
                note += " 주택·오피스텔의 units(전용면적, 세대수)와 housing_region이 없어 제외했습니다."
        c = b.get("parking_cars")
        if c is not None:
            num(c, "building.parking_cars")
        st = CK if c is None else NG if c < n else CK if miss or h or not o else OK
        self.cars = n
        self.add("부설주차장", st, f"{n}대 이상{' + 주택분' if miss else ''}", "미입력" if c is None else f"{c}대",
                 "주차장법 영 별표 1, 주택건설기준 제27조" if h else "주차장법 영 별표 1",
                 (note + " 산정: " + ", ".join(f"{u} {v:g}" for u, v in det.items())).strip())
        if n >= 10:
            self.add("장애인주차", CK, f"{math.ceil(n*.02)}~{math.ceil(n*.04)}대 (2~4% 중 조례 비율)", "별도 확인", "주차장법 영 별표 1 비고10")

    def _stairs(self, lv):
        g1 = ("문화 및 집회시설", "종교시설", "장례시설", "위락시설")
        g2 = ("다가구주택", "판매시설", "운수시설", "의료시설", "정신병원·요양병원", "노유자시설", "숙박시설", "수련시설")
        maybe = ("제1종 근린생활시설", "제2종 근린생활시설", "교육연구시설")
        must, may = [], []
        for L, v in sorted(lv.items()):
            if L == 1:
                continue
            t, other = {}, 0
            for x in v:
                t[x["use"]] = t.get(x["use"], 0) + x["net"]
            few = sum(x.get("units", 99) for x in v if x["use"] == "공동주택") <= 4
            hit = L < 0 and sum(t.values()) >= 200
            soft = False
            for u, a in t.items():
                if u in g1:
                    hit |= a >= 200
                elif u in g2:
                    hit |= L >= 3 and a >= 200
                elif u in ("공동주택", "오피스텔"):
                    hit |= a >= 300 and not (u == "공동주택" and few)
                else:
                    other += a
                    soft |= u in maybe and a >= 200 and (L >= 3 or u == "제2종 근린생활시설")
            hit |= L >= 3 and other >= 400
            (must if hit else may if soft else []).append(L)
        s = self.b.get("stairs")
        name = lambda ls: ", ".join(f"지하{-x}층" if x < 0 else f"{x}층" for x in ls)
        if must:
            self.add("직통계단 수", CK if s is None else OK if s >= 2 else NG, f"2개소 이상 ({name(must)})",
                     "미입력" if s is None else f"{s}개소", "건축법 영 제34조②", "거실면적(living_area) 미입력 층은 층 면적으로 보수적으로 판정")
        elif may:
            self.add("직통계단 수", CK, f"세부용도에 따라 2개소 ({name(may)})", "미입력" if s is None else f"{s}개소",
                     "건축법 영 제34조②", "학원·독서실·공연장·종교집회장·입원실 있는 정신과의원 등인지 확인")
        else:
            self.add("직통계단 수", NA, "2개소 의무 규모 미만", "미입력" if s is None else f"{s}개소", "건축법 영 제34조②")

    # ---------- 규모 산정 ----------
    def envelope(self):
        e = self.d.get("envelope")
        if not e or not self.poly:
            return None
        if not is_convex(self.poly):
            return {"error": "오목한 대지는 자동 규모산정을 지원하지 않습니다. 볼록한 부분으로 나누거나 CAD로 검토하세요"}
        th = math.radians(self.site.get("north_deg", 0))
        north = (math.sin(th), math.cos(th))
        ns = normals(self.poly)
        base = num(self.site.get("edge_setback", 0.5), "site.edge_setback")
        apt = bool(self.b and "공동주택" in self.uses)
        sun = self.res and not self.old_sun and not self.site.get("sunlight_exempt")
        cap, far_left = self.area * self.bcr / 100, self.area * self.far / 100
        H, out, below = 0, [], cap
        hs = e.get("floor_heights")
        if not hs:
            raise InputError("envelope.floor_heights: 층고 목록이 필요합니다")
        for i, fh in enumerate(hs, 1):
            H += num(fh, "envelope.floor_heights", strict=True)
            q, sb = self.poly, []
            for pt, n, ed, rt in zip(self.poly, ns, self.edges, self.retreat):
                w = ed.get("road_width") or 0
                s = max(num(ed.get("setback", 0 if w else base), "edges.setback"), rt)
                ny = n[0] * north[0] + n[1] * north[1]
                if sun and ny > 1e-6 and not ed.get("north_non_residential"):
                    s = max(s, sunlight_distance(H, self.o.get("sunlight")) * ny - (w / 2 if apt else w))
                sb.append(round(s, 3))
                q = clip(q, pt, n, s) if q else q
            a = area(q) if len(q) > 2 else 0
            use = min(a, below, far_left)
            if use < num(e.get("min_floor_area", 50), "envelope.min_floor_area"):
                break
            out.append({"floor": i, "top_height": round(H, 2), "buildable": round(a, 2), "max_area": round(use, 2), "edge_setbacks": sb})
            far_left -= use
            below = use
        return {"floors": out, "total": round(sum(x["max_area"] for x in out), 2),
                "far_pct": round(sum(x["max_area"] for x in out) / self.area * 100, 2)}


def report(r, env):
    L = [f"# 건축법규 기획검토: {r.d.get('project', '')}", "",
         f"- 용도지역: {r.zone}", f"- 대지면적: {r.area:.2f}㎡" + (f" (공제 전 {r.gross:.2f}㎡)" if abs(r.gross - r.area) > .005 else "")]
    if r.b:
        L.append(f"- 연면적 {r.gfa:.2f}㎡ / 용적률 산정용 {r.fararea:.2f}㎡ / 지상 {r.top}층 / 높이 {'미입력' if r.H is None else f'{r.H:g}m'}")
    L += [f"- 조례 출처: {r.o.get('source') or '미확인'}", f"- 법령 수치 확인일: {RULES['verified_on']}", ""]
    c = {s: sum(x["status"] == s for x in r.rows) for s in (NG, CK, OK, NA)}
    L += ["**" + " · ".join(f"{k} {v}" for k, v in c.items()) + "**", "", "| 항목 | 판정 | 기준 | 계획 | 근거 | 비고 |", "|---|---|---|---|---|---|"]
    cell = lambda s: str(s).replace("|", "/").replace("\n", " ")
    for x in sorted(r.rows, key=lambda x: (NG, CK, OK, NA).index(x["status"])):
        L.append("| " + " | ".join(cell(x[k]) for k in ("item", "status", "required", "planned", "basis", "note")) + " |")
    if env:
        L += ["", "## 이론상 최대 규모", ""]
        if env.get("error"):
            L.append(env["error"])
        else:
            L += ["| 층 | 상단 높이 | 건축 가능 범위 | 층 최대면적 |", "|---|---|---|---|"]
            L += [f"| {f['floor']}층 | {f['top_height']:g}m | {f['buildable']:.2f}㎡ | {f['max_area']:.2f}㎡ |" for f in env["floors"]]
            L += ["", f"합계 {env['total']:.2f}㎡ (용적률 {env['far_pct']:.2f}%). 건폐율·용적률·정북일조·건축선·이격만 반영한 값입니다. "
                  "주차 배치, 조경, 코어, 채광, 가로구역 높이, 지구단위계획은 빠져 있어 실제 규모는 더 작아질 수 있습니다."]
    L += ["", "---", "기획 단계 참고용입니다. 인허가 판단은 건축사와 관할 허가권자의 확인이 필요합니다.",
          "법령: " + "; ".join(f"{k}({v})" for k, v in RULES["sources"].items())]
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    a = sp.add_parser("init"); a.add_argument("file")
    a = sp.add_parser("check"); a.add_argument("file"); a.add_argument("--out")
    x = ap.parse_args()
    f = Path(x.file)
    if x.cmd == "init":
        if f.exists():
            print(f"이미 있는 파일입니다: {f}", file=sys.stderr)
            return 2
        f.write_text(json.dumps(TEMPLATE, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"생성: {f}")
        return 0
    try:
        r = Review(json.loads(f.read_text(encoding="utf-8")))
        env = r.envelope()
    except (InputError, OSError, json.JSONDecodeError) as e:
        print(f"입력 오류: {e}", file=sys.stderr)
        return 2
    md = report(r, env)
    print(md)
    if x.out:
        o = Path(x.out); o.mkdir(parents=True, exist_ok=True)
        dump = lambda n, v: (o / n).write_text(json.dumps(v, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (o / "report.md").write_text(md, encoding="utf-8")
        dump("result.json", {"rows": r.rows, "envelope": env})
        if env and env.get("floors"):
            dump("design_constraints.json", {
                "site": {"boundary": r.poly, "north_deg": r.site.get("north_deg", 0), "setbacks": env["floors"][0]["edge_setbacks"]},
                "levels": [{k: f[k] for k in ("floor", "top_height", "max_area", "edge_setbacks")} for f in env["floors"]],
                "note": "site는 1층 기준. 상층부 이격은 levels[].edge_setbacks를 따로 지킬 것"})
    return 1 if any(q["status"] == NG for q in r.rows) else 0


if __name__ == "__main__":
    sys.exit(main())
