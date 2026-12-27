# 입력 항목

길이는 m, 면적은 ㎡, 비율은 %. 모르는 값은 지우거나 `null`로 둔다. 모르는 값은 `확인필요`가 된다.

## site
| 항목 | 설명 |
|---|---|
| `zone` | 용도지역 정식 명칭(예: `제2종일반주거지역`). 둘 이상에 걸치면 스크립트를 쓰지 말고 따로 검토 |
| `boundary` | 꼭짓점 `[x, y]` 목록. 없으면 `area` 필수(규모 산정은 생략됨) |
| `north_deg` | 진북 방향. +y 기준 시계방향 각도. 자북·도북이 아닌 진북 |
| `edges` | 변마다 하나. k번 변은 k번점→k+1번점 |
| `edge_setback` | 도로가 아닌 변의 기본 이격. 기본 0.5. 조례의 대지 안의 공지가 더 크면 그 값 |
| `excluded_area` | 도시계획시설, 가각전제 등 추가로 뺄 면적 |
| `district_unit_plan` | 지구단위계획구역이 아님을 확인했으면 `false`, 맞으면 구역명 |
| `sunlight_exempt` | 정북일조 예외 사유(문장). 규모 산정에서 일조가 빠진다 |

`edges` 항목: `road_width`(접한 도로 폭), `contact`(접한 길이, boundary가 있으면 변 길이), `dead_end_length`(막다른 도로 길이),
`rural_town`(도시지역이 아닌 읍·면), `opposite_fixed`(도로 반대쪽이 하천·철도·경사지), `setback`(이 변만의 이격),
`north_non_residential`(정북쪽 인접 대지가 전용·일반주거지역이 아님).

## ordinance
`source`, `bcr`, `far`, `landscape_pct`, `open_space_pct`,
`sunlight` `{"to_10m", "to_17m", "over_17m_ratio"}`, `parking_m2_per_car` `{"업무시설": 100}` (1대당 면적).

## building (없으면 규모 산정만 한다)
| 항목 | 설명 |
|---|---|
| `floors` | `level`(지하는 음수), `use`, `area`, `parking_area`, `height`(층고), `living_area`(거실면적), `units`(그 층 세대수). 한 층에 용도가 여럿이면 같은 level로 여러 줄 |
| `footprint` | 건축면적 |
| `height` | 건물 높이. 없으면 층고 합계 |
| `north_parts` | 높이별 정북 이격 `[{"height", "distance"}]`. 거리는 진북 방향으로 잰 값. 북쪽이 도로면 반대편 경계선까지(공동주택은 중심선까지) |
| `daylight_walls` | 공동주택 채광창 벽면 `[{"height", "distance"}]` |
| `parking_cars`, `landscape_area`, `stairs`, `elevators` | 계획 대수·면적·직통계단 개소 |
| `walk_distance`, `fireproof` | 최대 보행거리, 주요구조부 내화·불연 여부 |
| `units` | 주택·오피스텔 `[{"exclusive": 전용면적, "count": 세대수}]` |
| `housing_region` | 가 특별시 / 나 광역시·특별자치시·수도권 시 / 다 그 외 시·수도권 군 / 라 그 밖 |
| `urban_type_housing` | 도시형 생활주택이면 `true` (5·6개층 완화를 받는 단지형은 제외) |

## envelope
`floor_heights`(검토할 층고 목록), `min_floor_area`(이보다 작아지면 중단, 기본 50). 볼록한 대지만 계산한다.

## 기타
`permit_date`(허가신청일, 2026-11-12 전이면 종전 일조기준 대상으로 표시), `change_of_use`.
