import copy, unittest
import review as R

def run(**kw):
    d = copy.deepcopy(R.TEMPLATE)
    for path, v in kw.items():
        o = d; ks = path.split("__")
        for k in ks[:-1]: o = o[k]
        o[ks[-1]] = v
    return R.Review(d)
st = lambda r, item: next(x["status"] for x in r.rows if x["item"] == item)

class T(unittest.TestCase):
    def test_sunlight_steps(self):
        self.assertEqual([R.sunlight_distance(h) for h in (10, 10.1, 17, 18)], [1.5, 5, 5, 9])
        self.assertEqual(R.sunlight_distance(9, {"to_10m": 1.0}), 1.5)
        self.assertEqual(R.sunlight_distance(9, {"to_10m": 2.0}), 2.0)
        self.assertEqual(st(run(building__north_parts=[{"height": 11, "distance": 4.9}]), "정북 일조"), R.NG)
        self.assertEqual(st(run(permit_date="2026-11-11"), "정북 일조"), R.CK)
    def test_parking(self):
        g = lambda **u: R.general_cars(u)[0]
        self.assertEqual([g(업무시설=a) for a in (149, 150, 224, 225)], [0, 1, 1, 2])
        self.assertEqual([g(단독주택=a) for a in (50, 51, 150, 200, 199)], [0, 1, 1, 2, 1])
        self.assertEqual(R.general_cars({"업무시설": 149, "숙박시설": 119})[0], 1)   # 0.9+0.5=1.4
    def test_housing_parking(self):
        self.assertEqual(R.housing_cars([{"exclusive": 84, "count": 10}], "가"), 12)  # 840/75=11.2
        self.assertEqual(R.housing_cars([{"exclusive": 40, "count": 10}], "라"), 7)
        self.assertEqual(R.housing_cars([{"exclusive": 29, "count": 5}], "가", True), 3)
    def test_envelope(self):
        e = run().envelope()
        self.assertEqual([f["buildable"] for f in e["floors"]], [259, 259, 210, 210])
        self.assertEqual(e["total"], 720)
        self.assertLessEqual(run(envelope__floor_heights=[3] * 9).envelope()["far_pct"], 250)
    def test_north_rotation_and_road(self):
        # 진북이 +x(90도)면 2번째 변(x=15)이 북쪽
        self.assertEqual(run(site__north_deg=90).envelope()["floors"][2]["edge_setbacks"][1], 5)
        # 북쪽 6m 도로: 5m 이격은 도로 폭으로 흡수
        r = run(site__edges=[{}, {}, {"road_width": 6}, {}])
        self.assertEqual(r.envelope()["floors"][2]["edge_setbacks"][2], 0)
    def test_clockwise_same(self):
        r = run(site__boundary=[[0, 20], [15, 20], [15, 0], [0, 0]], site__edges=[{}, {}, {"road_width": 3}, {}])
        self.assertAlmostEqual(r.area, 292.5)
        self.assertEqual([round(x, 2) for x in r.retreat], [0.5, 0, 0, 0])
        self.assertEqual(r.envelope()["floors"][2]["edge_setbacks"], [0.5, 0.5, 5, 0.5])
    def test_concave(self):
        r = run(site__boundary=[[0,0],[20,0],[20,10],[10,10],[10,20],[0,20]], site__edges=[])
        self.assertAlmostEqual(r.area, 300); self.assertIn("error", r.envelope())
    def test_limits(self):
        self.assertEqual(st(run(building__footprint=181), "건폐율"), R.NG)
        self.assertEqual(st(run(ordinance__bcr=60), "건폐율"), R.OK)
        self.assertEqual(st(run(ordinance__far=100), "용적률"), R.NG)
        self.assertEqual(st(run(ordinance__landscape_pct=15), "조경"), R.NG)   # 45㎡ 필요, 30㎡ 계획
    def test_far_excludes(self):
        f = [{"level": -1, "use": "업무시설", "area": 200}, {"level": 1, "use": "업무시설", "area": 150, "parking_area": 50}]
        r = run(building__floors=f); self.assertEqual((r.gfa, r.fararea), (350, 100))
        self.assertEqual(st(r, "직통계단 수"), R.NG)   # 지하 200㎡, 계단 1
    def test_road_and_lift(self):
        f = [{"level": i, "use": "업무시설", "area": 400, "height": 3.5} for i in range(1, 7)]
        r = run(building__floors=f, site__edges=[{"road_width": 5}, {}, {}, {}], building__elevators=0)
        self.assertEqual(st(r, "접도"), R.NG); self.assertEqual(st(r, "승용승강기"), R.NG)
    def test_change_of_use(self):
        self.assertEqual(R.change_of_use("업무시설", "숙박시설")[0], "허가")
        self.assertEqual(R.change_of_use("숙박시설", "업무시설")[0], "신고")
    def test_errors(self):
        for kw in ({"site__zone": "2종일반"}, {"building__floors": [{"level": 1, "use": "카페", "area": 10}]},
                   {"site__edges": [{}]}, {"permit_date": "내일"}):
            with self.assertRaises(R.InputError): run(**kw)

if __name__ == "__main__":
    unittest.main()
