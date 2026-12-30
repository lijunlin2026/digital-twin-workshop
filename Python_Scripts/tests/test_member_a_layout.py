#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""成员 A（布局设计与数据提取工程师）pytest 验收入口。

覆盖：
1. 独立验收 Python_Scripts/tests/verify_role_a.py 的 T-01..T-20（DXF/JSON/审计/关联/可复现/契约/规则/兼容）；
2. 成员 C 告警阈值接口（alarm_thresholds / sensor_threshold_fields / 热区判定）；
3. 布局合法性正例与 9 类负向变异；
4. factory_data.json → factory_map_adapter → 仓库既有 grid_map / astar / agv_sim / app 兼容链。

用法::

    .venv\\Scripts\\python.exe -m pytest Python_Scripts\\tests\\test_member_a_layout.py -q
    .venv\\Scripts\\python.exe Python_Scripts\\tests\\test_member_a_layout.py
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import inspect
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = Path(__file__).resolve().parents[1]
for _path in (ROOT, SCRIPTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import astar  # noqa: E402
import factory_map_adapter as fma  # noqa: E402
import factory_rules as fr  # noqa: E402
import grid_map  # noqa: E402
import layout_generator  # noqa: E402

DATA = ROOT / "Output_Data" / "factory_data.json"
DXF = ROOT / "CAD_Models" / "factory_layout.dxf"


def _load_verify_module():
    path = Path(__file__).with_name("verify_role_a.py")
    spec = importlib.util.spec_from_file_location("verify_role_a", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _data() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))


def test_member_a_full_acceptance_suite() -> None:
    """运行 T-01..T-20 独立验收（DXF/JSON/审计/关联/可复现/契约/规则/导航兼容）。"""
    mod = _load_verify_module()
    h, _ctx = mod.run_tests()
    failed = [r for r in h.results if not r["ok"]]
    assert not failed, "failed checks: " + "; ".join(f"{r['id']}: {r['detail']}" for r in failed)
    assert len(h.results) >= 20


def test_alarm_threshold_interface_for_member_c() -> None:
    """成员 C 使用的告警阈值接口：完整、与规则一致、返回深拷贝。"""
    table = fr.alarm_thresholds()
    assert table == fr.SENSOR_TYPES
    table["temperature"]["alarm_threshold"] = -1.0
    assert fr.SENSOR_TYPES["temperature"]["alarm_threshold"] == 80.0
    assert fr.sensor_threshold_fields("smoke") == fr.SENSOR_TYPES["smoke"]
    assert fr.is_heat_zone_machine("welding") is True
    assert fr.is_heat_zone_machine("cnc") is False


def test_layout_legality_positive_and_negative() -> None:
    """布局合法性校验：规范布局通过；典型违规可被检出。"""
    canonical = layout_generator.build_layout_data()
    assert fr.validate_layout_legality(canonical)["ok"] is True

    data = _data()
    assert fr.validate_factory_data(data)["ok"] is True

    def expect_error(mutator, needle: str) -> None:
        bad = copy.deepcopy(data)
        mutator(bad)
        report = fr.validate_factory_data(bad)
        assert report["ok"] is False, f"mutation should fail: {needle}"
        assert any(needle in err for err in report["errors"]), report["errors"][:5]

    expect_error(lambda d: d["sensors"][0].__setitem__("alarm_threshold", 999.0), "sensors.records")
    expect_error(lambda d: d["sensors"][0].__setitem__("machine_id", "CNC_02"), "sensors.records")
    expect_error(lambda d: (d["machines"][0].__setitem__("rect_mm", list(d["machines"][1]["rect_mm"])),
                            d["machines"][0].__setitem__("bbox", list(d["machines"][1]["bbox"]))),
                 "machines.overlap")
    expect_error(lambda d: d["aisles"][0].__setitem__("passage_width_mm", 800.0), "channels.records")
    expect_error(lambda d: (d.__setitem__("safety_zones", [z for z in d["safety_zones"] if z["machine_id"] != "WELD_01"]),
                            d.__setitem__("zones", list(d["safety_zones"]))), "zones.heat_isolation")
    expect_error(lambda d: d["meta"]["canvas"].__setitem__("width", 6000.0), "canvas")


def test_factory_data_navigation_map_for_astar_and_agv_sim(tmp_path: Path) -> None:
    """factory_data.json → 导航栅格 → astar/agv_sim 现有 API 直接可用（不改队友代码）。"""
    build_dir = tmp_path / "factory"
    free, meta = fma.load_factory_map(DATA, build_dir, force_rebuild=True)
    data = _data()
    expected_sha = hashlib.sha256(DATA.read_bytes()).hexdigest()

    assert free.dtype == bool
    assert list(free.shape) == list(meta["shape"])
    assert meta["unit"] == "m"
    assert meta["resolution"] == 0.2
    assert meta["factory_data"] == "Output_Data/factory_data.json"
    assert meta["factory_data_sha256"] == expected_sha
    assert meta["pois"]["charger"] == [[1.3, 3.0]]
    assert meta["task_points"]["TP_10"] == [1.3, 3.0]
    assert meta["task_points"]["TP_09"] == [6.4, 3.0]
    assert len(meta["task_points"]) == 13
    assert meta["factory_counts"] == data["counts"]

    # C 角色 astar.plan_world 直接消费 (free, meta)
    start, goal = meta["task_points"]["TP_10"], meta["task_points"]["TP_09"]
    path, info = astar.plan_world(free, meta, start, goal)
    assert path is not None, info.get("error")
    assert 4.0 < info["length_m"] < 8.0
    assert path[0] == tuple(start) and path[-1] == tuple(goal)

    # D 角色 agv_sim.AgvSim 通过既有 build_dir 参数加载同一份地图（不连接 MQTT）
    import agv_sim

    sim = agv_sim.AgvSim(agv_id="agv_test", x=1.3, y=3.0, build_dir=build_dir)
    assert sim.free.shape == free.shape
    assert sim.meta["pois"]["charger"] == [[1.3, 3.0]]
    sim_path, sim_info = astar.plan_world(sim.free, sim.meta, (sim.x, sim.y), goal)
    assert sim_path is not None, sim_info.get("error")

    # E 角色 app.Dashboard 构造签名与地图契约：load_map(build_dir) + meta['pois']['charger']
    try:
        import app as dashboard_app
    except Exception as exc:  # pragma: no cover - 无 tkinter 的精简环境
        print(f"[SKIP] app.py 导入失败（tkinter 不可用）：{exc}")
    else:
        assert "build_dir" in inspect.signature(dashboard_app.Dashboard.__init__).parameters
        free2, meta2 = dashboard_app.load_map(build_dir)
        ih, iw = free2.shape
        ci, cj = dashboard_app.world_to_cell(meta2["pois"]["charger"][0][0],
                                             meta2["pois"]["charger"][0][1], meta2)
        assert (0 <= ci < ih and 0 <= cj < iw)
        assert free2.shape == free.shape


def test_astar_and_app_cli_can_read_factory_build(tmp_path: Path) -> None:
    """现有 astar.py --build / app.py --build 参数可直接读取 Output_Data/build/factory 目录。"""
    build_dir = tmp_path / "factory"
    fma.export_factory_grid(DATA, build_dir)
    assert (build_dir / "grid.npz").exists()
    assert (build_dir / "map_meta.json").exists()
    assert (build_dir / "map_preview.png").exists()

    env = dict(**__import__("os").environ)
    env["PYTHONUTF8"] = "1"
    r = subprocess.run(
        [sys.executable, str(SCRIPTS / "astar.py"), "--build", str(build_dir),
         "--start", "1.3", "3.0", "--goal", "6.4", "3.0"],
        cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
    )
    assert r.returncode == 0, f"stdout={r.stdout}\nstderr={r.stderr}"
    assert "成功" in r.stdout and "路径长度" in r.stdout

    r2 = subprocess.run(
        [sys.executable, str(SCRIPTS / "app.py"), "--help"],
        cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
    )
    assert r2.returncode == 0, f"stdout={r2.stdout}\nstderr={r2.stderr}"
    assert "--build" in r2.stdout

    r3 = subprocess.run(
        [sys.executable, str(SCRIPTS / "agv_sim.py"), "--help"],
        cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
    )
    assert r3.returncode == 0, f"stdout={r3.stdout}\nstderr={r3.stderr}"
    assert "--build" in r3.stdout


def test_repeated_layout_generation_is_byte_identical(tmp_path: Path) -> None:
    """同一输出路径重复完整生成（DXF/PNG/factory_data）逐字节一致，退出码均为 0。"""
    d = tmp_path / "run"
    outputs = []
    for _ in range(2):
        rc, result = layout_generator.run_pipeline(
            out_dxf=d / "factory_layout.dxf",
            preview=d / "factory_layout_preview.png",
            audit_json=d / "layout_audit.json",
            stage_log=d / "layout_stage.log",
            extract=True,
            data_json=d / "factory_data.json",
            extraction_audit=d / "extraction_audit.json",
            dwg=None,
            dpi=200,
            build_nav=False,
            cad_audit=d / "cad_update_audit.json",
        )
        assert rc == 0, result.get("report", {}).get("checks")
        outputs.append(((d / "factory_layout.dxf").read_bytes(),
                        (d / "factory_layout_preview.png").read_bytes(),
                        (d / "factory_data.json").read_bytes()))
    assert outputs[0][0] == outputs[1][0], "DXF 非确定性"
    assert outputs[0][1] == outputs[1][1], "预览 PNG 非确定性"
    assert outputs[0][2] == outputs[1][2], "factory_data.json 非确定性"


if __name__ == "__main__":
    raise SystemExit(__import__("pytest").main([__file__, "-q"]))
